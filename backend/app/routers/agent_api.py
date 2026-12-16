from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..errors import ApiError, forbidden, not_found
from ..models import (
    Agent,
    AgentConversationGrant,
    AgentCredential,
    Conversation,
    ConversationMembership,
    IdentityLink,
    Message,
    Principal,
)
from ..schemas import ActionStatusIn, AgentSendIn
from ..security import constant_time_eq, hash_token
from ..services import authz
from ..services.messaging import create_message, members_public, serialize_message

router = APIRouter(prefix="/agent", tags=["agent"])


def agent_auth(
    authorization: str | None = Header(default=None), db: Session = Depends(get_db)
) -> tuple[Agent, Principal, AgentCredential]:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, "unauthenticated", "Agent bearer credential required")
    token = authorization.removeprefix("Bearer ").strip()
    if "." not in token:
        raise ApiError(401, "unauthenticated", "Malformed agent credential")
    key_id, secret = token.split(".", 1)
    cred = db.scalar(select(AgentCredential).where(AgentCredential.key_id == key_id))
    now = datetime.now(timezone.utc)
    if (
        not cred
        or cred.revoked_at is not None
        or (cred.expires_at is not None and cred.expires_at < now)
        or not constant_time_eq(cred.secret_hash, hash_token(secret))
    ):
        raise ApiError(401, "unauthenticated", "Invalid agent credential")
    agent = db.get(Agent, cred.agent_id)
    if not agent or agent.status != "active":
        raise ApiError(401, "unauthenticated", "Agent is disabled")
    principal = db.scalar(
        select(Principal).where(Principal.agent_id == agent.id, Principal.status == "active")
    )
    if not principal:
        raise ApiError(401, "unauthenticated", "Agent principal is disabled")
    return agent, principal, cred


def _require_scope(cred: AgentCredential, scope: str) -> None:
    if scope not in (cred.scopes or []):
        raise ApiError(403, "insufficient_scope", f"Credential lacks scope {scope}")


def _granted(db: Session, agent: Agent, conversation_id: str) -> tuple[Conversation, ConversationMembership, AgentConversationGrant]:
    grant = db.scalar(
        select(AgentConversationGrant).where(
            AgentConversationGrant.agent_id == agent.id,
            AgentConversationGrant.conversation_id == conversation_id,
            AgentConversationGrant.active.is_(True),
        )
    )
    if not grant:
        raise not_found()
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.tenant_id != agent.tenant_id or conv.status != "active":
        raise not_found()
    membership = db.scalar(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.principal_id
            == db.scalar(select(Principal.id).where(Principal.agent_id == agent.id)),
            ConversationMembership.status == "active",
        )
    )
    if not membership:
        raise not_found()
    return conv, membership, grant


@router.get("/me")
def agent_me(ctx: tuple[Agent, Principal, AgentCredential] = Depends(agent_auth)) -> dict:
    agent, principal, cred = ctx
    return {
        "agent_id": agent.id,
        "tenant_id": agent.tenant_id,
        "principal_id": principal.id,
        "display_name": agent.display_name,
        "scopes": cred.scopes,
        "key_id": cred.key_id,
    }


@router.get("/conversations")
def agent_conversations(
    context_ref: str | None = None,
    ctx: tuple[Agent, Principal, AgentCredential] = Depends(agent_auth),
    db: Session = Depends(get_db),
) -> dict:
    agent, principal, cred = ctx
    _require_scope(cred, "messages:read")
    rows = db.execute(
        select(Conversation, AgentConversationGrant)
        .join(AgentConversationGrant, AgentConversationGrant.conversation_id == Conversation.id)
        .where(
            AgentConversationGrant.agent_id == agent.id,
            AgentConversationGrant.active.is_(True),
            Conversation.tenant_id == agent.tenant_id,
        )
    ).all()
    items = []
    for conv, grant in rows:
        from ..models import ConversationContextLink

        context = db.scalar(
            select(ConversationContextLink).where(
                ConversationContextLink.agent_id == agent.id,
                ConversationContextLink.conversation_id == conv.id,
                ConversationContextLink.status == "active",
            )
        )
        if context_ref and (not context or context.context_ref != context_ref):
            continue
        items.append(
            {
                "id": conv.id,
                "type": conv.kind,
                "title": conv.title,
                "delivery_mode": grant.delivery_mode,
                "context_ref": context.context_ref if context else None,
            }
        )
    return {"items": items}


