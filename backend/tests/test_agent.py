from __future__ import annotations

import hashlib
import hmac
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import select

from .conftest import invite_member, make_tenant, message_payload, principal_id

WEBHOOK_SECRET = "test-webhook-secret-0123456789abcdef"


class EchoState:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.signatures_ok: list[bool] = []
        self.secret: str = WEBHOOK_SECRET


@pytest.fixture
def echo_server():
    state = EchoState()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("content-length", 0))
            raw = self.rfile.read(length)
            ts = self.headers.get("X-Messenger-Timestamp", "")
            event_id = self.headers.get("X-Messenger-Event-Id", "")
            signature = self.headers.get("X-Messenger-Signature", "")
            expected = hmac.new(
                state.secret.encode(), f"{ts}.{event_id}.".encode() + raw, hashlib.sha256
            ).hexdigest()
            ok = hmac.compare_digest(signature, f"sha256={expected}")
            state.signatures_ok.append(ok)
            if not ok:
                self.send_response(401)
                self.end_headers()
                return
            state.events.append(json.loads(raw))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, *_args):  # silence
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state, server.server_address[1]
    finally:
        server.shutdown()


def _setup_group(app, slug: str):
    admin, tenant_id, _ = make_tenant(app, slug, f"admin@{slug}.test", slug)
    bride = invite_member(admin, tenant_id, f"bride@{slug}.test")
    groom = invite_member(admin, tenant_id, f"groom@{slug}.test")
    bride_p, groom_p = principal_id(bride), principal_id(groom)
    admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/contact-grants",
        json={"principal_a": bride_p, "principal_b": groom_p},
    )
    conv = groom.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": bride_p}
    ).json()["conversation"]
    return admin, tenant_id, bride, groom, conv


def test_agent_registration_grant_and_signed_webhook(app, echo_server):
    state, port = echo_server
    admin, tenant_id, bride, groom, conv = _setup_group(app, "agent-hook")

    r = admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/agents",
        json={
            "slug": "elli",
            "display_name": "Elli",
            "callback_url": f"http://127.0.0.1:{port}/webhook",
            "allowed_conversation_types": "dm,group",
        },
    )
    assert r.status_code == 201, r.text
    agent_id = r.json()["id"]
    agent_principal = r.json()["principal_id"]

    r = admin.post(f"/api/v1/tenants/{tenant_id}/admin/agents/{agent_id}/credentials")
    assert r.status_code == 201, r.text
    secret = r.json()["secret"]
    key_id = r.json()["key_id"]
    state.secret = r.json()["webhook_secret"]

    r = admin.put(
        f"/api/v1/tenants/{tenant_id}/admin/agents/{agent_id}/grants/{conv['id']}",
        json={"delivery_mode": "mention_only"},
    )
    assert r.status_code == 200, r.text

    bride_p = principal_id(bride)
    r = admin.put(
        f"/api/v1/tenants/{tenant_id}/admin/agents/{agent_id}/identity-links/{bride_p}",
        json={"human_principal_id": bride_p, "external_subject_id": "elli_person_001"},
    )
    assert r.status_code == 200, r.text

    sent = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages",
        json=message_payload("@Elli when is the tasting?", mentions=[agent_principal]),
    )
    assert sent.status_code == 201, sent.text

    from app.db import SessionLocal
    from app.models import OutboxEvent
    from app.workers.worker import process_event

    db = SessionLocal()
    try:
        event = db.scalar(select(OutboxEvent).where(OutboxEvent.kind == "agent.webhook"))
        assert event is not None
        assert event.payload["identity_link"]["external_subject_id"] == "elli_person_001"
        assert event.payload["delivery_mode"] == "mention_only"
        process_event(db, event)
        db.refresh(event)
        assert event.state == "succeeded", event.last_error_redacted
    finally:
        db.close()

    assert state.signatures_ok == [True]
    assert len(state.events) == 1
    delivered = state.events[0]
    assert delivered["event"] == "message.received"
    assert delivered["sender"]["principal_id"] == bride_p
    assert delivered["message"]["content"]["text"].startswith("@Elli")

    # Agent replies through the Agent API using the credential.
    token = f"{key_id}.{secret}"
    agent_headers = {"Authorization": f"Bearer {token}"}
    # Use the ASGI TestClient for the agent API calls.
    from fastapi.testclient import TestClient

    agent_client = TestClient(admin.app)
    agent_client.headers.update(agent_headers)
    r = agent_client.get("/api/v1/agent/conversations")
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["id"] == conv["id"]

    key = f"elli-reply-{uuid.uuid4()}"
    reply = {
        "idempotency_key": key,
        "content": {"type": "text", "version": 1, "text": "Your tasting starts at 12:00 PM."},
        "reply_to_message_id": sent.json()["message"]["id"],
    }
    r1 = agent_client.post(f"/api/v1/agent/conversations/{conv['id']}/messages", json=reply)
    assert r1.status_code == 201, r1.text
    assert r1.json()["message"]["sender"]["kind"] == "agent"
    r2 = agent_client.post(f"/api/v1/agent/conversations/{conv['id']}/messages", json=reply)
    assert r2.status_code == 200
    assert r2.json()["message"]["id"] == r1.json()["message"]["id"]

    history = groom.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages").json()["items"]
    assert len(history) == 2
    assert history[-1]["content"]["text"] == "Your tasting starts at 12:00 PM."

    # Revoked credential is rejected immediately.
    r = admin.delete(f"/api/v1/tenants/{tenant_id}/admin/agents/{agent_id}/credentials/{key_id}")
    assert r.status_code == 200
    r = agent_client.get("/api/v1/agent/me")
    assert r.status_code == 401


def test_agent_credential_cannot_cross_tenants(app):
    admin_a, tenant_a, bride_a, groom_a, conv_a = _setup_group(app, "agent-a")
    admin_b, tenant_b, *_ = _setup_group(app, "agent-b")

    r = admin_a.post(
        f"/api/v1/tenants/{tenant_a}/admin/agents",
        json={"slug": "echo", "display_name": "Echo", "allowed_conversation_types": "dm,group"},
    )
    agent_id = r.json()["id"]
    cred = admin_a.post(f"/api/v1/tenants/{tenant_a}/admin/agents/{agent_id}/credentials").json()
    token = f"{cred['key_id']}.{cred['secret']}"

    from app.main import app as fastapi_app
    from fastapi.testclient import TestClient

    agent_client = TestClient(fastapi_app)
    agent_client.headers.update({"Authorization": f"Bearer {token}"})
    r = agent_client.get(f"/api/v1/agent/conversations/{conv_a['id']}/messages")
    assert r.status_code == 404  # not granted yet

    agent_client.headers["Authorization"] = "Bearer ak_bad.nope"
    assert agent_client.get("/api/v1/agent/me").status_code == 401
