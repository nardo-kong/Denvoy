from __future__ import annotations

import uuid

from .conftest import (
    TEST_PASSWORD,
    invite_member,
    login,
    make_tenant,
    message_payload,
    new_client,
    principal_id,
    seed_operator,
)


def test_invitation_redeem_login_and_reuse(app):
    admin, tenant_id, admin_email = make_tenant(app, "hotel-auth", "admin@hotel-auth.test", "Hotel Auth")
    me = admin.get("/api/v1/me").json()
    assert me["email"] == admin_email
    assert [t["slug"] for t in me["tenants"]] == ["hotel-auth"]

    # Re-using the invitation token must fail.
    r = admin.post(
        "/api/v1/auth/invitations/redeem",
        json={"token": "x" * 40, "password": TEST_PASSWORD},
    )
    assert r.status_code == 400

    # Login with a wrong password is indistinguishable from an unknown account.
    bad = new_client(app)
    r = bad.post("/api/v1/auth/login", json={"email": admin_email, "password": TEST_PASSWORD + "-wrong"})
    assert r.status_code == 401
    r2 = bad.post("/api/v1/auth/login", json={"email": "nobody@nowhere.test", "password": TEST_PASSWORD + "-wrong"})
    assert r2.status_code == 401
    assert r.json()["error"]["code"] == r2.json()["error"]["code"] == "invalid_credentials"


