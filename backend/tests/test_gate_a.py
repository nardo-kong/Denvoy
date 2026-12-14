from __future__ import annotations

import concurrent.futures
import uuid

import pytest

from .conftest import (
    TEST_PASSWORD,
    guard_test_database,
    invite_member,
    login,
    make_tenant,
    message_payload,
    new_client,
    principal_id,
)


def test_a00_guard_rejects_live_databases():
    for url in (
        "postgresql+psycopg://user:pw@db.internal:5432/messenger",
        "postgresql+psycopg://user:pw@prod-db:5432/messenger_test",
        "postgresql+psycopg://user:pw@evil:5432/messenger_test",
        "",
    ):
        with pytest.raises(RuntimeError):
            guard_test_database(url)
    guard_test_database("postgresql+psycopg://denvoy_test@db-test:5432/messenger_test")


def test_existing_account_can_accept_second_tenant_invitation(app):
    admin_a, tenant_a, _ = make_tenant(app, "join-a", "admin@join-a.test", "Join A")
    bride = invite_member(admin_a, tenant_a, "bride@join-b.test")
    before = bride.get("/api/v1/me").json()
    assert len(before["tenants"]) == 1

    admin_b, tenant_b, _ = make_tenant(app, "join-b", "admin@join-b.test", "Join B")
    inv = admin_b.post(
        f"/api/v1/tenants/{tenant_b}/admin/invitations",
        json={"email": "bride@join-b.test", "role": "member"},
    )
    assert inv.status_code == 201, inv.text
    token = inv.json()["token"]

    # Another account cannot consume an invitation addressed to bride.
    other = invite_member(admin_b, tenant_b, "other@join-b.test")
    r = other.post("/api/v1/auth/invitations/accept", json={"token": token})
    assert r.status_code == 400

    r = bride.post("/api/v1/auth/invitations/accept", json={"token": token})
    assert r.status_code == 200, r.text
    assert r.json()["already_member"] is False
    assert r.json()["tenant"]["id"] == tenant_b

    after = bride.get("/api/v1/me").json()
    assert {t["slug"] for t in after["tenants"]} == {"join-a", "join-b"}
    assert after["id"] == before["id"]

    # Original password is unchanged and the account is not duplicated.
    fresh = new_client(app)
    login(fresh, "bride@join-b.test", TEST_PASSWORD)


def test_invitation_is_consumed_at_most_once_under_concurrency(app):
    admin, tenant_id, _ = make_tenant(app, "race-inv", "admin@race-inv.test", "Race Invite")
    r = admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/invitations",
        json={"email": "race@race-inv.test", "role": "member"},
    )
    token = r.json()["token"]

    def redeem(_i: int):
        c = new_client(app)
        return c.post("/api/v1/auth/invitations/redeem", json={"token": token, "password": TEST_PASSWORD})

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(redeem, range(20)))

    ok = [r for r in results if r.status_code == 200]
    assert len(ok) == 1, [r.status_code for r in results]
    assert all(r.status_code in (200, 400, 409, 429) for r in results), [
        (r.status_code, r.text[:150]) for r in results if r.status_code not in (200, 400, 409, 429)
    ]


def test_admin_members_invitations_and_grants_ui_contracts(app):
    admin, tenant_id, _ = make_tenant(app, "admin-ui", "admin@admin-ui.test", "Admin UI")
    bride = invite_member(admin, tenant_id, "bride@admin-ui.test")
    groom = invite_member(admin, tenant_id, "groom@admin-ui.test")

    members = admin.get(f"/api/v1/tenants/{tenant_id}/admin/members").json()["items"]
    emails = {m["email"] for m in members}
    assert {"admin@admin-ui.test", "bride@admin-ui.test", "groom@admin-ui.test"} <= emails
    assert all(m["principal_id"] for m in members)

    pending = admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/invitations",
        json={"email": "later@admin-ui.test", "role": "member"},
    ).json()
    listed = admin.get(f"/api/v1/tenants/{tenant_id}/admin/invitations").json()["items"]
    assert any(i["id"] == pending["id"] and i["status"] == "active" for i in listed)
    assert admin.delete(f"/api/v1/tenants/{tenant_id}/admin/invitations/{pending['id']}").status_code == 200
    reuse = new_client(app)
    r = reuse.post("/api/v1/auth/invitations/redeem", json={"token": pending["token"], "password": TEST_PASSWORD})
    assert r.status_code == 400

    bride_p, groom_p = principal_id(bride), principal_id(groom)
    grant = admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/contact-grants",
        json={"principal_a": bride_p, "principal_b": groom_p},
    )
    assert grant.status_code == 201
    grants = admin.get(f"/api/v1/tenants/{tenant_id}/admin/contact-grants").json()["items"]
    assert len(grants) == 1
    assert admin.delete(f"/api/v1/tenants/{tenant_id}/admin/contact-grants/{grants[0]['id']}").status_code == 200


