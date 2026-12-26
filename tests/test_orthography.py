from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

import bel_lat
from bel_lat import OrthographyChange, OrthographyUnavailable, convert_orthography
from service import logging_setup
from service.main import app

client = TestClient(app)
engine = pytest.mark.skipif(
    sys.version_info < (3, 12) or any(find_spec(name) is None for name in ("marisa_trie", "regex", "yaml")),
    reason="requires bel-lat[orthography] on Python 3.12+",
)
official, classical = "narkamauka", "taraskievica"


@engine
@pytest.mark.parametrize("source,result", [
    ("Сёння снег. СНЕГ!", "Сёньня сьнег. СЬНЕГ!"),
    ("план сістэмы", "плян сыстэмы"),
    ("не ведаю, не магу", "ня ведаю, не магу"),
    ("Ліст ад пісьменніцы.", "Ліст ад пісьменьніцы."),
    ("", ""),
    ("  \n\t  ", "  \n\t  "),
    ("English 123 <b>план</b> 👋", "English 123 <b>плян</b> 👋"),
])
def test_both_directions(source, result):
    assert convert_orthography(source, to=classical).text == result
    assert convert_orthography(result, to=official).text == source


@engine
def test_protected_spans_and_output_offsets():
    literal = (" https://example.org/снег?q=план www.test.by/снег снег+план@example.org"
               " `снег` ```python\nснег\n``` \u200b 'Hello' аб'ект\n")
    result = convert_orthography("👩‍💻 снег" + literal + "\t  ПЛАН!", to=classical)
    assert result.text == "👩‍💻 сьнег" + literal + "\t  ПЛЯН!"
    index = result.text.index("ПЛЯН")
    assert result.changes == (OrthographyChange(4, 9, "снег", "сьнег"),
                              OrthographyChange(index, index + 4, "ПЛАН", "ПЛЯН"))
    for change in result.changes:
        assert result.text[change.start:change.end] == change.target


corrections = Path(bel_lat.__file__).with_name("corrections.tsv")


@engine
@pytest.mark.parametrize("n,t", [
    line.split("\t") for line in corrections.read_text(encoding="utf-8").splitlines()
    if line and not line.startswith("#")
])
def test_corrected_pairs_both_directions_and_already_correct_input(n, t):
    for original, expected, direction in [(t, n, official), (n, t, classical)]:
        for case in (str.lower, str.upper, str.capitalize):
            result = convert_orthography(case(original), to=direction)
            assert result.text == case(expected)
            assert convert_orthography(result.text, to=direction).changes == ()


@engine
@pytest.mark.parametrize("a,b", [
    ("Мінск Мінску Германія", "Менск Менску Нямеччына"),
    ("у Германіі з Германіі", "у Нямеччыне з Нямеччыны"),
])
def test_optional_dictionary(a, b):
    for source, adapted, to in [(a, b, classical), (b, a, official)]:
        assert convert_orthography(source, to=to).text == source
        assert convert_orthography(source, to=to, proper_names=True).text == adapted
        assert convert_orthography(source, to=to, proper_names=False).text == source


@engine
def test_parallel_requests_keep_dictionary_settings_separate():
    def convert(names):
        return convert_orthography("Мінск", to=classical, proper_names=names).text
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(convert, [False, True] * 10)) == ["Мінск", "Менск"] * 10


@engine
def test_long_text_and_repeated_changes():
    value = convert_orthography("Ўладзімір " * 5000, to=official)
    assert value.text == "Уладзімір " * 5000
    assert len(value.changes) == 5000
    assert value.changes[-1].end == 49999


@pytest.mark.parametrize("text,to,names,error", [
    (42, classical, True, TypeError),
    ("тэкст", "lacinka", True, ValueError),
    ("тэкст", official, 1, TypeError),
])
def test_invalid_library_arguments(text, to, names, error):
    with pytest.raises(error):
        convert_orthography(text, to=to, proper_names=names)


@engine
def test_api_changes_and_full_logging():
    logs = []

    def capture(_, __, data):
        logs.append(data.copy())
        return data

    processors = logging_setup.structlog.get_config()["processors"]
    processors.insert(-1, capture)
    try:
        r = client.post("/orthography", json={"text": "😀 снег Мінск", "to": classical})
    finally:
        processors.remove(capture)
    assert r.status_code == 200
    assert r.json() == {"result": "😀 сьнег Мінск", "changes": [
        {"start": 2, "end": 7, "from": "снег", "to": "сьнег"}
    ]}
    [entry] = [e for e in logs if e["event"] == "orthography"]
    assert entry["text"] == "😀 снег Мінск" and entry["result"] == r.json()["result"]
    assert entry["to"] == classical and entry["proper_names"] is False
    assert entry["engine_version"] and entry["change_count"] == 1
    assert entry["text_len"] == 12 and entry["result_len"] == 13
    r = client.post("/orthography", json={"text": "Менск", "to": official, "proper_names": True})
    assert r.json()["result"] == "Мінск"
    assert client.post("/orthography", json={"text": "", "to": official}).json() == {
        "result": "", "changes": []
    }


@pytest.mark.parametrize("payload", [
    {"text": "снег"}, {"text": None, "to": classical}, {"text": "снег", "to": "lacinka"},
    {"text": "снег", "to": classical, "proper_names": "false"},
    {"text": "снег", "to": official, "aggressive": True},
    {"text": "а" * 50_001, "to": official},
])
def test_api_rejects_bad_requests(payload):
    assert client.post("/orthography", json=payload).status_code == 422


def test_unavailable_engine_keeps_transliteration_working(monkeypatch):
    def missing(_):
        raise ImportError("private engine details")

    monkeypatch.setattr(bel_lat.orthography, "_load", missing)
    with pytest.raises(OrthographyUnavailable):
        convert_orthography("снег", to=classical)
    response = client.post("/orthography", json={"text": "снег", "to": classical})
    assert response.status_code == 503
    assert "private engine" not in response.text
    assert client.post("/translate", json={"text": "яе", "style": official}).status_code == 422
    assert client.post("/translate", json={"text": "яе"}).json() == {"result": "jaje"}


@engine
def test_spelling_history_examples():
    examples = client.get("/changelog").json()[0]["examples"]
    assert {ex["style"] for ex in examples} == {official, classical}
    for ex in examples:
        assert convert_orthography(ex["source"], to=ex["style"]).text == ex["after"]


def test_openapi_preserves_history_schema_and_spelling_alias():
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert "examples" in schemas["Change"]["properties"]
    assert set(schemas["OrthographyChange"]["properties"]) == {"start", "end", "from", "to"}
