from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user
from ..errors import ApiError, forbidden, not_found
from ..models import (
    Agent,
    ContactGrant,
    Conversation,
    ConversationMembership,
    Message,
    Principal,
    TenantMember,
    User,
)
from ..schemas import (
    ConversationCreateIn,
    ConversationPatchIn,
    MembersAddIn,
    MessageIn,
    PreferencesIn,
    ReadStateIn,
)
from ..services import authz
from ..services.audit import audit
from ..services.messaging import (
    REALTIME_CHANNEL,
    create_message,
    latest_message,
    members_public,
    serialize_message,
    unread_count,
)

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["conversations"])


# ---- helpers ---------------------------------------------------------------------------------


def encode_cursor(payload: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> dict:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        return json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
    except Exception:
        raise ApiError(422, "invalid_cursor", "Invalid pagination cursor") from None


def notify(db: Session, kind: str, **payload: Any) -> None:
    body = {"kind": kind, **payload}
    db.execute(text(f"SELECT pg_notify('{REALTIME_CHANNEL}', :payload)"), {"payload": json.dumps(body)})


def conv_summary(db: Session, conv: Conversation, membership: ConversationMembership, include_members: bool = False) -> dict:
    last = latest_message(db, conv.id, after_seq=membership.joined_seq)
    out = {
        "id": conv.id,
        "kind": conv.kind,
        "title": conv.title,
        "owner_principal_id": conv.owner_principal_id,
        "last_read_seq": membership.last_read_seq,
        "unread_count": unread_count(db, membership),
        "muted": membership.muted,
        "archived": membership.archived,
        "last_activity_at": conv.last_activity_at.isoformat(),
        "last_message": serialize_message(db, last, visible_after=membership.joined_seq, viewer_principal_id=membership.principal_id) if last else None,
        "high_water_seq": str(conv.next_seq - 1),
        "joined_seq": membership.joined_seq,
    }
    if include_members:
        out["members"] = members_public(db, conv.id)
    return out


def _principal_in_tenant(db: Session, tenant_id: str, principal_id: str) -> Principal:
    p = db.get(Principal, principal_id)
    if not p or p.tenant_id != tenant_id or p.status != "active":
        raise not_found()
    return p


def _agent_for_principal(db: Session, principal: Principal) -> Agent | None:
    if principal.kind != "agent" or not principal.agent_id:
        return None
    return db.get(Agent, principal.agent_id)


# ---- contacts / agents -----------------------------------------------------------------------


@router.get("/contacts")
def list_contacts(
    tenant_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    grants = db.scalars(
        select(ContactGrant).where(
            ContactGrant.tenant_id == tenant_id,
            ContactGrant.status == "active",
            (ContactGrant.principal_a == me.id) | (ContactGrant.principal_b == me.id),
        )
    )
    peer_ids = set()
    for g in grants:
        peer_ids.add(g.principal_b if g.principal_a == me.id else g.principal_a)
    out = []
    if peer_ids:
        for p in db.scalars(select(Principal).where(Principal.id.in_(peer_ids), Principal.status == "active")):
            out.append({"principal_id": p.id, "kind": p.kind, "display_name": p.display_name, "description": None})
    return {"items": out}


@router.get("/agents")
def list_agents(
    tenant_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    authz.require_member(db, tenant_id, user)
    rows = db.execute(
        select(Agent, Principal)
        .join(Principal, (Principal.agent_id == Agent.id) & (Principal.tenant_id == Agent.tenant_id))
        .where(Agent.tenant_id == tenant_id, Agent.status == "active", Principal.status == "active")
    ).all()
    return {
        "items": [
            {
                "principal_id": p.id,
                "agent_id": a.id,
                "kind": "agent",
                "display_name": a.display_name,
                "description": a.description,
                "allowed_conversation_types": a.allowed_conversation_types,
            }
            for a, p in rows
        ]
    }


# ---- conversations ---------------------------------------------------------------------------


@router.get("/conversations")
def list_conversations(
    tenant_id: str,
    include_archived: bool = False,
    cursor: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    q = (
        select(Conversation, ConversationMembership)
        .join(ConversationMembership, ConversationMembership.conversation_id == Conversation.id)
        .where(
            ConversationMembership.principal_id == me.id,
            ConversationMembership.status == "active",
            Conversation.tenant_id == tenant_id,
            Conversation.status == "active",
        )
    )
    if not include_archived:
        q = q.where(ConversationMembership.archived.is_(False))
    if cursor:
        c = decode_cursor(cursor)
        q = q.where(
            (Conversation.last_activity_at < datetime.fromisoformat(c["ts"]))
            | (
                (Conversation.last_activity_at == datetime.fromisoformat(c["ts"]))
                & (Conversation.id < c["id"])
            )
        )
    q = q.order_by(Conversation.last_activity_at.desc(), Conversation.id.desc()).limit(limit + 1)
    rows = db.execute(q).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [conv_summary(db, conv, m, include_members=True) for conv, m in rows]
    next_cursor = None
    if has_more and rows:
        last = rows[-1][0]
        next_cursor = encode_cursor({"ts": last.last_activity_at.isoformat(), "id": last.id})
    return {"items": items, "next_cursor": next_cursor}


@router.post("/conversations", status_code=201)
def create_conversation(
    tenant_id: str,
    payload: ConversationCreateIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)

    if payload.kind == "direct":
        if not payload.peer_id:
            raise ApiError(422, "invalid_request", "peer_id is required for a direct conversation")
        peer = _principal_in_tenant(db, tenant_id, payload.peer_id)
        if peer.id == me.id:
            raise ApiError(422, "invalid_request", "Cannot create a direct conversation with yourself")
        agent = _agent_for_principal(db, peer)
        if agent is None and not authz.contact_allowed(db, tenant_id, me.id, peer.id):
            raise forbidden()
        if agent is not None and "dm" not in agent.allowed_conversation_types.split(","):
            raise forbidden()
        dm_key = authz.canonical_dm_key(me.id, peer.id)
        existing = db.scalar(
            select(Conversation).where(Conversation.tenant_id == tenant_id, Conversation.dm_key == dm_key)
        )
        if existing:
            membership = db.scalar(
                select(ConversationMembership).where(
                    ConversationMembership.conversation_id == existing.id,
                    ConversationMembership.principal_id == me.id,
                    ConversationMembership.status == "active",
                )
            )
            if not membership:
                max_epoch = db.scalar(
                    select(func.coalesce(func.max(ConversationMembership.epoch_id), 0)).where(
                        ConversationMembership.conversation_id == existing.id,
                        ConversationMembership.principal_id == me.id,
                    )
                )
                membership = ConversationMembership(
                    tenant_id=tenant_id,
                    conversation_id=existing.id,
                    principal_id=me.id,
                    epoch_id=int(max_epoch or 0) + 1,
                    role="member",
                    joined_seq=existing.next_seq - 1,
                    status="active",
                )
                db.add(membership)
                db.commit()
            notify(db, "conversation.updated", tenant_id=tenant_id, conversation_id=None, principal_id=me.id, new_conversation_id=existing.id)
            db.commit()
            return JSONResponse(
                status_code=200,
                content={"conversation": conv_summary(db, existing, membership, include_members=True), "created": False},
            )

        conv = Conversation(
            tenant_id=tenant_id,
            kind="direct",
            title=None,
            owner_principal_id=me.id,
            next_seq=1,
            dm_key=dm_key,
        )
        db.add(conv)
        db.flush()
        db.add(
            ConversationMembership(
                tenant_id=tenant_id, conversation_id=conv.id, principal_id=me.id, role="owner", joined_seq=0
            )
        )
        db.add(
            ConversationMembership(
                tenant_id=tenant_id, conversation_id=conv.id, principal_id=peer.id, role="member", joined_seq=0
            )
        )
        audit(db, tenant_id=tenant_id, actor_id=user.id, action="conversation.create", target_type="conversation", target_id=conv.id, request=request)
        notify(db, "conversation.updated", tenant_id=tenant_id, conversation_id=None, principal_id=me.id, new_conversation_id=conv.id)
        notify(db, "conversation.updated", tenant_id=tenant_id, conversation_id=None, principal_id=peer.id, new_conversation_id=conv.id)
        db.commit()
        membership = db.scalar(
            select(ConversationMembership).where(
                ConversationMembership.conversation_id == conv.id, ConversationMembership.principal_id == me.id
            )
        )
        return {"conversation": conv_summary(db, conv, membership, include_members=True), "created": True}

    # group
    if not payload.title or not payload.title.strip():
        raise ApiError(422, "invalid_request", "Group title is required")
    member_ids = [pid for pid in dict.fromkeys(payload.member_ids) if pid != me.id]
    if not member_ids:
        raise ApiError(422, "invalid_request", "A group needs at least one other member")
    if len(member_ids) + 1 > settings.max_group_members:
        raise ApiError(422, "too_many_members", f"Groups are limited to {settings.max_group_members} members")
    principals = [_principal_in_tenant(db, tenant_id, pid) for pid in member_ids]
    for p in principals:
        if p.kind == "human" and not authz.contact_allowed(db, tenant_id, me.id, p.id):
            raise forbidden()
        if p.kind == "agent":
            agent = _agent_for_principal(db, p)
            if not agent or "group" not in agent.allowed_conversation_types.split(","):
                raise forbidden()

    conv = Conversation(
        tenant_id=tenant_id,
        kind="group",
        title=payload.title.strip(),
        owner_principal_id=me.id,
        next_seq=1,
    )
    db.add(conv)
    db.flush()
    db.add(
        ConversationMembership(
            tenant_id=tenant_id, conversation_id=conv.id, principal_id=me.id, role="owner", joined_seq=0
        )
    )
    for p in principals:
        db.add(
            ConversationMembership(
                tenant_id=tenant_id, conversation_id=conv.id, principal_id=p.id, role="member", joined_seq=0
            )
        )
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="conversation.create", target_type="conversation", target_id=conv.id, request=request)
    for p in [me, *principals]:
        notify(db, "conversation.updated", tenant_id=tenant_id, conversation_id=None, principal_id=p.id, new_conversation_id=conv.id)
    db.commit()
    membership = db.scalar(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conv.id, ConversationMembership.principal_id == me.id
        )
    )
    return {"conversation": conv_summary(db, conv, membership, include_members=True), "created": True}


@router.get("/conversations/{conversation_id}")
def get_conversation(
    tenant_id: str,
    conversation_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    conv, membership = authz.conversation_for_member(db, tenant_id, conversation_id, me)
    return {"conversation": conv_summary(db, conv, membership, include_members=True)}


@router.patch("/conversations/{conversation_id}")
def patch_conversation(
    tenant_id: str,
    conversation_id: str,
    payload: ConversationPatchIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    tm, me = authz.require_member(db, tenant_id, user)
    conv, membership = authz.conversation_for_member(db, tenant_id, conversation_id, me)
    authz.require_can_manage(conv, membership, tm)

    if payload.title is not None:
        if conv.kind != "group":
            raise ApiError(422, "invalid_request", "Direct conversations have no title")
        conv.title = payload.title.strip()

    if payload.owner_principal_id is not None:
        if conv.kind != "group":
            raise ApiError(422, "invalid_request", "Direct conversations have no owner transfer")
        if membership.role != "owner" and tm.role != "admin":
            raise forbidden()
        target = db.scalar(
            select(ConversationMembership).where(
                ConversationMembership.conversation_id == conv.id,
                ConversationMembership.principal_id == payload.owner_principal_id,
                ConversationMembership.status == "active",
            )
        )
        if not target:
            raise ApiError(422, "invalid_owner", "New owner must be an active member")
        for m in authz.active_memberships(db, conv.id):
            if m.principal_id == conv.owner_principal_id and m.role == "owner":
                m.role = "admin"
        target.role = "owner"
        conv.owner_principal_id = target.principal_id

    audit(db, tenant_id=tenant_id, actor_id=user.id, action="conversation.update", target_type="conversation", target_id=conv.id, request=request)
    notify(db, "conversation.updated", tenant_id=tenant_id, conversation_id=conv.id)
    db.commit()
    return {"conversation": conv_summary(db, conv, membership, include_members=True)}


@router.get("/conversations/{conversation_id}/members")
def get_members(
    tenant_id: str,
    conversation_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    conv, _ = authz.conversation_for_member(db, tenant_id, conversation_id, me)
    return {"items": members_public(db, conv.id)}


@router.post("/conversations/{conversation_id}/members", status_code=201)
def add_members(
    tenant_id: str,
    conversation_id: str,
    payload: MembersAddIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    tm, me = authz.require_member(db, tenant_id, user)
    conv = db.execute(select(Conversation).where(Conversation.id == conversation_id).with_for_update()).scalar_one_or_none()
    if not conv or conv.tenant_id != tenant_id or conv.status != "active":
        raise not_found()
    membership = db.scalar(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.principal_id == me.id,
            ConversationMembership.status == "active",
        ).with_for_update()
    )
    if not membership:
        raise not_found()
    authz.require_can_manage(conv, membership, tm)
    if conv.kind != "group":
        raise ApiError(422, "invalid_request", "Cannot add members to a direct conversation")

    existing = {m.principal_id for m in authz.active_memberships(db, conv.id)}
    new_ids = [pid for pid in dict.fromkeys(payload.principal_ids) if pid not in existing]
    if len(existing) + len(new_ids) > settings.max_group_members:
        raise ApiError(422, "too_many_members", f"Groups are limited to {settings.max_group_members} members")

    added = 0
    for pid in new_ids:
        p = _principal_in_tenant(db, tenant_id, pid)
        if p.kind == "human" and not authz.contact_allowed(db, tenant_id, me.id, p.id):
            raise forbidden()
        if p.kind == "agent":
            agent = _agent_for_principal(db, p)
            if not agent or "group" not in agent.allowed_conversation_types.split(","):
                raise forbidden()
        max_epoch = db.scalar(
            select(func.coalesce(func.max(ConversationMembership.epoch_id), 0)).where(
                ConversationMembership.conversation_id == conv.id,
                ConversationMembership.principal_id == pid,
            )
        )
        db.add(
            ConversationMembership(
                tenant_id=tenant_id,
                conversation_id=conv.id,
                principal_id=pid,
                epoch_id=int(max_epoch or 0) + 1,
                role="member",
                joined_seq=conv.next_seq - 1,
                status="active",
            )
        )
        added += 1

    audit(db, tenant_id=tenant_id, actor_id=user.id, action="conversation.members.add", target_type="conversation", target_id=conv.id, request=request, meta={"count": added})
    notify(db, "member.changed", tenant_id=tenant_id, conversation_id=conv.id)
    db.commit()
    return {"items": members_public(db, conv.id), "added": added}


@router.delete("/conversations/{conversation_id}/members/{principal_id}")
def remove_member(
    tenant_id: str,
    conversation_id: str,
    principal_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    tm, me = authz.require_member(db, tenant_id, user)
    conv = db.execute(select(Conversation).where(Conversation.id == conversation_id).with_for_update()).scalar_one_or_none()
    if not conv or conv.tenant_id != tenant_id or conv.status != "active":
        raise not_found()
    my_membership = db.scalar(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.principal_id == me.id,
            ConversationMembership.status == "active",
        ).with_for_update()
    )
    if not my_membership:
        raise not_found()
    leaving_self = principal_id == me.id
    if not leaving_self:
        authz.require_can_manage(conv, my_membership, tm)

    target = db.scalar(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.principal_id == principal_id,
            ConversationMembership.status == "active",
        )
    )
    if not target:
        raise not_found()

    if conv.kind == "group" and conv.owner_principal_id == principal_id:
        raise ApiError(409, "owner_must_transfer", "Transfer ownership before leaving or removing the owner")

    target.status = "left" if leaving_self else "removed"
    target.left_seq = conv.next_seq - 1

    audit(db, tenant_id=tenant_id, actor_id=user.id, action="conversation.members.remove", target_type="conversation", target_id=conv.id, request=request, meta={"principal_id": principal_id})
    notify(db, "access.revoked", tenant_id=tenant_id, conversation_id=conv.id, principal_id=principal_id)
    notify(db, "member.changed", tenant_id=tenant_id, conversation_id=conv.id)
    db.commit()
    return {"ok": True}


@router.patch("/conversations/{conversation_id}/preferences")
def patch_preferences(
    tenant_id: str,
    conversation_id: str,
    payload: PreferencesIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    conv, membership = authz.conversation_for_member(db, tenant_id, conversation_id, me)
    if payload.muted is not None:
        membership.muted = payload.muted
    if payload.archived is not None:
        membership.archived = payload.archived
    db.commit()
    return {"muted": membership.muted, "archived": membership.archived}


# ---- messages --------------------------------------------------------------------------------


@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    tenant_id: str,
    conversation_id: str,
    before_seq: int | None = None,
    after_seq: int | None = None,
    limit: int = Query(default=settings.history_page_default, ge=1, le=settings.history_page_max),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    conv, membership = authz.conversation_for_member(db, tenant_id, conversation_id, me)
    if before_seq is not None and after_seq is not None:
        raise ApiError(422, "invalid_request", "before_seq and after_seq are mutually exclusive")

    base = select(Message).where(
        Message.conversation_id == conv.id,
        Message.seq > membership.joined_seq,
    )
    if before_seq is not None:
        q = base.where(Message.seq < before_seq).order_by(Message.seq.desc()).limit(limit + 1)
        rows = list(db.scalars(q))
        has_more = len(rows) > limit
        rows = rows[:limit]
        rows.reverse()
        items = [serialize_message(db, m, visible_after=membership.joined_seq, viewer_principal_id=me.id) for m in rows]
        next_cursor = str(rows[0].seq) if has_more and rows else None
    elif after_seq is not None:
        q = base.where(Message.seq > after_seq).order_by(Message.seq.asc()).limit(limit + 1)
        rows = list(db.scalars(q))
        has_more = len(rows) > limit
        rows = rows[:limit]
        items = [serialize_message(db, m, visible_after=membership.joined_seq, viewer_principal_id=me.id) for m in rows]
        next_cursor = str(rows[-1].seq) if has_more and rows else None
    else:
        q = base.order_by(Message.seq.desc()).limit(limit + 1)
        rows = list(db.scalars(q))
        has_more = len(rows) > limit
        rows = rows[:limit]
        rows.reverse()
        items = [serialize_message(db, m, visible_after=membership.joined_seq, viewer_principal_id=me.id) for m in rows]
        next_cursor = str(rows[0].seq) if has_more and rows else None

    return {
        "items": items,
        "has_more": has_more,
        "next_cursor": next_cursor,
        "high_water_seq": str(conv.next_seq - 1),
    }


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def post_message(
    tenant_id: str,
    conversation_id: str,
    payload: MessageIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    conv, membership = authz.conversation_for_member(db, tenant_id, conversation_id, me)
    message, created = create_message(
        db,
        conversation=conv,
        sender=me,
        client_message_id=payload.client_message_id,
        content=payload.content.model_dump(mode="json"),
        mentions=[m.model_dump() for m in payload.mentions],
        reply_to_id=payload.reply_to_message_id,
        membership=membership,
    )
    return JSONResponse(
        status_code=201 if created else 200,
        content={"message": serialize_message(db, message, visible_after=membership.joined_seq, viewer_principal_id=me.id), "created": created},
    )


@router.put("/conversations/{conversation_id}/read-state")
def update_read_state(
    tenant_id: str,
    conversation_id: str,
    payload: ReadStateIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    conv, membership = authz.conversation_for_member(db, tenant_id, conversation_id, me)
    high_water = conv.next_seq - 1
    target = min(max(payload.last_read_seq, membership.last_read_seq), high_water)
    if target != membership.last_read_seq:
        membership.last_read_seq = target
        notify(db, "read.updated", tenant_id=tenant_id, conversation_id=conv.id, principal_id=me.id, last_read_seq=target)
        db.commit()
    return {"last_read_seq": membership.last_read_seq, "high_water_seq": str(high_water)}
