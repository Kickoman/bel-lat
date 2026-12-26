from concurrent.futures import ThreadPoolExecutor
import json
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from service import feedback, outbox
from service.main import app
from service.outbox import DAY, TTL, Outbox

NOW = 1_798_000_000


def note(**kw):
    return {"type": "feedback", "language": "be", "submission_id": str(uuid4()),
            "message": "A private note", **kw}


def report(**kw):
    return {"type": "error", "language": "ru", "submission_id": str(uuid4()), "style": "geo-2000",
            "source": "Яе", "result": "Jaie", "expected": "Jaje", "comment": "private issue", **kw}


@pytest.fixture
def queue(tmp_path):
    box = Outbox(tmp_path / "outbox.sqlite3")
    box.initialize()
    return box


@pytest.fixture
def client(queue, monkeypatch):
    monkeypatch.setattr(app.state, "outbox", queue, raising=False)
    monkeypatch.setenv("FEEDBACK_BOT_TOKEN", "test-token")
    monkeypatch.setenv("FEEDBACK_TRUST_PROXY", "1")
    return TestClient(app)


def test_api_accepts_both_kinds_and_does_not_log_bodies(client, queue, monkeypatch):
    from service import logging_setup
    logs = []
    def capture(_, __, data):
        logs.append(data.copy())
        return data
    processors = logging_setup.structlog.get_config()["processors"]
    processors.insert(-1, capture)
    try:
        for item in (report(contact="private@example.org"), note()):
            r = client.post("/feedback", json=item, headers={"x-real-ip": "198.51.100.1"})
            assert r.status_code == 202 and r.json() == {"status": "accepted"}
    finally:
        processors.remove(capture)
    with queue.transaction() as db:
        issue, message = [row[0] for row in db.execute("SELECT body FROM pending ORDER BY rowid")]
    assert "geo-2000" in issue and "Jaie" in issue and "Jaje" in issue and "private@example.org" in issue
    assert "A private note" in message and "Стыль" not in message and "Jaie" not in message
    assert "198.51.100.1" not in message + issue
    assert "feedback_accepted" in str(logs)
    for marker in ["private issue", "A private note", "private@example.org", "test-token"]:
        assert marker not in str(logs)


@pytest.mark.parametrize("item", [
    note(message=" "), note(contact="x"*151), note(message="x"*1501),
    note(language="de"), note(source="unwanted"), note(submission_id="bad"), note(type="unknown"),
    report(style="unknown"), report(comment="x"*1501), report(source="x"*501),
    report(result="x"*501), report(expected="x"*501), report(expected=" "), report(source=""),
    report(result="\x00"), report(message="wrong field"),
])
def test_bad_input(client, item):
    assert client.post("/feedback", json=item).status_code == 422


def test_honeypot(client, queue):
    assert client.post("/feedback", json=note(website="spam")).status_code == 202
    assert queue.maintain(NOW)["pending"] == 0


def test_rate_and_retries(client, queue):
    first = note()
    for data in [first, note(), note(), note(), note(), first]:
        assert client.post("/feedback", json=data).status_code == 202
    blocked = client.post("/feedback", json=note(), headers={"X-Forwarded-For": "spoof"})
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["Retry-After"]) <= 600
    assert client.post("/feedback", json=note(), headers={"X-Real-IP": "192.0.2.3"}).status_code == 202
    with queue.transaction() as db:
        assert db.execute("SELECT count(*) FROM pending").fetchone()[0] == 6


def test_rate_window(queue):
    for i in range(5):
        queue.enqueue(str(i), "text", "sender", NOW)
    with pytest.raises(outbox.RateLimit):
        queue.enqueue("new", "text", "sender", NOW + 599)
    assert queue.enqueue("new", "text", "sender", NOW + 600)
    queue.maintain(NOW + 601)
    with queue.transaction() as db:
        assert db.execute("SELECT count(sender) FROM receipts").fetchone()[0] == 1


def test_concurrent_duplicate_and_restart(queue):
    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(lambda _: queue.enqueue("id", "example", "sender", NOW), range(10)))
    assert results.count(True) == 1
    restarted = Outbox(queue.path)
    restarted.initialize()
    sent = []
    assert restarted.tick(sent.append, NOW)
    assert sent == ["example"]
    assert not restarted.enqueue("id", "example", "sender", NOW + 30)
    assert not restarted.tick(sent.append, NOW + 31)
    assert b"example" not in queue.path.read_bytes()


