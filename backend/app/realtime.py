from __future__ import annotations

import asyncio
import json
import logging
import threading
from typing import Any

import psycopg
from fastapi import WebSocket

from .config import settings

log = logging.getLogger("dv.realtime")


class Client:
    def __init__(self, ws: WebSocket, *, tenant_id: str, principal_id: str, user_id: str, session_id: str):
        self.ws = ws
        self.tenant_id = tenant_id
        self.principal_id = principal_id
        self.user_id = user_id
        self.session_id = session_id
        self.conversations: set[str] = set()
        self.lock = asyncio.Lock()


class Hub:
    def __init__(self) -> None:
        self.clients: dict[int, Client] = {}
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    async def register(self, client: Client) -> None:
        self.clients[id(client)] = client

    def unregister(self, client: Client) -> None:
        self.clients.pop(id(client), None)

    async def send_to(self, client: Client, event: dict[str, Any]) -> None:
        try:
            async with client.lock:
                await client.ws.send_json(event)
        except Exception:
            self.unregister(client)

    async def broadcast(
        self,
        *,
        tenant_id: str,
        conversation_id: str | None,
        event: dict[str, Any],
        only_principal_id: str | None = None,
        allowed_principals: set[str] | None = None,
        drop_conversation_for: tuple[str, str] | None = None,
    ) -> None:
        dead: list[int] = []
        for key, client in list(self.clients.items()):
            if client.tenant_id != tenant_id:
                continue
            if only_principal_id and client.principal_id != only_principal_id:
                continue
            if allowed_principals is not None and client.principal_id not in allowed_principals:
                continue
            if conversation_id and conversation_id not in client.conversations:
                continue
            try:
                async with client.lock:
                    await client.ws.send_json(event)
            except Exception:
                dead.append(key)
        for key in dead:
            self.clients.pop(key, None)

        if drop_conversation_for and conversation_id:
            principal_id, _ = drop_conversation_for
            for client in self.clients.values():
                if client.tenant_id == tenant_id and client.principal_id == principal_id:
                    client.conversations.discard(conversation_id)


hub = Hub()


def _dsn() -> str:
    return settings.database_url.replace("postgresql+psycopg://", "postgresql://")


def _build_event(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve a lightweight NOTIFY payload into a full client event."""
    from .db import SessionLocal
    from .models import Message
    from .services.messaging import serialize_message

    db = SessionLocal()
    try:
        kind = payload.get("kind")
        if kind in (None, "message"):
            message = db.get(Message, payload.get("message_id"))
            if not message:
                return None
            return {
                "type": "message.created",
                "event_id": message.id,
                "tenant_id": message.tenant_id,
                "conversation_id": message.conversation_id,
                "occurred_at": message.created_at.isoformat(),
                "data": {"message": serialize_message(db, message, include_reply_text=False)},
            }
        if kind == "read.updated":
            return {
                "type": "read.updated",
                "event_id": payload.get("conversation_id", ""),
                "tenant_id": payload.get("tenant_id"),
                "conversation_id": payload.get("conversation_id"),
                "data": {
                    "principal_id": payload.get("principal_id"),
                    "last_read_seq": payload.get("last_read_seq"),
                },
            }
        if kind == "action.updated":
            return {
                "type": "message.action_updated",
                "event_id": payload.get("invocation_id", ""),
                "tenant_id": payload.get("tenant_id"),
                "conversation_id": payload.get("conversation_id"),
                "data": payload,
            }
        if kind in ("member.changed", "conversation.updated", "access.revoked", "contact.changed"):
            return {
                "type": kind,
                "event_id": payload.get("conversation_id", ""),
                "tenant_id": payload.get("tenant_id"),
                "conversation_id": payload.get("conversation_id"),
                "data": payload,
            }
        return None
    finally:
        db.close()


def _allowed_principals(conversation_id: str) -> set[str]:
    """Authoritative membership check performed for every realtime message event."""
    from sqlalchemy import select

    from .db import SessionLocal
    from .models import ConversationMembership, Principal, TenantMember, User

    db = SessionLocal()
    try:
        rows = db.execute(
            select(ConversationMembership.principal_id)
            .join(Principal, Principal.id == ConversationMembership.principal_id)
            .join(TenantMember, (TenantMember.tenant_id == Principal.tenant_id) & (TenantMember.user_id == Principal.user_id))
            .join(User, User.id == Principal.user_id)
            .where(
                ConversationMembership.conversation_id == conversation_id,
                ConversationMembership.status == "active",
                Principal.status == "active",
                Principal.kind == "human",
                TenantMember.status == "active",
                User.status == "active",
            )
        ).all()
        return {r[0] for r in rows}
    finally:
        db.close()


def listen_loop(stop: threading.Event) -> None:
    """Dedicated LISTEN connection; NOTIFY is only a wake-up, DB is the source of truth."""
    while not stop.is_set():
        try:
            with psycopg.connect(_dsn(), autocommit=True) as conn:
                conn.execute(f"LISTEN { 'dv_events' }")
                log.info("realtime listener connected")
                for notify in conn.notifies():
                    if stop.is_set():
                        return
                    try:
                        payload = json.loads(notify.payload)
                    except json.JSONDecodeError:
                        continue
                    event = _build_event(payload)
                    if not event or hub.loop is None:
                        continue
                    allowed = None
                    if payload.get("kind") in (None, "message", "read.updated", "action.updated") and payload.get("conversation_id"):
                        allowed = _allowed_principals(payload["conversation_id"])
                        if not allowed:
                            continue
                    only = None
                    if payload.get("kind") in ("contact.changed", "conversation.updated", "member.changed"):
                        only = payload.get("principal_id")
                    asyncio.run_coroutine_threadsafe(
                        hub.broadcast(
                            tenant_id=payload.get("tenant_id", ""),
                            conversation_id=payload.get("conversation_id"),
                            event=event,
                            only_principal_id=only,
                            allowed_principals=allowed,
                            drop_conversation_for=(payload["principal_id"], payload["conversation_id"])
                            if payload.get("kind") == "access.revoked" and payload.get("principal_id")
                            else None,
                        ),
                        hub.loop,
                    )
        except Exception as exc:  # pragma: no cover - reconnect path
            log.warning("realtime listener error: %s", exc)
            stop.wait(2.0)


def start_listener() -> tuple[threading.Event, threading.Thread]:
    stop = threading.Event()
    thread = threading.Thread(target=listen_loop, args=(stop,), daemon=True, name="dv-notify")
    thread.start()
    return stop, thread
