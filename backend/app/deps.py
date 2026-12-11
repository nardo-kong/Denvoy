from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .errors import ApiError, unauthenticated
from .models import LoginSession, TenantMember, User
from .security import hash_token

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is None:
        return
    if origin.rstrip("/") not in {o.rstrip("/") for o in settings.allowed_origins}:
        raise ApiError(403, "origin_not_allowed", "Request origin is not allowed")


def enforce_csrf(request: Request) -> None:
    if request.method not in UNSAFE_METHODS:
        return
    if request.url.path in ("/api/v1/auth/login", "/api/v1/auth/invitations/redeem", "/api/v1/auth/reset"):
        return
    session_token = request.cookies.get(settings.session_cookie)
    if not session_token:
        return
    header = request.headers.get("x-csrf-token")
    cookie = request.cookies.get(settings.csrf_cookie)
    if not header or not cookie or header != cookie:
        raise ApiError(403, "csrf_failed", "CSRF validation failed")


def load_session(db: Session, token: str) -> tuple[LoginSession, User]:
    session = db.scalar(select(LoginSession).where(LoginSession.token_hash == hash_token(token)))
    now = utcnow()
    if (
        not session
        or session.revoked_at is not None
        or session.idle_expires_at < now
        or session.absolute_expires_at < now
    ):
        raise unauthenticated()
    user = db.get(User, session.user_id)
    if not user or user.status != "active":
        raise unauthenticated()
    # Touch at most once a minute to avoid a write on every request.
    if now - session.last_seen_at > timedelta(seconds=60):
        session.last_seen_at = now
        session.idle_expires_at = now + timedelta(days=settings.session_idle_days)
        db.commit()
    return session, user


def current_session(request: Request, db: Session = Depends(get_db)) -> tuple[LoginSession, User]:
    token = request.cookies.get(settings.session_cookie)
    if not token:
        raise unauthenticated()
    return load_session(db, token)


def current_user(ctx: tuple[LoginSession, User] = Depends(current_session)) -> User:
    return ctx[1]


def current_login_session(ctx: tuple[LoginSession, User] = Depends(current_session)) -> LoginSession:
    return ctx[0]


def require_operator(user: User = Depends(current_user)) -> User:
    if not user.is_platform_operator:
        raise ApiError(403, "forbidden", "Platform operator only")
    return user


class _RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window: float) -> None:
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise ApiError(429, "rate_limited", "Too many requests", {"retry_after": int(window)})
        q.append(now)


limiter = _RateLimiter()


def rate_limit(scope: str, limit: int, window: float = 60.0):
    def dependency(request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        limiter.check(f"{scope}:{ip}", limit, window)

    return dependency


def tenant_role(db: Session, tenant_id: str, user_id: str) -> TenantMember | None:
    return db.scalar(
        select(TenantMember).where(TenantMember.tenant_id == tenant_id, TenantMember.user_id == user_id)
    )
