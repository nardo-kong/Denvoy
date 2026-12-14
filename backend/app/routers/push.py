from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_login_session, current_user, limiter, rate_limit
from ..errors import ApiError
from ..models import LoginSession, OutboxEvent, PushSubscription, User
from ..schemas import PushSubscribeIn, PushTestIn
from ..services import authz
from ..services.push import endpoint_is_safe

router = APIRouter(prefix="/tenants/{tenant_id}/push", tags=["push"])


@router.get("/public-key")
def public_key() -> dict:
    return {"public_key": settings.vapid_public_key, "enabled": bool(settings.vapid_public_key and settings.vapid_private_key)}


@router.post("/subscriptions", status_code=201, dependencies=[Depends(rate_limit("push_sub", 30, 60))])
def subscribe(
    tenant_id: str,
    payload: PushSubscribeIn,
    user: User = Depends(current_user),
    session: LoginSession = Depends(current_login_session),
    db: Session = Depends(get_db),
) -> dict:
    authz.require_member(db, tenant_id, user)
    if not settings.vapid_public_key or not settings.vapid_private_key:
        raise ApiError(503, "push_not_configured", "Web Push is not configured on this server")
    if not payload.endpoint.startswith("https://"):
        raise ApiError(422, "invalid_endpoint", "Push endpoint must be HTTPS")
    if not endpoint_is_safe(payload.endpoint):
        raise ApiError(422, "invalid_endpoint", "Push endpoint host is not allowed")

    existing = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint))
    if existing:
        # Atomic transfer: the endpoint belongs to exactly one account/session.
        existing.user_id = user.id
        existing.tenant_id = tenant_id
        existing.session_id = session.id
        existing.p256dh = payload.keys["p256dh"]
        existing.auth = payload.keys["auth"]
        existing.device_id = payload.device_id
        existing.status = "active"
        existing.last_seen_at = datetime.now(timezone.utc)
        sub = existing
    else:
        sub = PushSubscription(
            user_id=user.id,
            tenant_id=tenant_id,
            session_id=session.id,
            device_id=payload.device_id,
            endpoint=payload.endpoint,
            p256dh=payload.keys["p256dh"],
            auth=payload.keys["auth"],
        )
        db.add(sub)
    db.commit()
    return {"id": sub.id, "status": sub.status}


@router.delete("/subscriptions")
def unsubscribe(
    tenant_id: str,
    payload: PushSubscribeIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    authz.require_member(db, tenant_id, user)
    sub = db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == payload.endpoint, PushSubscription.user_id == user.id
        )
    )
    if sub:
        sub.status = "revoked"
        db.commit()
    return {"ok": True}


@router.post("/test", dependencies=[Depends(rate_limit("push_test", 5, 60))])
def send_test(
    tenant_id: str,
    payload: PushTestIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    authz.require_member(db, tenant_id, user)
    subs = db.scalars(
        select(PushSubscription).where(
            PushSubscription.user_id == user.id,
            PushSubscription.tenant_id == tenant_id,
            PushSubscription.status == "active",
        )
    ).all()
    if not subs:
        raise ApiError(409, "no_subscription", "No push subscription is registered for this device")
    for sub in subs:
        db.add(
            OutboxEvent(
                tenant_id=tenant_id,
                kind="push",
                aggregate_id=None,
                conversation_id=None,
                payload={
                    "user_id": user.id,
                    "principal_id": None,
                    "conversation_id": None,
                    "message_id": None,
                    "subscription_id": sub.id,
                    "tenant_id": tenant_id,
                    "test": True,
                },
                target_type="push",
                target_id=sub.id,
                dedupe_key=f"push-test:{uuid.uuid4()}:{sub.id}",
            )
        )
    db.commit()
    return {"queued": True, "subscriptions": len(subs)}
