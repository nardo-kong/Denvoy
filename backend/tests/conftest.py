from __future__ import annotations

import os
import secrets
import uuid
from urllib.parse import urlparse

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")


def guard_test_database(url: str) -> None:
    """Refuse anything that is not an explicitly disposable test database."""
    if not url:
        raise RuntimeError("TEST_DATABASE_URL is required; tests never fall back to a live database")
    if os.environ.get("APP_ENV") == "production":
        raise RuntimeError("Refusing to run tests with APP_ENV=production")
    raw = url.replace("postgresql+psycopg://", "postgresql://")
    parsed = urlparse(raw)
    database = parsed.path.lstrip("/")
    host = (parsed.hostname or "").lower()
    if database != "messenger_test":
        raise RuntimeError(f"Refusing destructive test run against database '{database}'; expected 'messenger_test'")
    if "prod" in host or host not in {"db-test", "dv-postgres", "localhost", "127.0.0.1"}:
        raise RuntimeError(f"Refusing test run against host '{host}'")


guard_test_database(TEST_DATABASE_URL)

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("TRUSTED_ORIGINS", "http://testserver,http://localhost:5173")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("WEBHOOK_ALLOW_PRIVATE", "true")
os.environ["SINGLE_TENANT"] = "false"
os.environ.setdefault("APP_SECRET_KEY", secrets.token_hex(32))

import psycopg
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text

TEST_DSN = TEST_DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")
ADMIN_DSN = TEST_DSN.rsplit("/", 1)[0] + "/postgres"

# Generated per run so no reusable credential literal lives in the repository.
TEST_PASSWORD = secrets.token_urlsafe(18)


def _ensure_database() -> None:
    try:
        conn = psycopg.connect(ADMIN_DSN, autocommit=True)
    except psycopg.OperationalError as exc:
        raise RuntimeError(
            "test PostgreSQL is not reachable; start it with "
            "`docker compose -p denvoy-test -f docker-compose.test.yml up -d --wait`"
        ) from exc
    with conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname='messenger_test'").fetchone()
        if not exists:
            conn.execute("CREATE DATABASE messenger_test")


@pytest.fixture(scope="session", autouse=True)
def _database() -> None:
    _ensure_database()
    cfg = Config(str(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")))
    cfg.set_main_option("script_location", str(os.path.join(os.path.dirname(__file__), "..", "migrations")))
    command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def _clean_tables():
    from app.db import engine

    tables = [
        "message_mentions",
        "messages",
        "agent_conversation_grants",
        "conversation_context_links",
        "identity_links",
        "agent_credentials",
        "agents",
        "conversation_memberships",
        "conversations",
        "contact_grants",
        "invitations",
        "sessions",
        "tenant_members",
        "principals",
        "users",
        "tenants",
        "outbox_events",
        "audit_logs",
    ]
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY CASCADE"))
    from app.deps import limiter

    limiter._hits.clear()
    yield


@pytest.fixture
def app():
    from app.main import app as fastapi_app

    return fastapi_app


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


def new_client(app) -> TestClient:
    return TestClient(app)


def login(c: TestClient, email: str, password: str = TEST_PASSWORD) -> dict:
    r = c.post("/api/v1/auth/login", json={"email": email, "password": password, "device_label": "pytest"})
    assert r.status_code == 200, r.text
    c.headers["x-csrf-token"] = c.cookies["dv_csrf"]
    return r.json()


def seed_operator(email: str = "ops@platform.test", password: str = TEST_PASSWORD) -> str:
    from app.db import SessionLocal
    from app.models import User
    from app.security import hash_password

    db = SessionLocal()
    try:
        existing = db.scalar(select(User).where(User.normalized_email == email))
        if existing:
            return existing.id
        u = User(
            normalized_email=email,
            display_name="Operator",
            password_hash=hash_password(password),
            is_platform_operator=True,
        )
        db.add(u)
        db.commit()
        return u.id
    finally:
        db.close()


def make_tenant(app, slug: str, admin_email: str, name: str) -> tuple[TestClient, str, str]:
    """Create a tenant via the platform API and redeem the first admin invite."""
    seed_operator()
    op = new_client(app)
    login(op, "ops@platform.test")
    r = op.post(
        "/api/v1/platform/tenants",
        json={"slug": slug, "name": name, "admin_email": admin_email},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    token = body["invitation"]["token"]
    admin = new_client(app)
    r = admin.post(
        "/api/v1/auth/invitations/redeem",
        json={"token": token, "password": TEST_PASSWORD, "display_name": f"{slug} admin"},
    )
    assert r.status_code == 200, r.text
    admin.headers["x-csrf-token"] = admin.cookies["dv_csrf"]
    return admin, body["tenant"]["id"], admin_email


def invite_member(admin: TestClient, tenant_id: str, email: str, role: str = "member", password: str = TEST_PASSWORD) -> TestClient:
    r = admin.post(
        f"/api/v1/tenants/{tenant_id}/admin/invitations",
        json={"email": email, "role": role, "display_name": email.split("@")[0]},
    )
    assert r.status_code == 201, r.text
    token = r.json()["token"]
    c = new_client(admin.app)
    r = c.post(
        "/api/v1/auth/invitations/redeem",
        json={"token": token, "password": password, "display_name": email.split("@")[0]},
    )
    assert r.status_code == 200, r.text
    c.headers["x-csrf-token"] = c.cookies["dv_csrf"]
    return c


def principal_id(c: TestClient) -> str:
    me = c.get("/api/v1/me").json()
    tenants = me["tenants"]
    assert tenants, me
    return tenants[0]["principal_id"]


def message_payload(text: str = "hello", cid: str | None = None, mentions: list[str] | None = None) -> dict:
    return {
        "client_message_id": cid or str(uuid.uuid4()),
        "content": {"type": "text", "version": 1, "text": text},
        "mentions": [{"principal_id": m} for m in (mentions or [])],
    }
