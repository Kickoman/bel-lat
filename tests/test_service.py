import pytest
from fastapi.testclient import TestClient

from service.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_translate_default_style():
    response = client.post("/translate", json={"text": "прывітанне, сусвет"})
    assert response.status_code == 200
    assert response.json() == {"result": "pryvitannie, susviet"}


def test_translate_geo_2023_style():
    response = client.post(
        "/translate", json={"text": "Шчучыншчына", "style": "geo-2023"}
    )
    assert response.status_code == 200
    assert response.json() == {"result": "Shchuchynshchyna"}


@pytest.mark.parametrize(
    "style, expected",
    [
        ("lacinka", "sałaŭji, siamji"),
        ("geo-2000", "salaŭi, siamji"),
        ("geo-2023", "salawi, siamji"),
    ],
)
def test_translate_i_after_short_u_and_apostrophe(style, expected):
    response = client.post(
        "/translate", json={"text": "салаўі, сям'і", "style": style}
    )
    assert response.status_code == 200
    assert response.json() == {"result": expected}


@pytest.mark.parametrize(
    "style, expected",
    [
        ("lacinka", "Jaje maluje Hanna"),
        ("geo-2000", "Jaje maliuje Hanna"),
        ("geo-2023", "Jaje maliuje Ganna"),
    ],
)
def test_translate_consecutive_iotated_vowels(style, expected):
    response = client.post(
        "/translate", json={"text": "Яе малюе Ганна", "style": style}
    )
    assert response.status_code == 200
    assert response.json() == {"result": expected}


def test_translate_custom_replacements():
    response = client.post(
        "/translate",
        json={"text": "№", "custom_replacements": [["№", ["#"]]]},
    )
    assert response.status_code == 200
    assert response.json() == {"result": "#"}


def test_translate_single_value_custom_replacement_after_symbol():
    response = client.post(
        "/translate",
        json={"text": "(е)", "custom_replacements": [["е", ["e"]]]},
    )
    assert response.status_code == 200
    assert response.json() == {"result": "(e)"}


def test_translate_invalid_style_returns_422():
    response = client.post(
        "/translate", json={"text": "прывітанне", "style": "invalid-style"}
    )
    assert response.status_code == 422