def test_retry_delay_and_cleanup_even_when_provider_down(queue):
    queue.enqueue("1", "sensitive", "sender", NOW)
    def offline(body):
        raise TimeoutError("do not log")
    assert queue.tick(offline, NOW)
    assert not queue.tick(offline, NOW + 59)
    assert queue.tick(lambda body: 500, NOW + 60)
    assert not queue.tick(offline, NOW + 559)
    assert queue.tick(offline, NOW + 560)
    assert queue.maintain(NOW + 6 * DAY - 1)["urgent"] == 0
    warning = queue.maintain(NOW + 6 * DAY)
    assert warning["urgent"] == 1 and warning["expires_at"] == NOW + TTL
    sent = []
    assert not queue.tick(sent.append, NOW + TTL)
    assert not sent
    assert queue.maintain(NOW + TTL + 60) == dict(
        pending=0, urgent=0, lost=1, oldest_seconds=0, expires_at=0)
    assert b"sensitive" not in queue.path.read_bytes()
    with queue.transaction() as db:
        assert db.execute("SELECT count(*) FROM receipts").fetchone()[0] == 0


def test_storage_failure_isolated(client, queue, monkeypatch):
    monkeypatch.setattr(queue, "path", queue.path.parent)
    assert client.post("/feedback", json=note()).status_code == 503
    assert client.get("/health").status_code == 200
    assert client.post("/translate", json={"text": "яе"}).json() == {"result": "jaje"}


def test_disabled_and_configured_worker(tmp_path, monkeypatch):
    from threading import Event
    monkeypatch.setenv("FEEDBACK_DB", str(tmp_path / "state" / "feedback.sqlite3"))
    monkeypatch.delenv("FEEDBACK_BOT_TOKEN", raising=False)
    with TestClient(app) as c:
        assert c.post("/feedback", json=note()).status_code == 503
        assert c.get("/health").status_code == 200
    monkeypatch.setenv("FEEDBACK_BOT_TOKEN", "token")
    monkeypatch.setenv("FEEDBACK_CHAT_ID", "chat")
    delivered = Event()
    monkeypatch.setattr(feedback, "telegram_sender", lambda token, chat: lambda msg: delivered.set())
    with TestClient(app) as c:
        assert c.post("/feedback", json=note()).status_code == 202
        assert delivered.wait(6)


def test_provider_retry_and_plain_message(monkeypatch):
    replies = [(429, {"parameters": {"retry_after": 480}}), (200, {"ok": True})]
    class Connection:
        def __init__(self, host, timeout):
            assert host == "api.telegram.org"
        def request(self, method, path, body, headers):
            assert method == "POST" and path == "/botfoo/sendMessage"
            assert json.loads(body) == {"chat_id": "id", "text": "<test>",
                                        "link_preview_options": {"is_disabled": True}}
        def getresponse(self):
            self.status, data = replies.pop(0)
            self.read = lambda: json.dumps(data)
            return self
        def close(self):
            pass
    monkeypatch.setattr(outbox.http.client, "HTTPSConnection", Connection)
    send = outbox.telegram_sender("foo", "id")
    assert send("<test>") == 480
    assert send("<test>") is None


@pytest.mark.parametrize("style,names,label", [
    ("narkamauka", False, "не"), ("taraskievica", True, "так"),
])
def test_orthography_report(client, queue, style, names, label):
    item = report(style=style, proper_names=names, source="снег", result="сьнег")
    assert client.post("/feedback", json=item).status_code == 202
    with queue.transaction() as db:
        body, = db.execute("SELECT body FROM pending").fetchone()
    assert f"Правапіс: {style}" in body
    assert f"Слоўнік імёнаў і назваў: {label}" in body
    assert "снег" in body and "сьнег" in body


@pytest.mark.parametrize("item", [
    report(style="narkamauka"), report(style="taraskievica", proper_names=1),
    report(proper_names=False), report(proper_names=None), note(proper_names=False),
])
def test_inconsistent_orthography_report(client, item):
    assert client.post("/feedback", json=item).status_code == 422
