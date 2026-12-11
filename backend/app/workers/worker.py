from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import random
import signal
import socket
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal
from ..models import (
    Agent,
    AgentConversationGrant,
    AgentCredential,
    Conversation,
    ConversationMembership,
    OutboxEvent,
    Principal,
    PushSubscription,
)
from ..services.crypto import decrypt_secret
from ..services.push import send_web_push

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("dv.worker")

LEASE_SECONDS = 60
BACKOFF = [1, 5, 30, 120, 600, 1800]

stop_requested = False


def _stop(*_args) -> None:
    global stop_requested
    stop_requested = True


def claim_jobs(db: Session, limit: int = 20) -> list[OutboxEvent]:
    now = datetime.now(timezone.utc)
    claim_token = str(uuid.uuid4())
    stmt = text(
        """
        UPDATE outbox_events SET state='processing', claim_token=:token,
               lease_until=now() + interval '60 seconds', attempts=attempts+1,
               updated_at=now()
        WHERE id IN (
            SELECT id FROM outbox_events
            WHERE state='pending' AND next_attempt_at <= now()
            ORDER BY next_attempt_at
            LIMIT :limit
            FOR UPDATE SKIP LOCKED
        )
        RETURNING id
        """
    )
    ids = [row[0] for row in db.execute(stmt, {"token": claim_token, "limit": limit})]
    db.commit()
    if not ids:
        return []
    return list(db.scalars(select(OutboxEvent).where(OutboxEvent.id.in_(ids))))


def _callback_allowed(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http"):
        return False
    if settings.app_env == "production" and parsed.scheme != "https":
        return False
    if parsed.username or parsed.password or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            if not settings.webhook_allow_private:
                return False
    return True


def _webhook_secret(db: Session, agent_id: str) -> tuple[str, str] | None:
    cred = db.scalar(
        select(AgentCredential)
        .where(AgentCredential.agent_id == agent_id, AgentCredential.revoked_at.is_(None))
        .order_by(AgentCredential.created_at.desc())
    )
    if not cred or not cred.webhook_secret_enc:
        return None
    return cred.key_id, decrypt_secret(cred.webhook_secret_enc)


def _deliver_webhook(db: Session, event: OutboxEvent) -> tuple[bool, str | None]:
    agent = db.get(Agent, event.target_id)
    if not agent or agent.status != "active" or not agent.callback_url:
        return False, "agent inactive or missing callback (cancelled)"

    grant = db.scalar(
        select(AgentConversationGrant).where(
            AgentConversationGrant.agent_id == agent.id,
            AgentConversationGrant.conversation_id == event.conversation_id,
            AgentConversationGrant.active.is_(True),
        )
    )
    agent_principal = db.scalar(select(Principal).where(Principal.agent_id == agent.id))
    membership = (
        db.scalar(
            select(ConversationMembership).where(
                ConversationMembership.conversation_id == event.conversation_id,
                ConversationMembership.principal_id == agent_principal.id if agent_principal else "",
                ConversationMembership.status == "active",
            )
        )
        if agent_principal
        else None
    )
    if not grant or not membership:
        event.state = "cancelled"
        event.last_error_redacted = "grant or membership revoked"
        db.commit()
        return True, None

    secret = _webhook_secret(db, agent.id)
    if not secret:
        return False, "no webhook secret"
    key_id, plaintext = secret

    if not _callback_allowed(agent.callback_url):
        return False, "callback host blocked by SSRF policy"

    body = dict(event.payload)
    body["event_id"] = event.id
    body["occurred_at"] = event.created_at.isoformat()
    raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    timestamp = str(int(time.time()))
    signature = hmac.new(
        plaintext.encode("utf-8"), f"{timestamp}.{event.id}.".encode("utf-8") + raw, hashlib.sha256
    ).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Messenger-Event-Id": event.id,
        "X-Messenger-Timestamp": timestamp,
        "X-Messenger-Key-Id": key_id,
        "X-Messenger-Signature": f"sha256={signature}",
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(settings.webhook_read_timeout, connect=settings.webhook_connect_timeout)) as client:
            resp = client.post(agent.callback_url, content=raw, headers=headers)
    except httpx.HTTPError as exc:
        return False, f"network error: {type(exc).__name__}"

    if 200 <= resp.status_code < 300:
        return True, None
    if resp.status_code in (408, 429) or resp.status_code >= 500:
        return False, f"HTTP {resp.status_code}"
    event.state = "failed"
    event.last_error_redacted = f"permanent HTTP {resp.status_code}"
    db.commit()
    return True, None


