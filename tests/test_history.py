from datetime import date

from fastapi.testclient import TestClient
import pytest

import bel_lat
from service import history
from service.main import app

client = TestClient(app)


@pytest.mark.parametrize("language", ["be", "ru", "en"])
def test_changelog(language):
    response = client.get("/changelog", params={"lang": language})
    assert response.status_code == 200
    entries = response.json()
    assert [entry["version"] for entry in entries][-5:] == ["3.0.3", "3.0.2", "3.0.1", "2.0.1", "2.0.0"]
    dates = [date.fromisoformat(item["date"]) for item in entries]
    assert dates == sorted(dates, reverse=True)
    for entry in entries:
        assert entry["examples"] and entry["title"] and entry["description"]
        assert language not in entry
        for ex in entry["examples"]:
            styles = ["lacinka", "geo-2000", "geo-2023"] if ex["style"] == "all" else [ex["style"]]
            for style in styles:
                if style in ("narkamauka", "taraskievica"):
                    assert ex["before"] is None
                else:
                    assert bel_lat.translate(ex["source"], style=style) == ex["after"]
            assert ex["before"] != ex["after"]


def test_changelog_default_language_and_invalid():
    assert client.get("/changelog").json() == client.get("/changelog?lang=be").json()
    assert client.get("/changelog?lang=fr").status_code == 422


def test_unavailable_history_does_not_break_conversion(monkeypatch, tmp_path):
    monkeypatch.setattr(history, "HISTORY", tmp_path / "missing.json")
    assert client.get("/changelog").status_code == 503
    assert client.post("/translate", json={"text": "надзея"}).json() == {"result": "nadzieja"}
