"""Small persistent outbox for one bel-lat deployment."""
from contextlib import contextmanager
import http.client
import json
from pathlib import Path
import sqlite3
import time

from service.logging_setup import get_logger

log = get_logger(stream="internal")
DAY = 86400
TTL = 7 * DAY
WINDOW = 600


class RateLimit(Exception):
    pass


class Outbox:
    def __init__(self, path: Path):
        self.path = path
        self.last_report = None

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=2)
        try:
            db.execute("PRAGMA secure_delete=ON")
            # Serialise the deduplication / quota checks and the ensuing insert.
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS receipts (
                id TEXT PRIMARY KEY, created INTEGER NOT NULL, sender TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS quota ON receipts(sender, created)")
            db.execute("""CREATE TABLE IF NOT EXISTS pending (
                id TEXT PRIMARY KEY, body TEXT NOT NULL, created INTEGER NOT NULL,
                due INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0)""")
            db.execute("CREATE INDEX IF NOT EXISTS pending_due ON pending(due)")
            db.execute("CREATE TABLE IF NOT EXISTS stats (name TEXT PRIMARY KEY, n INTEGER)")
            db.execute("INSERT OR IGNORE INTO stats VALUES ('lost', 0)")

    def enqueue(self, key: str, body: str, sender: str, now: int) -> bool:
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM receipts WHERE id=?", (key,)).fetchone():
                return False
            count, first = db.execute(
                "SELECT count(*), min(created) FROM receipts WHERE sender=? AND created>?",
                (sender, now - WINDOW),
            ).fetchone()
            if count >= 5:
                raise RateLimit(first + WINDOW - now)
            db.execute("INSERT INTO receipts VALUES (?, ?, ?)", (key, now, sender))
            db.execute("INSERT INTO pending (id, body, created, due) VALUES (?, ?, ?, ?)",
                       (key, body, now, now))
        return True

    def maintain(self, now: int):
        with self.transaction() as db:
            expired = db.execute("DELETE FROM pending WHERE created<=?", (now - TTL,)).rowcount
            db.execute("DELETE FROM receipts WHERE created<=?", (now - TTL,))
            db.execute("UPDATE receipts SET sender=NULL WHERE sender IS NOT NULL AND created<=?",
                       (now - WINDOW,))
            if expired:
                db.execute("UPDATE stats SET n=n+? WHERE name='lost'", (expired,))
            lost = db.execute("SELECT n FROM stats WHERE name='lost'").fetchone()[0]
            count, oldest, urgent = db.execute(
                "SELECT count(*), min(created), count(*) FILTER (WHERE created<=?) FROM pending",
                (now - 6 * DAY,),
            ).fetchone()
        if expired:
            log.warning("feedback_expired", count=expired)
        status = dict(pending=count, oldest_seconds=now - oldest if count else 0,
                      urgent=urgent, expires_at=oldest + TTL if count else 0, lost=lost)
        log.info("feedback_queue", **status)
        self.last_report = now
        return status

    def tick(self, send, now: int):
        if self.last_report is None or now - self.last_report >= 60:
            self.maintain(now)
        if send is None:
            return False
        with self.transaction() as db:
            row = db.execute(
                "SELECT id, body, attempts FROM pending WHERE due<=? AND created>? ORDER BY due LIMIT 1",
                (now, now - TTL),
            ).fetchone()
            if not row:
                return False
            key, body, attempts = row
            # A short lease survives restarts. Never keep a database lock during HTTP.
            db.execute("UPDATE pending SET due=? WHERE id=?", (now + 60, key))
        try:
            retry_after = send(body)
        except Exception:
            # URLs and provider errors can contain credentials. Do not log them.
            retry_after = 0
        with self.transaction() as db:
            if retry_after is None:
                db.execute("DELETE FROM pending WHERE id=?", (key,))
            else:
                delay = max(min(60 * 2 ** min(attempts, 6), 3600), retry_after)
                db.execute("UPDATE pending SET attempts=attempts+1, due=? WHERE id=?",
                           (now + delay, key))
        if retry_after is None:
            log.info("feedback_delivered")
        else:
            log.warning("feedback_failed", retry_in=delay)
        return True

    def run(self, stop, send):
        while not stop.is_set():
            try:
                active = self.tick(send, int(time.time()))
                stop.wait(1 if active else 3)
            except Exception:
                log.error("feedback_worker_unavailable")
                stop.wait(30)


def telegram_sender(token: str, chat_id: str):
    """Only sendMessage. Never touch the bot's webhook or incoming updates."""
    def send(text: str) -> int | None:
        payload = {"chat_id": chat_id, "text": text, "link_preview_options": {"is_disabled": True}}
        conn = http.client.HTTPSConnection("api.telegram.org", timeout=8)
        try:
            conn.request("POST", f"/bot{token}/sendMessage", json.dumps(payload),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            data = json.load(response)
            if response.status == 200 and data.get("ok") is True:
                return None
            return int(data.get("parameters", {}).get("retry_after", 0))
        finally:
            conn.close()

    return send
