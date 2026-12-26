"""Feedback API. Only the durable outbox receives the message contents."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from enum import Enum
import hashlib
import hmac
import os
from pathlib import Path
import sqlite3
from threading import Event, Thread
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Body, FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, UUID4, field_validator, model_validator

import bel_lat
from service.history import Language
from service.logging_setup import get_logger
from service.outbox import Outbox, RateLimit, telegram_sender

log = get_logger(stream="internal")
router = APIRouter()
MINSK = timezone(timedelta(hours=3))


class Style(str, Enum):
    lacinka = "lacinka"
    geo_2000 = "geo-2000"
    geo_2023 = "geo-2023"


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    submission_id: UUID4
    language: Language
    contact: str = Field(default="", max_length=150)
    website: str = Field(default="", max_length=200)  # honeypot

    @field_validator("source", "result", "expected", "message", "contact", "comment", "website", check_fields=False)
    @classmethod
    def check_text(cls, value, info):
        if isinstance(value, str):
            if "\0" in value or any(0xD800 <= ord(c) <= 0xDFFF for c in value):
                raise ValueError("Invalid text")
            if info.field_name in ("source", "result", "expected", "message") and not value.strip():
                raise ValueError("Empty field")
        return value


class Report(Submission):
    type: Literal["error"]
    style: Style | bel_lat.Orthography
    proper_names: StrictBool | None = None
    source: str = Field(max_length=500)
    result: str = Field(max_length=500)
    expected: str = Field(max_length=500)
    comment: str = Field(default="", max_length=1500)

    @model_validator(mode="after")
    def check_options(self):
        if isinstance(self.style, Style):
            if "proper_names" in self.model_fields_set:
                raise ValueError("proper_names is only for orthography reports")
        elif self.proper_names is None:
            raise ValueError("Specify proper_names for orthography reports")
        return self


class Note(Submission):
    type: Literal["feedback"]
    message: str = Field(max_length=1500)


def render(item: Report | Note, now: int) -> str:
    title = "🐞 bel-lat · Памылка" if isinstance(item, Report) else "💬 bel-lat · Водгук"
    lines = [f"{title} #{item.submission_id.hex[:8].upper()}", "",
             f"Версія: {bel_lat.__version__}", f"Мова інтэрфейсу: {item.language}"]
    if isinstance(item, Report):
        if isinstance(item.style, Style):
            lines.append(f"Стыль: {item.style.value}")
        else:
            lines.extend([f"Правапіс: {item.style}",
                          "Слоўнік імёнаў і назваў: " + ("так" if item.proper_names else "не")])
        lines.extend(["", "Увод:", item.source,
                      "", "Атрымана:", item.result, "", "Як мае быць:", item.expected])
        if item.comment:
            lines.extend(["", "Каментарый:", item.comment])
    else:
        lines.extend(["", item.message])
    if item.contact:
        lines.extend(["", "Кантакт: " + item.contact])
    lines.extend(["", datetime.fromtimestamp(now, MINSK).strftime("%d.%m.%Y %H:%M")])
    return "\n".join(lines)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.outbox = None
    token = os.environ.get("FEEDBACK_BOT_TOKEN", "").strip()
    chat = os.environ.get("FEEDBACK_CHAT_ID", "").strip()
    path = Path(os.environ.get("FEEDBACK_DB", "data/feedback.sqlite3"))
    sender = telegram_sender(token, chat) if token and chat else None
    worker = None
    stop = Event()
    if sender or path.is_file():
        queue = Outbox(path)
        try:
            await asyncio.to_thread(queue.initialize)
        except (OSError, sqlite3.Error):
            log.error("feedback_storage_unavailable")
        else:
            worker = Thread(target=queue.run, args=(stop, sender), daemon=True, name="feedback")
            worker.start()
            if sender:
                app.state.outbox = queue
    try:
        yield
    finally:
        if worker:
            stop.set()
            await asyncio.to_thread(worker.join, 10)


@router.post("/feedback", status_code=202)
def feedback(request: Request, item: Annotated[Report | Note, Body(discriminator="type")]):
    accepted = {"status": "accepted"}
    if item.website:
        return accepted
    queue = getattr(request.app.state, "outbox", None)
    if queue is None:
        raise HTTPException(503, "Feedback unavailable")
    ip = request.client.host if request.client else ""
    if os.getenv("FEEDBACK_TRUST_PROXY") == "1":
        ip = request.headers.get("x-real-ip") or ip
    # Short-lived, opaque quota key. Do not include visitor metadata in messages.
    sender = hmac.new(os.environ["FEEDBACK_BOT_TOKEN"].encode(), ip.encode(), hashlib.sha256).hexdigest()
    now = int(time.time())
    try:
        added = queue.enqueue(str(item.submission_id), render(item, now), sender, now)
    except RateLimit as exc:
        raise HTTPException(429, "Too many requests", headers={"Retry-After": str(exc.args[0])}) from None
    except (OSError, sqlite3.Error):
        log.error("feedback_storage_unavailable")
        raise HTTPException(503, "Feedback unavailable") from None
    if added:
        log.info("feedback_accepted", kind=item.type)
    return accepted
