"""Cyrillic spelling conversion, independent of the transliteration API."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

import bel_lat
from bel_lat._pravapis import __version__ as engine_version
from service.logging_setup import get_logger

router = APIRouter()
log = get_logger(stream="internal")


class OrthographyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=50_000)
    to: bel_lat.Orthography
    proper_names: StrictBool = False


class OrthographyChange(BaseModel):
    """Half-open range in Unicode code points of the returned result."""

    start: int
    end: int
    source: str = Field(serialization_alias="from")
    to: str


class OrthographyResponse(BaseModel):
    result: str
    changes: list[OrthographyChange]


@router.post("/orthography")
def orthography(request: OrthographyRequest) -> OrthographyResponse:
    """Convert between official and classical Belarusian spelling."""
    fields = dict(to=request.to, proper_names=request.proper_names,
                  engine_version=engine_version, text=request.text, text_len=len(request.text))
    try:
        converted = bel_lat.convert_orthography(
            request.text, to=request.to, proper_names=request.proper_names
        )
    except bel_lat.OrthographyUnavailable as exc:
        log.error("orthography_unavailable", **fields, error=str(exc))
        raise HTTPException(503, "Orthography unavailable") from None

    log.info("orthography", **fields, result=converted.text, result_len=len(converted.text),
             change_count=len(converted.changes))
    return OrthographyResponse(
        result=converted.text,
        changes=[OrthographyChange(start=c.start, end=c.end, source=c.source, to=c.target)
                 for c in converted.changes],
    )
