"""Echo Agent: reference connector proving the generic Agent Gateway.

- Verifies signed webhooks before enqueueing (event-id dedupe in SQLite).
- Replies to direct messages and to messages that mention it.
- Exposes /send for an administrator-triggered proactive message.
"""
from __future__ import annotations

import json
import os
import queue
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from common.messenger import MessengerClient, parse_event, verify_signature

BASE_URL = os.environ.get("MESSENGER_BASE_URL", "http://api:8000")
AGENT_TOKEN = os.environ.get("AGENT_TOKEN", "")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")
AGENT_NAME = os.environ.get("AGENT_NAME", "echo")
ADMIN_TOKEN = os.environ.get("ECHO_ADMIN_TOKEN", "echo-admin")
DB_PATH = os.environ.get("ECHO_DB", "/data/echo.db")

client = MessengerClient(BASE_URL, AGENT_TOKEN)
work: queue.Queue[dict] = queue.Queue()


def store() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS seen (event_id TEXT PRIMARY KEY, seen_at TEXT DEFAULT CURRENT_TIMESTAMP)")
    return conn


def already_seen(event_id: str) -> bool:
    with store() as conn:
        try:
            conn.execute("INSERT INTO seen(event_id) VALUES (?)", (event_id,))
            return False
        except sqlite3.IntegrityError:
            return True


def handle_event(event: dict) -> None:
    if event.get("event") != "message.received":
        return
    message = event.get("message") or {}
    sender = event.get("sender") or {}
    if sender.get("type") != "human":
        return
    mentions = event.get("mentions") or []
    me = client.me()
    if me.get("agent_id") != event.get("agent_id"):
        return  # another agent's delivery (e.g. shared demo callback)
    agent_principal = me["principal_id"]
    is_dm = (event.get("conversation") or {}).get("type") == "direct"
    if not is_dm and agent_principal not in mentions:
        return
    text = (message.get("content") or {}).get("text", "")
    reply = f"Echo ({AGENT_NAME}) received: {text[:400]}"
    try:
        client.send(
            event["conversation"]["id"],
            reply,
            idempotency_key=f"echo-reply-{event['event_id']}",
            reply_to=message.get("id"),
        )
    except Exception as exc:  # keep the worker alive; the platform will retry delivery
        print(f"echo reply failed: {type(exc).__name__}", flush=True)


def worker() -> None:
    while True:
        event = work.get()
        try:
            handle_event(event)
        finally:
            work.task_done()


class Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, body: dict) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            self._json(200, {"status": "ok", "agent": AGENT_NAME})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("content-length", 0))
        raw = self.rfile.read(length)
        if self.path.startswith("/webhook"):
            if not verify_signature(WEBHOOK_SECRET, dict(self.headers), raw):
                self._json(401, {"error": "bad signature"})
                return
            event = parse_event(raw)
            event_id = event.get("event_id", "")
            if not event_id or already_seen(event_id):
                self._json(200, {"ok": True, "duplicate": True})
                return
            work.put(event)
            self._json(202, {"ok": True, "enqueued": True})
            return

        if self.path == "/send":
            if self.headers.get("authorization") != f"Bearer {ADMIN_TOKEN}":
                self._json(401, {"error": "unauthorized"})
                return
            body = json.loads(raw or b"{}")
            try:
                result = client.send(
                    body["conversation_id"],
                    body["text"],
                    idempotency_key=body.get("idempotency_key") or f"echo-proactive-{body['conversation_id']}-{body['text'][:20]}",
                )
                self._json(200, {"ok": True, "message_id": result["message"]["id"]})
            except Exception as exc:
                self._json(502, {"error": type(exc).__name__})
            return

        self._json(404, {"error": "not found"})

    def log_message(self, *_args):
        return


def main() -> None:
    threading.Thread(target=worker, daemon=True).start()
    port = int(os.environ.get("PORT", "9000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"echo agent listening on :{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
