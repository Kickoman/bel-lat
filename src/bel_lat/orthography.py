"""Public spelling API. Importing bel_lat does not require the optional engine."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
import sys
from threading import Lock
from typing import Literal
import unicodedata

Orthography = Literal["narkamauka", "taraskievica"]


@dataclass(frozen=True)
class OrthographyChange:
    """One replacement. [start, end) indexes the output in Unicode code points."""

    start: int
    end: int
    source: str
    target: str


@dataclass(frozen=True)
class OrthographyResult:
    text: str
    changes: tuple[OrthographyChange, ...]


class OrthographyUnavailable(RuntimeError):
    """The optional engine or its data could not be loaded."""


# Protected spans split the linguistic context. Keep invisible joiners out of
# Pravapis' sanitizer too, in particular the ZWJ inside compound emoji.
_PROTECTED = re.compile(
    r"```[\s\S]*?```|`[^`\r\n]*`"
    r"|\b(?:https?://|ftp://|www\.)[^\s<>\"«»`]+"
    r"|(?<![\w.%+\-])[\w.%+\-]+@[\w\-]+(?:\.[\w\-]+)+"
    r"|[\u200b-\u200d\u2060\ufeff\u00ad]",
    re.IGNORECASE,
)
_INIT_LOCK = Lock()


@lru_cache(maxsize=2)
def _load(proper_names: bool):
    from ._pravapis.config import Config, find_data_dir
    from ._pravapis.dataversion import check_data_version, read_manifest
    from ._pravapis.lexicon.builder import build_trie, read_tsv_pairs
    from ._pravapis.lexicon.case_forms import CaseForms
    from ._pravapis.lexicon.store import Lexicon
    from ._pravapis.morphology import MentSuffix
    from ._pravapis.pipeline import Converter
    from ._pravapis.rules.engine import RuleEngine
    from ._pravapis.rules.function_words import FunctionWords
    from ._pravapis.rules.loanwords import build_stem_indexes
    from ._pravapis.stress import StressTable
    from ._pravapis.types import Method, Orthography as Target

    data = find_data_dir()
    check_data_version(data)
    config = Config.default(data)
    if not all((data / entry).is_file() for entry in read_manifest(data)):
        raise OrthographyUnavailable("Incomplete spelling data")
    # build_trie keeps the first mapping for a key. Respect one-way entries
    # independently for each direction, including case-dependent proper names.
    files = [data / "lexicon/exceptions.tsv", data / "lexicon/loanwords.tsv"]
    if proper_names:
        files.append(data / "lexicon/proper_nouns.tsv")

    def pairs(target):
        for path in files:
            yield from read_tsv_pairs(path, usable_for=target)

    lexicon = Lexicon(
        build_trie(pairs(Target.TARASKIEVICA)),
        build_trie((t, n) for n, t in pairs(Target.NARKAMAUKA)),
    )
    # A corrected word already in the target spelling must also bypass the
    # rules. Pravapis' own identity entries apply in *both* directions.
    corrections = {}
    for official, classical in read_tsv_pairs(Path(__file__).with_name("corrections.tsv")):
        for word in (official, classical):
            corrections[word, Target.NARKAMAUKA] = official
            corrections[word, Target.TARASKIEVICA] = classical

    class CorrectedConverter(Converter):
        def _lookup(self, lw, direction):
            target = corrections.get((lw, direction))
            if target is not None:
                return target, Method.LEXICON, None
            return super()._lookup(lw, direction)

    words = FunctionWords.load(data)
    engine = CorrectedConverter(
        lexicon,
        RuleEngine.from_yaml(*config.rules, stems=build_stem_indexes(config.stems)),
        config=config,
        stress=StressTable.load(config.stress),
        case_forms=CaseForms.load(data / "lexicon/case", words.dative_locative_prepositions)
        if proper_names else None,
        function_words=words,
        ment_suffix=MentSuffix.load(config.morphology),
    )
    return engine, Target


def _engine(proper_names: bool):
    if sys.version_info < (3, 12):
        raise OrthographyUnavailable("Orthography requires Python 3.12 or newer")
    try:
        # lru_cache alone may run the constructor twice on concurrent first use.
        with _INIT_LOCK:
            return _load(proper_names)
    except OrthographyUnavailable:
        raise
    except ImportError as exc:
        raise OrthographyUnavailable("Install bel-lat[orthography] to convert spelling") from exc
    except Exception as exc:
        raise OrthographyUnavailable("Could not load spelling data") from exc


def convert_orthography(
    text: str, *, to: Orthography, proper_names: bool = False
) -> OrthographyResult:
    """Convert Belarusian Cyrillic spelling, optionally adapting proper names."""
    if not isinstance(text, str):
        raise TypeError("Needs a string")
    if to not in ("narkamauka", "taraskievica"):
        raise ValueError("Expected 'narkamauka' or 'taraskievica'")
    if not isinstance(proper_names, bool):
        raise TypeError("proper_names must be a boolean")
    engine, target = _engine(proper_names)
    direction = target(to)
    parts = []
    changes = []
    offset = 0

    def append_plain(segment):
        nonlocal offset
        if not segment:
            return
        # After NFC and excluding zero-width spans, the remaining sanitizer
        # substitutions are 1:1. Copy unchanged text (e.g. quotes) verbatim.
        segment = unicodedata.normalize("NFC", segment)
        result = engine.convert(segment, direction)
        cursor = delta = 0
        for c in result.changes:
            start = c.start - delta
            end = start + len(c.source)
            parts.extend((segment[cursor:start], c.target))
            changes.append(OrthographyChange(offset + c.start, offset + c.end,
                                              segment[start:end], c.target))
            cursor = end
            delta += len(c.target) - len(c.source)
        parts.append(segment[cursor:])
        offset += len(result.text)

    cursor = 0
    for match in _PROTECTED.finditer(text):
        append_plain(text[cursor:match.start()])
        parts.append(match.group())
        offset += len(match.group())
        cursor = match.end()
    append_plain(text[cursor:])
    return OrthographyResult("".join(parts), tuple(changes))