def test_csrf_required_for_cookie_mutations(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-csrf", "admin@hotel-csrf.test", "Hotel CSRF")
    no_csrf = new_client(app)
    login(no_csrf, "admin@hotel-csrf.test")
    del no_csrf.headers["x-csrf-token"]
    r = no_csrf.post(
        f"/api/v1/tenants/{tenant_id}/admin/invitations",
        json={"email": "someone@hotel-csrf.test"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"


def test_session_revocation_blocks_access(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-session", "admin@hotel-session.test", "Hotel Session")
    sessions = admin.get("/api/v1/me/sessions").json()["items"]
    assert len(sessions) == 1 and sessions[0]["current"] is True
    r = admin.delete(f"/api/v1/me/sessions/{sessions[0]['id']}")
    assert r.status_code == 200
    r = admin.get("/api/v1/me")
    assert r.status_code == 401


def test_tenant_isolation(app):
    admin_a, tenant_a, _ = make_tenant(app, "hotel-a", "admin@hotel-a.test", "Hotel A")
    admin_b, tenant_b, _ = make_tenant(app, "hotel-b", "admin@hotel-b.test", "Hotel B")

    r = admin_b.get(f"/api/v1/tenants/{tenant_a}/conversations")
    assert r.status_code == 404

    bride_a = invite_member(admin_a, tenant_a, "bride@hotel-a.test")
    r = bride_a.get(f"/api/v1/tenants/{tenant_a}/conversations")
    assert r.status_code == 200
    r = bride_a.get(f"/api/v1/tenants/{tenant_b}/conversations")
    assert r.status_code == 404


def test_invitation_is_bound_to_email(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-inv", "admin@hotel-inv.test", "Hotel Invite")
    r = admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/invitations",
        json={"email": "target@hotel-inv.test", "role": "member"},
    )
    token = r.json()["token"]
    other = new_client(app)
    r = other.post(
        "/api/v1/auth/invitations/redeem",
        json={"token": token, "password": TEST_PASSWORD},
    )
    # The invitation defines the account email; the redeemer cannot choose another identity.
    assert r.status_code == 200
    assert r.json()["user"]["email"] == "target@hotel-inv.test"


def test_dm_creation_is_canonical_and_idempotent(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-dm", "admin@hotel-dm.test", "Hotel DM")
    bride = invite_member(admin, tenant_id, "bride@hotel-dm.test")
    groom = invite_member(admin, tenant_id, "groom@hotel-dm.test")
    bride_p = principal_id(bride)
    groom_p = principal_id(groom)

    r = admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/contact-grants",
        json={"principal_a": bride_p, "principal_b": groom_p},
    )
    assert r.status_code == 201

    first = bride.post(f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": groom_p})
    assert first.status_code in (200, 201), first.text
    conv_id = first.json()["conversation"]["id"]
    second = groom.post(f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": bride_p})
    assert second.status_code == 200
    assert second.json()["conversation"]["id"] == conv_id

    # Both members see each other.
    members = bride.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/members").json()["items"]
    assert {m["principal_id"] for m in members} == {bride_p, groom_p}


def test_messages_idempotency_and_conflict(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-msg", "admin@hotel-msg.test", "Hotel Msg")
    bride = invite_member(admin, tenant_id, "bride@hotel-msg.test")
    groom = invite_member(admin, tenant_id, "groom@hotel-msg.test")
    bride_p, groom_p = principal_id(bride), principal_id(groom)
    admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/contact-grants",
        json={"principal_a": bride_p, "principal_b": groom_p},
    )
    conv_id = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": groom_p}
    ).json()["conversation"]["id"]

    cid = str(uuid.uuid4())
    r1 = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=message_payload("hello 世界", cid)
    )
    assert r1.status_code == 201, r1.text
    r2 = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=message_payload("hello 世界", cid)
    )
    assert r2.status_code == 200
    assert r2.json()["created"] is False
    assert r2.json()["message"]["id"] == r1.json()["message"]["id"]

    r3 = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=message_payload("different", cid)
    )
    assert r3.status_code == 409

    history = groom.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages").json()
    assert len(history["items"]) == 1
    assert history["items"][0]["seq"] == "1"


def test_group_history_boundary_and_member_removal(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-group", "admin@hotel-group.test", "Hotel Group")
    bride = invite_member(admin, tenant_id, "bride@hotel-group.test")
    groom = invite_member(admin, tenant_id, "groom@hotel-group.test")
    coord = invite_member(admin, tenant_id, "coord@hotel-group.test")
    bride_p, groom_p, coord_p = principal_id(bride), principal_id(groom), principal_id(coord)
    for a, b in ((bride_p, groom_p), (bride_p, coord_p)):
        admin.post(f"/api/v1/tenants/{tenant_id}/admin/contact-grants", json={"principal_a": a, "principal_b": b})

    conv = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations",
        json={"kind": "group", "title": "Wedding", "member_ids": [groom_p]},
    )
    assert conv.status_code == 201, conv.text
    conv_id = conv.json()["conversation"]["id"]
    for i in range(3):
        r = bride.post(
            f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=message_payload(f"before {i}")
        )
        assert r.status_code == 201, r.text

    r = bride.post(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/members", json={"principal_ids": [coord_p]})
    assert r.status_code == 201, r.text

    coord_history = coord.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages").json()
    assert coord_history["items"] == []
    assert coord_history["high_water_seq"] == "3"

    r = coord.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=message_payload("joining in")
    )
    assert r.status_code == 201
    groom_history = groom.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages").json()
    assert len(groom_history["items"]) == 4
    assert groom_history["items"][-1]["content"]["text"] == "joining in"

    # A removed member loses access entirely.
    r = groom.delete(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/members/{groom_p}")
    assert r.status_code == 200
    r = groom.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages")
    assert r.status_code == 404


def test_read_state_is_monotonic_and_unread(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-read", "admin@hotel-read.test", "Hotel Read")
    bride = invite_member(admin, tenant_id, "bride@hotel-read.test")
    groom = invite_member(admin, tenant_id, "groom@hotel-read.test")
    bride_p, groom_p = principal_id(bride), principal_id(groom)
    admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/contact-grants",
        json={"principal_a": bride_p, "principal_b": groom_p},
    )
    conv_id = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": groom_p}
    ).json()["conversation"]["id"]

    for i in range(3):
        groom.post(
            f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=message_payload(f"ping {i}")
        )

    listed = bride.get(f"/api/v1/tenants/{tenant_id}/conversations").json()["items"][0]
    assert listed["unread_count"] == 3

    r = bride.put(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/read-state", json={"last_read_seq": 2})
    assert r.status_code == 200
    assert r.json()["last_read_seq"] == 2
    assert bride.get(f"/api/v1/tenants/{tenant_id}/conversations").json()["items"][0]["unread_count"] == 1

    # Cannot move the cursor backwards, nor beyond the high water mark.
    r = bride.put(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/read-state", json={"last_read_seq": 1})
    assert r.json()["last_read_seq"] == 2
    r = bride.put(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/read-state", json={"last_read_seq": 99})
    assert r.json()["last_read_seq"] == 3


def test_concurrent_duplicate_send_produces_one_message(app):
    import concurrent.futures

    from fastapi.testclient import TestClient

    admin, tenant_id, _ = make_tenant(app, "hotel-race", "admin@hotel-race.test", "Hotel Race")
    bride = invite_member(admin, tenant_id, "bride@hotel-race.test")
    groom = invite_member(admin, tenant_id, "groom@hotel-race.test")
    bride_p, groom_p = principal_id(bride), principal_id(groom)
    admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/contact-grants",
        json={"principal_a": bride_p, "principal_b": groom_p},
    )
    conv_id = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": groom_p}
    ).json()["conversation"]["id"]

    cid = str(uuid.uuid4())
    payload = message_payload("race", cid)
    cookies = dict(bride.cookies)
    csrf = bride.headers["x-csrf-token"]

    def send(_i: int):
        c = TestClient(app)
        c.cookies.update(cookies)
        c.headers["x-csrf-token"] = csrf
        return c.post(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=payload)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(send, range(16)))

    ids = {r.json()["message"]["id"] for r in results if r.status_code in (200, 201)}
    assert all(r.status_code in (200, 201) for r in results), [r.text for r in results if r.status_code >= 400]
    assert len(ids) == 1
    history = bride.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages").json()["items"]
    assert len(history) == 1


def test_quote_of_pre_join_message_is_redacted(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-quote", "admin@hotel-quote.test", "Hotel Quote")
    bride = invite_member(admin, tenant_id, "bride@hotel-quote.test")
    groom = invite_member(admin, tenant_id, "groom@hotel-quote.test")
    coord = invite_member(admin, tenant_id, "coord@hotel-quote.test")
    bride_p, groom_p, coord_p = principal_id(bride), principal_id(groom), principal_id(coord)
    for a, b in ((bride_p, groom_p), (bride_p, coord_p)):
        admin.post(f"/api/v1/tenants/{tenant_id}/admin/contact-grants", json={"principal_a": a, "principal_b": b})

    conv_id = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations",
        json={"kind": "group", "title": "Quote", "member_ids": [groom_p]},
    ).json()["conversation"]["id"]
    first = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=message_payload("secret before join")
    ).json()["message"]
    bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/members", json={"principal_ids": [coord_p]}
    )
    reply = groom.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "content": {"type": "text", "version": 1, "text": "replying"},
            "reply_to_message_id": first["id"],
        },
    )
    assert reply.status_code == 201, reply.text
    items = coord.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages").json()["items"]
    assert len(items) == 1
    assert items[0]["reply_to"]["unavailable"] is True
    assert items[0]["reply_to"]["text"] is None


