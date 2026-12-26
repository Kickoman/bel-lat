"""Public, editorial history. Technical releases stay in CHANGELOG.md."""
from datetime import date
import json
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from bel_lat import Orthography

Language = Literal["be", "ru", "en"]
HISTORY = Path(__file__).with_name("changelog.json")
router = APIRouter()


class Example(BaseModel):
    source: str
    before: str | None
    after: str
    style: Literal["all", "lacinka", "geo-2000", "geo-2023"] | Orthography


class Change(BaseModel):
    version: str
    date: date
    title: str
    description: str
    examples: list[Example]


@router.get("/changelog")
def changelog(lang: Language = "be") -> list[Change]:
    try:
        entries = json.loads(HISTORY.read_text(encoding="utf-8"))
        return [Change(version=item["version"], date=item["date"],
                       examples=item["examples"], **item[lang]) for item in entries]
    except (OSError, KeyError, TypeError, ValueError):
        raise HTTPException(503, "History unavailable") from None