def test_mutual_contact_invite_flow_and_policy(app):
    admin, tenant_id, _ = make_tenant(app, "mutual", "admin@mutual.test", "Mutual")
    bride = invite_member(admin, tenant_id, "bride@mutual.test")
    groom = invite_member(admin, tenant_id, "groom@mutual.test")

    # Default policy is admin_only: users cannot self-serve.
    r = bride.post(f"/api/v1/tenants/{tenant_id}/contact-invites")
    assert r.status_code == 403

    r = admin.patch(f"/api/v1/tenants/{tenant_id}/admin/tenant", json={"policy": "mutual_invite"})
    assert r.status_code == 200
    invite = bride.post(f"/api/v1/tenants/{tenant_id}/contact-invites").json()
    assert invite["token"]

    # Redeeming creates a pending request, not a grant.
    r = groom.post(f"/api/v1/tenants/{tenant_id}/contact-invites/redeem", json={"token": invite["token"]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending"
    pending_grant = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": principal_id(groom)}
    )
    assert pending_grant.status_code == 403

    incoming = bride.get(f"/api/v1/tenants/{tenant_id}/contact-requests?direction=incoming").json()["items"]
    assert len(incoming) == 1
    r = bride.post(f"/api/v1/tenants/{tenant_id}/contact-requests/{incoming[0]['id']}/accept")
    assert r.status_code == 200, r.text

    contacts = bride.get(f"/api/v1/tenants/{tenant_id}/contacts").json()["items"]
    assert principal_id(groom) in {c["principal_id"] for c in contacts}
    dm = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": principal_id(groom)}
    )
    assert dm.status_code in (200, 201)


def test_last_message_does_not_leak_pre_join_history(app):
    admin, tenant_id, _ = make_tenant(app, "preview", "admin@preview.test", "Preview")
    bride = invite_member(admin, tenant_id, "bride@preview.test")
    groom = invite_member(admin, tenant_id, "groom@preview.test")
    coord = invite_member(admin, tenant_id, "coord@preview.test")
    bride_p, groom_p, coord_p = principal_id(bride), principal_id(groom), principal_id(coord)
    for a, b in ((bride_p, groom_p), (bride_p, coord_p)):
        admin.post(f"/api/v1/tenants/{tenant_id}/admin/contact-grants", json={"principal_a": a, "principal_b": b})
    conv = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations",
        json={"kind": "group", "title": "Secret", "member_ids": [groom_p]},
    ).json()["conversation"]
    bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages",
        json=message_payload("pre-join secret"),
    )
    bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/members", json={"principal_ids": [coord_p]}
    )
    listed = coord.get(f"/api/v1/tenants/{tenant_id}/conversations").json()["items"]
    item = next(i for i in listed if i["id"] == conv["id"])
    assert item["last_message"] is None
    assert item["unread_count"] == 0
    detail = coord.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}").json()["conversation"]
    assert detail["last_message"] is None


def test_idempotency_fingerprint_includes_mentions(app):
    admin, tenant_id, _ = make_tenant(app, "fingerprint", "admin@fingerprint.test", "Fingerprint")
    bride = invite_member(admin, tenant_id, "bride@fingerprint.test")
    groom = invite_member(admin, tenant_id, "groom@fingerprint.test")
    bride_p, groom_p = principal_id(bride), principal_id(groom)
    admin.post(f"/api/v1/tenants/{tenant_id}/admin/contact-grants", json={"principal_a": bride_p, "principal_b": groom_p})
    conv_id = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": groom_p}
    ).json()["conversation"]["id"]
    cid = str(uuid.uuid4())
    first = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages",
        json=message_payload("same text", cid, mentions=[groom_p]),
    )
    assert first.status_code == 201
    changed = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages",
        json=message_payload("same text", cid, mentions=[]),
    )
    assert changed.status_code == 409