@router.get("/conversations/{conversation_id}/members")
def agent_members(
    conversation_id: str,
    ctx: tuple[Agent, Principal, AgentCredential] = Depends(agent_auth),
    db: Session = Depends(get_db),
) -> dict:
    agent, principal, cred = ctx
    _require_scope(cred, "messages:read")
    _granted(db, agent, conversation_id)
    return {"items": members_public(db, conversation_id)}


@router.get("/conversations/{conversation_id}/messages")
def agent_messages(
    conversation_id: str,
    after_seq: int | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    ctx: tuple[Agent, Principal, AgentCredential] = Depends(agent_auth),
    db: Session = Depends(get_db),
) -> dict:
    agent, principal, cred = ctx
    _require_scope(cred, "messages:read")
    conv, membership, _ = _granted(db, agent, conversation_id)
    q = select(Message).where(Message.conversation_id == conv.id, Message.seq > membership.joined_seq)
    if after_seq is not None:
        q = q.where(Message.seq > after_seq)
    rows = list(db.scalars(q.order_by(Message.seq.asc()).limit(limit + 1)))
    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [serialize_message(db, m, visible_after=membership.joined_seq, viewer_principal_id=principal.id) for m in rows],
        "has_more": has_more,
        "high_water_seq": str(conv.next_seq - 1),
    }


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def agent_send(
    conversation_id: str,
    payload: AgentSendIn,
    ctx: tuple[Agent, Principal, AgentCredential] = Depends(agent_auth),
    db: Session = Depends(get_db),
) -> dict:
    agent, principal, cred = ctx
    _require_scope(cred, "messages:send")
    conv, membership, grant = _granted(db, agent, conversation_id)
    if conv.kind == "group" and "group" not in agent.allowed_conversation_types.split(","):
        raise forbidden()
    if conv.kind == "direct" and "dm" not in agent.allowed_conversation_types.split(","):
        raise forbidden()

    client_message_id = hashlib.sha256(
        f"{agent.id}:{payload.idempotency_key}".encode("utf-8")
    ).hexdigest()
    message, created = create_message(
        db,
        conversation=conv,
        sender=principal,
        client_message_id=client_message_id,
        content=payload.content.model_dump(mode="json"),
        mentions=[],
        reply_to_id=payload.reply_to_message_id,
        membership=membership,
    )
    return JSONResponse(
        status_code=201 if created else 200,
        content={"message": serialize_message(db, message, visible_after=membership.joined_seq, viewer_principal_id=principal.id), "created": created},
    )


@router.post("/conversations/{conversation_id}/messages/{message_id}/actions/{action_id}/status")
def agent_update_action_status(
    conversation_id: str,
    message_id: str,
    action_id: str,
    payload: ActionStatusIn,
    ctx: tuple[Agent, Principal, AgentCredential] = Depends(agent_auth),
    db: Session = Depends(get_db),
) -> dict:
    from ..services.actions import action_public, update_action_status

    agent, principal, cred = ctx
    _require_scope(cred, "messages:send")
    _granted(db, agent, conversation_id)
    inv = update_action_status(
        db,
        agent=agent,
        sender=principal,
        conversation_id=conversation_id,
        message_id=message_id,
        action_id=action_id,
        actor_principal_id=payload.actor_principal_id,
        status=payload.status,
        result=payload.result,
    )
    return {"action": action_public(inv)}


@router.get("/identity-links/{human_principal_id}")
def agent_identity_link(
    human_principal_id: str,
    ctx: tuple[Agent, Principal, AgentCredential] = Depends(agent_auth),
    db: Session = Depends(get_db),
) -> dict:
    agent, principal, cred = ctx
    _require_scope(cred, "identity:read")
    link = db.scalar(
        select(IdentityLink).where(
            IdentityLink.agent_id == agent.id,
            IdentityLink.human_principal_id == human_principal_id,
            IdentityLink.status == "verified",
        )
    )
    if not link:
        return {"status": "unlinked", "principal_id": human_principal_id}
    # Only expose an external subject when the agent shares an authorised conversation.
    agent_principal_id = db.scalar(select(Principal.id).where(Principal.agent_id == agent.id))
    shared = db.scalar(
        select(ConversationMembership.id)
        .where(
            ConversationMembership.principal_id == human_principal_id,
            ConversationMembership.status == "active",
            ConversationMembership.conversation_id.in_(
                select(ConversationMembership.conversation_id).where(
                    ConversationMembership.principal_id == agent_principal_id,
                    ConversationMembership.status == "active",
                )
            ),
        )
        .limit(1)
    )
    if not shared:
        raise not_found()
    return {
        "status": "verified",
        "principal_id": human_principal_id,
        "external_subject_id": link.external_subject_id,
        "version": link.version,
    }
