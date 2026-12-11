from __future__ import annotations

import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from ..config import settings
from ..db import SessionLocal
from ..deps import load_session
from ..models import ConversationMembership, User
from ..realtime import Client, hub
from ..services import authz

router = APIRouter(tags=["realtime"])


def _authorize(token: str, tenant_id: str):
    db = SessionLocal()
    try:
        session, user = load_session(db, token)
        membership, principal = authz.require_member(db, tenant_id, user)
        conv_ids = set(
            db.scalars(
                select(ConversationMembership.conversation_id).where(
                    ConversationMembership.principal_id == principal.id,
                    ConversationMembership.status == "active",
                )
            )
        )
        return session.id, user.id, principal.id, conv_ids
    finally:
        db.close()


def _revalidate(token: str, tenant_id: str):
    db = SessionLocal()
    try:
        session, user = load_session(db, token)
        membership, principal = authz.require_member(db, tenant_id, user)
        conv_ids = set(
            db.scalars(
                select(ConversationMembership.conversation_id).where(
                    ConversationMembership.principal_id == principal.id,
                    ConversationMembership.status == "active",
                )
            )
        )
        return conv_ids
    finally:
        db.close()


@router.websocket("/realtime")
async def realtime(ws: WebSocket) -> None:
    origin = ws.headers.get("origin")
    if origin and origin.rstrip("/") not in {o.rstrip("/") for o in settings.allowed_origins}:
        await ws.close(code=4403)
        return
    token = ws.cookies.get(settings.session_cookie)
    tenant_id = ws.query_params.get("tenant_id")
    if not token or not tenant_id:
        await ws.close(code=4401)
        return
    try:
        session_id, user_id, principal_id, conv_ids = await run_in_threadpool(_authorize, token, tenant_id)
    except Exception:
        await ws.close(code=4401)
        return

    await ws.accept()
    client = Client(ws, tenant_id=tenant_id, principal_id=principal_id, user_id=user_id, session_id=session_id)
    client.conversations = conv_ids
    await hub.register(client)
    await hub.send_to(
        client,
        {
            "type": "ready",
            "event_id": session_id,
            "tenant_id": tenant_id,
            "data": {"principal_id": principal_id, "user_id": user_id},
        },
    )
    try:
        while True:
            try:
                msg = await asyncio.wait_for(ws.receive_json(), timeout=40)
            except asyncio.TimeoutError:
                await hub.send_to(client, {"type": "ping", "data": {}})
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "ping":
                try:
                    client.conversations = await run_in_threadpool(_revalidate, token, tenant_id)
                except Exception:
                    await ws.close(code=4401)
                    return
                await hub.send_to(client, {"type": "pong", "data": {}})
            elif msg.get("type") == "resync":
                try:
                    client.conversations = await run_in_threadpool(_revalidate, token, tenant_id)
                except Exception:
                    await ws.close(code=4401)
                    return
                await hub.send_to(client, {"type": "ready", "event_id": session_id, "tenant_id": tenant_id, "data": {"resync": True}})
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(client)