def _deliver_push(db: Session, event: OutboxEvent) -> tuple[bool, str | None]:
    payload = event.payload
    user_id = payload.get("user_id")
    if not user_id:
        return True, None
    if not settings.vapid_public_key or not settings.vapid_private_key:
        event.state = "cancelled"
        event.last_error_redacted = "push not configured"
        db.commit()
        return True, None

    # Re-check authorisation and read state before sending.
    if payload.get("conversation_id") and payload.get("principal_id"):
        membership = db.scalar(
            select(ConversationMembership).where(
                ConversationMembership.conversation_id == payload["conversation_id"],
                ConversationMembership.principal_id == payload["principal_id"],
                ConversationMembership.status == "active",
            )
        )
        if not membership or membership.muted:
            event.state = "cancelled"
            db.commit()
            return True, None
        if payload.get("seq") and int(payload["seq"]) <= membership.last_read_seq:
            event.state = "cancelled"
            db.commit()
            return True, None

    subs = db.scalars(
        select(PushSubscription).where(
            PushSubscription.user_id == user_id, PushSubscription.status == "active"
        )
    ).all()
    if not subs:
        return True, None

    note = {
        "title": "Agent Messenger",
        "body": "You have a new message" if not payload.get("test") else "Test notification",
        "tenant_id": payload.get("tenant_id"),
        "conversation_id": payload.get("conversation_id"),
        "message_id": payload.get("message_id"),
        "event_id": event.id,
    }
    data = json.dumps(note, separators=(",", ":")).encode("utf-8")

    failed = False
    for sub in subs:
        try:
            status = send_web_push(sub.endpoint, sub.p256dh, sub.auth, data)
        except Exception as exc:
            log.warning("push send failed: %s", type(exc).__name__)
            failed = True
            continue
        if status in (404, 410):
            sub.status = "expired"
        elif status == 429 or status >= 500:
            failed = True
    db.commit()
    return (not failed), (None if not failed else "push provider error")


def process_event(db: Session, event: OutboxEvent) -> None:
    if event.kind == "agent.webhook":
        ok, error = _deliver_webhook(db, event)
    elif event.kind == "push":
        ok, error = _deliver_push(db, event)
    else:
        ok, error = True, "unknown event kind"

    if event.state in ("cancelled", "failed", "dead_letter"):
        db.commit()
        return
    if ok:
        event.state = "succeeded"
        event.last_error_redacted = error
    else:
        if event.attempts >= settings.webhook_max_attempts:
            event.state = "dead_letter"
            event.last_error_redacted = (error or "failed")[:300]
        else:
            delay = BACKOFF[min(event.attempts - 1, len(BACKOFF) - 1)] * (0.5 + random.random())
            event.state = "pending"
            event.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
            event.last_error_redacted = (error or "failed")[:300]
    event.claim_token = None
    event.lease_until = None
    db.commit()


def requeue_expired_leases(db: Session) -> int:
    result = db.execute(
        text(
            "UPDATE outbox_events SET state='pending', claim_token=NULL, lease_until=NULL "
            "WHERE state='processing' AND lease_until < now()"
        )
    )
    db.commit()
    return result.rowcount or 0


def main() -> None:
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log.info("worker started")
    last_heartbeat = 0.0
    while not stop_requested:
        db = SessionLocal()
        try:
            requeue_expired_leases(db)
            events = claim_jobs(db)
            for event in events:
                if stop_requested:
                    break
                try:
                    process_event(db, event)
                except Exception:
                    log.exception("event processing failed; releasing lease")
                    db.rollback()
                    event.state = "pending"
                    event.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=30)
                    event.claim_token = None
                    event.lease_until = None
                    db.commit()
            if time.monotonic() - last_heartbeat > 30:
                last_heartbeat = time.monotonic()
                stats = db.execute(
                    text("SELECT state, count(*) FROM outbox_events GROUP BY state")
                ).all()
                log.info("heartbeat outbox=%s", dict(stats))
        finally:
            db.close()
        time.sleep(1.0 if events else 2.0)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
