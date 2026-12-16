from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from .conftest import principal_id
from .test_agent import _setup_group


def _agent_client(app, admin, tenant_id: str, conv_id: str, slug: str = "card-agent"):
    r = admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/agents",
        json={
            "slug": slug,
            "display_name": "Card Agent",
            "callback_url": "http://127.0.0.1:9/webhook",
            "allowed_conversation_types": "dm,group",
        },
    )
    assert r.status_code == 201, r.text
    agent_id = r.json()["id"]
    cred = admin.post(f"/api/v1/tenants/{tenant_id}/admin/agents/{agent_id}/credentials").json()
    r = admin.put(
        f"/api/v1/tenants/{tenant_id}/admin/agents/{agent_id}/grants/{conv_id}",
        json={"delivery_mode": "observe_all"},
    )
    assert r.status_code == 200, r.text
    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {cred['key_id']}.{cred['secret']}"})
    return client, agent_id


def _card(**overrides):
    card = {
        "type": "card",
        "version": 1,
        "title": "Knowledge base answer",
        "fallback_text": "Resolved? Resolved / Not resolved",
        "blocks": [
            {"type": "markdown", "text": "**Answer:** Request leave in the portal."},
            {"type": "facts", "items": [{"label": "Issue", "value": "How to request leave"}]},
            {"type": "source", "title": "Leave policy", "url": "https://example.test/kb/leave"},
            {"type": "divider"},
            {"type": "status", "status": "pending", "label": "Awaiting feedback"},
            {
                "type": "actions",
                "actions": [
                    {"id": "resolved", "label": "Resolved", "style": "primary", "value": {"token": "tok-1"}},
                    {"id": "not_resolved", "label": "Not resolved", "style": "secondary", "value": {"token": "tok-2"}},
                ],
            },
        ],
    }
    card.update(overrides)
    return card


def test_card_message_persists_and_history_preview(app):
    admin, tenant_id, bride, groom, conv = _setup_group(app, "card-persist")
    agent, _ = _agent_client(app, admin, tenant_id, conv["id"])
    body = {
        "idempotency_key": f"card-{uuid.uuid4()}",
        "content": _card(),
        "reply_to_message_id": None,
    }
    r = agent.post(f"/api/v1/agent/conversations/{conv['id']}/messages", json=body)
    assert r.status_code == 201, r.text
    message = r.json()["message"]
    assert message["content"]["type"] == "card"
    assert message["preview"].startswith("Resolved?")

    history = bride.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages").json()["items"]
    assert history[-1]["content"]["type"] == "card"
    assert history[-1]["content"]["blocks"][-1]["actions"][0]["id"] == "resolved"

    # Invalid card: duplicate action ids rejected by schema.
    bad = _card()
    bad["blocks"][-1]["actions"][1]["id"] = "resolved"
    r = agent.post(
        f"/api/v1/agent/conversations/{conv['id']}/messages",
        json={"idempotency_key": f"bad-{uuid.uuid4()}", "content": bad},
    )
    assert r.status_code == 422

    # Invalid source URL rejected.
    bad_url = _card()
    bad_url["blocks"][2]["url"] = "javascript:alert(1)"
    r = agent.post(
        f"/api/v1/agent/conversations/{conv['id']}/messages",
        json={"idempotency_key": f"bad-url-{uuid.uuid4()}", "content": bad_url},
    )
    assert r.status_code == 422


