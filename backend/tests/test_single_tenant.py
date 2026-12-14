from __future__ import annotations

import pytest

from .conftest import TEST_PASSWORD, new_client


@pytest.fixture
def single(app, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "single_tenant", True)
    monkeypatch.setattr(settings, "instance_slug", "main")
    monkeypatch.setattr(settings, "instance_name", "Main Workspace")
    monkeypatch.setattr(settings, "instance_admin_email", "owner@main.test")
    monkeypatch.setattr(settings, "allow_public_signup", True)
    return app


def register(client, email: str, name: str, password: str = TEST_PASSWORD):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": name, "device_label": "pytest"},
    )


def test_public_registration_creates_one_workspace_and_admin(single):
    c = new_client(single)
    r = register(c, "owner@main.test", "Owner")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["role"] == "admin"
    assert len(body["tenants"]) == 1
    assert body["tenants"][0]["name"] == "Main Workspace"
    assert body["tenants"][0]["contact_policy"] == "mutual_invite"

    me = c.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["single_tenant"] is True
    assert len(me.json()["tenants"]) == 1
    assert me.json()["tenants"][0]["role"] == "admin"


def test_second_registration_is_member_and_can_login(single):
    c = new_client(single)
    assert register(c, "owner@main.test", "Owner").status_code == 201
    d = new_client(single)
    r = register(d, "member@main.test", "Member")
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "member"

    e = new_client(single)
    login = e.post("/api/v1/auth/login", json={"email": "member@main.test", "password": TEST_PASSWORD})
    assert login.status_code == 200, login.text
    assert len(login.json()["tenants"]) == 1


def test_registration_rejects_duplicate_and_short_password(single):
    c = new_client(single)
    assert register(c, "dupe@main.test", "Dupe").status_code == 201
    assert register(new_client(single), "dupe@main.test", "Dupe 2").status_code == 409

    d = new_client(single)
    r = d.post(
        "/api/v1/auth/register",
        json={"email": "short@main.test", "password": "short", "display_name": "Short"},
    )
    assert r.status_code == 422
    assert d.get("/api/v1/me").status_code == 401


def test_registration_can_be_disabled(single, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "allow_public_signup", False)
    r = register(new_client(single), "closed@main.test", "Closed")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "registration_closed"


def test_self_registration_is_not_available_in_multi_tenant_mode(app, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "single_tenant", False)
    monkeypatch.setattr(settings, "allow_public_signup", True)
    r = register(new_client(app), "no-instance@main.test", "No Instance")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "registration_requires_instance"


def test_first_registrant_becomes_admin_when_no_admin_email_is_configured(single, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "instance_admin_email", "")
    first = new_client(single)
    r = register(first, "first@main.test", "First")
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "admin"

    second = new_client(single)
    r = register(second, "second@main.test", "Second")
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "member"
