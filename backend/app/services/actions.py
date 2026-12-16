from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..errors import ApiError, forbidden, not_found
from ..models import (
    Agent,
    AgentConversationGrant,
    Conversation,
    ConversationMembership,
    Message,
    MessageActionInvocation,
    OutboxEvent,
    Principal,
)
from .messaging import find_card_action


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_expiry(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def action_public(inv: MessageActionInvocation) -> dict[str, Any]:
    return {
        "invocation_id": inv.id,
        "message_id": inv.message_id,
        "action_id": inv.action_id,
        "actor_principal_id": inv.actor_principal_id,
        "status": inv.status,
        "result": inv.result_json or {},
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "updated_at": inv.updated_at.isoformat() if inv.updated_at else None,
    }


def _agent_for_message(db: Session, message: Message) -> tuple[Agent, Principal, AgentConversationGrant]:
    sender = db.get(Principal, message.sender_principal_id)
    if not sender or sender.kind != "agent" or not sender.agent_id:
        raise ApiError(422, "action_not_available", "This message does not expose agent actions")
    agent = db.get(Agent, sender.agent_id)
    grant = db.scalar(
        select(AgentConversationGrant).where(
            AgentConversationGrant.agent_id == sender.agent_id,
            AgentConversationGrant.conversation_id == message.conversation_id,
            AgentConversationGrant.active.is_(True),
        )
    )
    if not agent or agent.status != "active" or not grant:
        raise forbidden()
    return agent, sender, grant


def invoke_action(
    db: Session,
    *,
    tenant_id: str,
    conversation_id: str,
    message_id: str,
    action_id: str,
    actor: Principal,
    client_action_id: str | None = None,
) -> tuple[MessageActionInvocation, bool]:
    message = db.get(Message, message_id)
    if not message or message.tenant_id != tenant_id or message.conversation_id != conversation_id:
        raise not_found()
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.status != "active":
        raise not_found()
    membership = db.scalar(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conversation_id,
            ConversationMembership.principal_id == actor.id,
            ConversationMembership.status == "active",
        )
    )
    if not membership:
        raise not_found()
    action = find_card_action(message.content_json or {}, action_id)
    if not action:
        raise ApiError(404, "action_not_found", "Action not found on this message")
    agent, sender, grant = _agent_for_message(db, message)

    # Serialize per actor/action through the unique constraint.
    existing = db.scalar(
        select(MessageActionInvocation).where(
            MessageActionInvocation.message_id == message.id,
            MessageActionInvocation.action_id == action_id,
            MessageActionInvocation.actor_principal_id == actor.id,
        )
    )
    if existing:
        if existing.status == "expired":
            raise ApiError(409, "action_expired", "This action has expired")
        return existing, False
    prior = db.scalar(
        select(MessageActionInvocation)
        .where(
            MessageActionInvocation.message_id == message.id,
            MessageActionInvocation.actor_principal_id == actor.id,
            MessageActionInvocation.action_id != action_id,
            MessageActionInvocation.status.in_(("submitted", "completed", "failed", "expired")),
        )
        .limit(1)
    )
    if prior:
        raise ApiError(409, "action_already_used", "Another action on this card was already used")

    expires_at = _parse_expiry(action.get("expires_at"))
    if expires_at is not None and expires_at <= _utcnow():
        inv = MessageActionInvocation(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            message_id=message.id,
            action_id=action_id,
            actor_principal_id=actor.id,
            client_action_id=client_action_id,
            status="expired",
            result_json={"error": "action_expired"},
        )
        db.add(inv)
        db.commit()
        raise ApiError(409, "action_expired", "This action has expired")

    inv = MessageActionInvocation(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        message_id=message.id,
        action_id=action_id,
        actor_principal_id=actor.id,
        client_action_id=client_action_id,
        status="submitted",
        result_json={},
    )
    db.add(inv)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(MessageActionInvocation).where(
                MessageActionInvocation.message_id == message_id,
                MessageActionInvocation.action_id == action_id,
                MessageActionInvocation.actor_principal_id == actor.id,
            )
        )
        if existing:
            return existing, False
        raise
    payload = {
        "schema_version": 1,
        "event": "message.action_invoked",
        "tenant_id": tenant_id,
        "agent_id": agent.id,
        "conversation": {"id": conv.id, "type": conv.kind, "seq": str(message.seq)},
        "message": {
            "id": message.id,
            "seq": str(message.seq),
            "action_id": action_id,
            "action_label": action.get("label"),
            "value": action.get("value") or {},
        },
        "actor": {"principal_id": actor.id, "type": "human", "display_name": actor.display_name},
        "invocation": {"id": inv.id, "status": inv.status},
        "occurred_at": _utcnow().isoformat(),
        "grant_revision": grant.revision,
    }
    db.add(
        OutboxEvent(
            tenant_id=tenant_id,
            kind="agent.webhook",
            aggregate_id=message.id,
            conversation_id=conversation_id,
            payload=payload,
            target_type="agent",
            target_id=agent.id,
            dedupe_key=f"action:{agent.id}:{inv.id}",
        )
    )
    # Realtime wake-up for other devices of the actor and other members.
    from ..routers.conversations import notify

    notify(
        db,
        "action.updated",
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        message_id=message.id,
        action_id=action_id,
        principal_id=actor.id,
        invocation_id=inv.id,
        status=inv.status,
        result=inv.result_json or {},
    )
    db.commit()
    db.refresh(inv)
    return inv, True


def update_action_status(
    db: Session,
    *,
    agent: Agent,
    sender: Principal,
    conversation_id: str,
    message_id: str,
    action_id: str,
    actor_principal_id: str,
    status: str,
    result: dict[str, Any] | None = None,
) -> MessageActionInvocation:
    if status not in {"pending", "submitted", "completed", "failed", "expired"}:
        raise ApiError(422, "invalid_status", "Unknown action status")
    grant = db.scalar(
        select(AgentConversationGrant).where(
            AgentConversationGrant.agent_id == agent.id,
            AgentConversationGrant.conversation_id == conversation_id,
            AgentConversationGrant.active.is_(True),
        )
    )
    if not grant:
        raise not_found()
    message = db.get(Message, message_id)
    if not message or message.conversation_id != conversation_id:
        raise not_found()
    if message.sender_principal_id != sender.id:
        raise forbidden()
    inv = db.scalar(
        select(MessageActionInvocation).where(
            MessageActionInvocation.message_id == message_id,
            MessageActionInvocation.action_id == action_id,
            MessageActionInvocation.actor_principal_id == actor_principal_id,
        )
    )
    if not inv:
        raise not_found()
    if inv.status == status and (result is None or inv.result_json == result):
        return inv
    inv.status = status
    if result is not None:
        inv.result_json = result
    inv.updated_at = _utcnow()
    from ..routers.conversations import notify

    notify(
        db,
        "action.updated",
        tenant_id=message.tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        action_id=action_id,
        principal_id=actor_principal_id,
        invocation_id=inv.id,
        status=status,
        result=inv.result_json or {},
    )
    db.commit()
    db.refresh(inv)
    return inv