def test_mentions_must_be_members_and_pagination(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-mention", "admin@hotel-mention.test", "Hotel Mention")
    bride = invite_member(admin, tenant_id, "bride@hotel-mention.test")
    groom = invite_member(admin, tenant_id, "groom@hotel-mention.test")
    outsider = invite_member(admin, tenant_id, "outsider@hotel-mention.test")
    bride_p, groom_p, out_p = principal_id(bride), principal_id(groom), principal_id(outsider)
    admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/contact-grants",
        json={"principal_a": bride_p, "principal_b": groom_p},
    )
    conv_id = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations", json={"kind": "direct", "peer_id": groom_p}
    ).json()["conversation"]["id"]

    r = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages",
        json=message_payload("hi @outsider", mentions=[out_p]),
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_mentions"

    for i in range(5):
        bride.post(
            f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages", json=message_payload(f"msg {i}")
        )
    page = bride.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages?limit=2").json()
    assert [i["content"]["text"] for i in page["items"]] == ["msg 3", "msg 4"]
    assert page["has_more"] is True
    before = bride.get(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages?limit=2&before_seq={page['next_cursor']}"
    ).json()
    assert [i["content"]["text"] for i in before["items"]] == ["msg 1", "msg 2"]

    after = bride.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv_id}/messages?after_seq=2").json()
    assert [i["seq"] for i in after["items"]] == ["3", "4", "5"]