def test_realtime_authorised_principals_exclude_removed_member(app):
    admin, tenant_id, _ = make_tenant(app, "rt-revoke", "admin@rt-revoke.test", "RT Revoke")
    bride = invite_member(admin, tenant_id, "bride@rt-revoke.test")
    groom = invite_member(admin, tenant_id, "groom@rt-revoke.test")
    bride_p, groom_p = principal_id(bride), principal_id(groom)
    admin.post(f"/api/v1/tenants/{tenant_id}/admin/contact-grants", json={"principal_a": bride_p, "principal_b": groom_p})
    conv_id = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": groom_p}
    ).json()["conversation"]["id"]

    from app.realtime import _allowed_principals

    assert _allowed_principals(conv_id) == {bride_p, groom_p}
    bride.delete(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/members/{groom_p}")
    assert _allowed_principals(conv_id) == {bride_p}


def test_history_pagination_150_messages(app):
    import secrets

    from app.db import SessionLocal
    from app.models import Conversation, Message

    admin, tenant_id, _ = make_tenant(app, "paging", "admin@paging.test", "Paging")
    bride = invite_member(admin, tenant_id, "bride@paging.test")
    groom = invite_member(admin, tenant_id, "groom@paging.test")
    bride_p, groom_p = principal_id(bride), principal_id(groom)
    admin.post(f"/api/v1/tenants/{tenant_id}/admin/contact-grants", json={"principal_a": bride_p, "principal_b": groom_p})
    conv_id = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": groom_p}
    ).json()["conversation"]["id"]

    db = SessionLocal()
    try:
        conv = db.get(Conversation, conv_id)
        for i in range(150):
            db.add(
                Message(
                    tenant_id=tenant_id,
                    conversation_id=conv_id,
                    seq=i + 1,
                    sender_principal_id=bride_p,
                    client_message_id=f"bulk-{i}-{secrets.token_hex(6)}",
                    content_json={"type": "text", "version": 1, "text": f"m{i}"},
                )
            )
        conv.next_seq = 151
        db.commit()
    finally:
        db.close()

    seen: list[str] = []
    before = None
    for _ in range(4):
        q = f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages?limit=50"
        if before:
            q += f"&before_seq={before}"
        page = bride.get(q).json()
        seen = [m["seq"] for m in page["items"]] + seen
        if not page["has_more"]:
            break
        before = page["next_cursor"]
    assert len(seen) == 150
    assert len(set(seen)) == 150
    assert seen[0] == "1" and seen[-1] == "150"


def test_contact_invite_is_blocked_when_policy_switches_back_to_admin_only(app):
    admin, tenant_id, _ = make_tenant(app, "policy-flip", "admin@policy-flip.test", "Policy Flip")
    a = invite_member(admin, tenant_id, "a@policy-flip.test")
    b = invite_member(admin, tenant_id, "b@policy-flip.test")
    assert admin.patch(
        f"/api/v1/tenants/{tenant_id}/admin/tenant", json={"policy": "mutual_invite"}
    ).status_code == 200
    token = a.post(f"/api/v1/tenants/{tenant_id}/contact-invites").json()["token"]
    assert admin.patch(
        f"/api/v1/tenants/{tenant_id}/admin/tenant", json={"policy": "admin_only"}
    ).status_code == 200
    r = b.post(f"/api/v1/tenants/{tenant_id}/contact-invites/redeem", json={"token": token})
    assert r.status_code == 403, r.text


def test_chat_list_paginates_more_than_50_conversations(app):
    from datetime import UTC, datetime, timedelta

    from app.db import SessionLocal
    from app.models import Conversation, ConversationMembership

    admin, tenant_id, _ = make_tenant(app, "many-chats", "admin@many-chats.test", "Many Chats")
    bride = invite_member(admin, tenant_id, "bride@many-chats.test")
    bride_p = principal_id(bride)

    db = SessionLocal()
    try:
        start = datetime.now(UTC) - timedelta(hours=1)
        for i in range(55):
            conv = Conversation(
                tenant_id=tenant_id,
                kind="group",
                title=f"Chat {i:02d}",
                owner_principal_id=bride_p,
                next_seq=1,
                last_activity_at=start + timedelta(minutes=i),
            )
            db.add(conv)
            db.flush()
            db.add(
                ConversationMembership(
                    tenant_id=tenant_id,
                    conversation_id=conv.id,
                    principal_id=bride_p,
                    role="owner",
                    joined_seq=0,
                )
            )
        db.commit()
    finally:
        db.close()

    seen: list[str] = []
    cursor = None
    for _ in range(5):
        url = f"/api/v1/tenants/{tenant_id}/conversations?include_archived=true&limit=20"
        if cursor:
            url += f"&cursor={cursor}"
        page = bride.get(url).json()
        seen += [c["id"] for c in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == 55
    assert len(set(seen)) == 55