def test_action_invocation_auth_idempotency_status_and_webhook(app):
    admin, tenant_id, bride, groom, conv = _setup_group(app, "card-action")
    agent, agent_id = _agent_client(app, admin, tenant_id, conv["id"])
    sent = agent.post(
        f"/api/v1/agent/conversations/{conv['id']}/messages",
        json={"idempotency_key": f"card-{uuid.uuid4()}", "content": _card()},
    )
    assert sent.status_code == 201, sent.text
    msg = sent.json()["message"]

    from app.db import SessionLocal
    from app.models import MessageActionInvocation, OutboxEvent

    # Unauthorised user (not a member) gets 404.
    outsider = TestClient(app)
    _, other_tenant, other_email = _setup_group(app, "card-outsider")[:3]
    # Use the outsider as a real new client not in this conversation/tenant.
    r = outsider.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages/{msg['id']}/actions/resolved",
        json={},
    )
    assert r.status_code in (401, 403, 404)

    body = {"client_action_id": f"click-{uuid.uuid4()}"}
    r1 = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages/{msg['id']}/actions/resolved",
        json=body,
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["created"] is True
    assert r1.json()["action"]["status"] == "submitted"

    # Duplicate click (different client id) returns same invocation, no second webhook.
    r2 = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages/{msg['id']}/actions/resolved",
        json={"client_action_id": f"click-{uuid.uuid4()}"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["created"] is False
    assert r2.json()["action"]["invocation_id"] == r1.json()["action"]["invocation_id"]

    db = SessionLocal()
    try:
        events = list(
            db.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.kind == "agent.webhook",
                    OutboxEvent.payload["event"].astext == "message.action_invoked",
                )
            )
        )
        assert len(events) == 1
        payload = events[0].payload
        assert payload["message"]["action_id"] == "resolved"
        assert payload["message"]["value"]["token"] == "tok-1"
        assert payload["actor"]["principal_id"] == principal_id(bride)
        assert payload["message"]["id"] == msg["id"]
        assert events[0].target_id == agent_id
    finally:
        db.close()

    # Agent marks the action completed; same-invocation state is returned to the actor.
    r = agent.post(
        f"/api/v1/agent/conversations/{conv['id']}/messages/{msg['id']}/actions/resolved/status",
        json={"actor_principal_id": principal_id(bride), "status": "completed", "result": {"outcome": "resolved"}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["action"]["status"] == "completed"

    # Cross-device: a second login as the same actor sees the state in history.
    from .conftest import TEST_PASSWORD, new_client, login

    bride2 = new_client(app)
    login(bride2, "bride@card-action.test", TEST_PASSWORD)
    history = bride2.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages").json()["items"]
    state = history[-1]["action_states"]["resolved"]
    assert state["status"] == "completed"
    assert state["result"]["outcome"] == "resolved"

    # Another member has an independent state (not the actor's invocation).
    history_g = groom.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages").json()["items"]
    assert "resolved" not in history_g[-1]["action_states"]


def test_expired_action_is_rejected_without_webhook(app):
    admin, tenant_id, bride, groom, conv = _setup_group(app, "card-expiry")
    agent, _ = _agent_client(app, admin, tenant_id, conv["id"])
    card = _card()
    card["blocks"][-1]["actions"][0]["expires_at"] = "2020-01-01T00:00:00Z"
    sent = agent.post(
        f"/api/v1/agent/conversations/{conv['id']}/messages",
        json={"idempotency_key": f"card-{uuid.uuid4()}", "content": card},
    )
    assert sent.status_code == 201, sent.text
    msg = sent.json()["message"]
    r = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages/{msg['id']}/actions/resolved",
        json={},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "action_expired"
    from app.db import SessionLocal
    from app.models import OutboxEvent

    db = SessionLocal()
    try:
        events = db.scalars(
            select(OutboxEvent).where(OutboxEvent.payload["event"].astext == "message.action_invoked")
        ).all()
        assert events == []
    finally:
        db.close()


def test_generic_non_helpdesk_agent_card_reuses_framework(app):
    admin, tenant_id, bride, groom, conv = _setup_group(app, "card-generic")
    agent, agent_id = _agent_client(app, admin, tenant_id, conv["id"], slug="approvals-agent")
    card = {
        "type": "card",
        "version": 1,
        "title": "Expense approval",
        "fallback_text": "Approve expense 42? Approve / Reject",
        "blocks": [
            {"type": "text", "text": "A purchase request needs your decision."},
            {"type": "facts", "items": [{"label": "Vendor", "value": "Acme Supplies"}, {"label": "Amount", "value": "HKD 1,280"}]},
            {"type": "actions", "actions": [
                {"id": "approve", "label": "Approve", "style": "primary", "value": {"token": "approval-42"}},
                {"id": "reject", "label": "Reject", "style": "danger", "value": {"token": "approval-42"}},
            ]},
        ],
    }
    sent = agent.post(
        f"/api/v1/agent/conversations/{conv['id']}/messages",
        json={"idempotency_key": f"generic-{uuid.uuid4()}", "content": card},
    )
    assert sent.status_code == 201, sent.text
    msg = sent.json()["message"]
    assert msg["content"]["title"] == "Expense approval"

    r = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages/{msg['id']}/actions/approve",
        json={"client_action_id": f"a-{uuid.uuid4()}"},
    )
    assert r.status_code == 200, r.text
    # A second different action on the same card is blocked for this actor.
    r2 = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages/{msg['id']}/actions/reject",
        json={"client_action_id": f"b-{uuid.uuid4()}"},
    )
    assert r2.status_code == 409
    assert r2.json()["error"]["code"] == "action_already_used"


def test_card_sets_push_preview_and_fallback_text(app):
    admin, tenant_id, bride, groom, conv = _setup_group(app, "card-push")
    agent, _ = _agent_client(app, admin, tenant_id, conv["id"])
    from app.db import SessionLocal
    from app.models import OutboxEvent, Principal, PushSubscription, User

    db = SessionLocal()
    try:
        bride_p = db.get(Principal, principal_id(bride))
        sub = PushSubscription(
            user_id=bride_p.user_id,
            tenant_id=tenant_id,
            endpoint=f"https://example.test/push/{uuid.uuid4()}",
            p256dh="x" * 40,
            auth="y" * 20,
            status="active",
        )
        db.add(sub)
        db.commit()
        assert db.get(User, bride_p.user_id) is not None
    finally:
        db.close()

    r = agent.post(
        f"/api/v1/agent/conversations/{conv['id']}/messages",
        json={"idempotency_key": f"push-{uuid.uuid4()}", "content": _card()},
    )
    assert r.status_code == 201, r.text
    db = SessionLocal()
    try:
        push = db.scalar(select(OutboxEvent).where(OutboxEvent.kind == "push").order_by(OutboxEvent.created_at.desc()))
        assert push is not None
        assert push.payload["preview"].startswith("Resolved?")
        assert push.payload["sender_name"] == "Card Agent"
    finally:
        db.close()
