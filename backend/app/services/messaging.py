from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import ApiError
from ..models import (
    AgentConversationGrant,
    AgentCredential,
    Conversation,
    ConversationContextLink,
    ConversationMembership,
    IdentityLink,
    Message,
    MessageActionInvocation,
    MessageMention,
    OutboxEvent,
    Principal,
    PushSubscription,
)
from .authz import active_memberships, principals_by_id

REALTIME_CHANNEL = "dv_events"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def content_text(content: dict[str, Any]) -> str:
    """Text preview/fallback for both legacy text and interactive card content."""
    if isinstance(content, dict) and content.get("type") == "card":
        return str(content.get("fallback_text") or "")
    return str(content.get("text", ""))


def card_actions(content: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(content, dict) or content.get("type") != "card":
        return []
    out: list[dict[str, Any]] = []
    for block in content.get("blocks") or []:
        if isinstance(block, dict) and block.get("type") == "actions":
            for action in block.get("actions") or []:
                if isinstance(action, dict) and action.get("id"):
                    out.append(action)
    return out


def find_card_action(content: dict[str, Any], action_id: str) -> dict[str, Any] | None:
    for action in card_actions(content):
        if action.get("id") == action_id:
            return action
    return None


def mention_ids(mentions: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for m in mentions:
        pid = m.get("principal_id")
        if pid and pid not in seen:
            seen.append(pid)
    return seen


def serialize_message(
    db: Session,
    message: Message,
    visible_after: int = 0,
    include_reply_text: bool = True,
    viewer_principal_id: str | None = None,
) -> dict[str, Any]:
    sender = db.get(Principal, message.sender_principal_id)
    reply = db.get(Message, message.reply_to_id) if message.reply_to_id else None
    reply_visible = None
    if reply is not None:
        reply_visible = {
            "id": reply.id,
            "seq": str(reply.seq),
            "sender_principal_id": reply.sender_principal_id,
            "text": content_text(reply.content_json)[:280]
            if include_reply_text and reply.seq > visible_after
            else None,
            "unavailable": not (include_reply_text and reply.seq > visible_after),
        }
    mentions = [
        {"principal_id": m.mentioned_principal_id}
        for m in db.scalars(select(MessageMention).where(MessageMention.message_id == message.id))
    ]
    action_states: dict[str, dict[str, Any]] = {}
    if viewer_principal_id:
        for inv in db.scalars(
            select(MessageActionInvocation).where(
                MessageActionInvocation.message_id == message.id,
                MessageActionInvocation.actor_principal_id == viewer_principal_id,
            )
        ):
            action_states[inv.action_id] = {
                "invocation_id": inv.id,
                "status": inv.status,
                "result": inv.result_json,
                "updated_at": inv.updated_at.isoformat() if inv.updated_at else None,
            }
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "seq": str(message.seq),
        "sender": {
            "principal_id": message.sender_principal_id,
            "kind": sender.kind if sender else "unknown",
            "display_name": sender.display_name if sender else "Unknown",
        },
        "client_message_id": message.client_message_id,
        "content": message.content_json,
        "preview": content_text(message.content_json)[:280],
        "action_states": action_states,
        "mentions": mentions,
        "reply_to_message_id": message.reply_to_id,
        "reply_to": reply_visible,
        "created_at": message.created_at.isoformat(),
    }


def _fingerprint(content: dict[str, Any], mention_pids: list[str], reply_to_id: str | None) -> str:
    return json.dumps(
        {"content": content, "mentions": sorted(mention_pids), "reply_to": reply_to_id},
        sort_keys=True,
        separators=(",", ":"),
    )


def _message_fingerprint(db: Session, message: Message) -> str:
    pids = [
        m.mentioned_principal_id
        for m in db.scalars(select(MessageMention).where(MessageMention.message_id == message.id))
    ]
    return _fingerprint(message.content_json, pids, message.reply_to_id)


def _validate_reply(db: Session, conv: Conversation, reply_to_id: str, visible_after: int) -> Message:
    reply = db.get(Message, reply_to_id)
    if not reply or reply.conversation_id != conv.id:
        raise ApiError(422, "invalid_reply", "reply_to message is not in this conversation")
    if reply.seq <= visible_after:
        raise ApiError(422, "invalid_reply", "reply_to message is not visible to you")
    return reply


def create_message(
    db: Session,
    *,
    conversation: Conversation,
    sender: Principal,
    client_message_id: str,
    content: dict[str, Any],
    mentions: list[dict[str, Any]] | None = None,
    reply_to_id: str | None = None,
    membership: ConversationMembership | None = None,
) -> tuple[Message, bool]:
    """Persist a message atomically: seq allocation, mentions, outbox, NOTIFY.

    Returns (message, created). Idempotent for identical retries.
    """
    if sender.kind not in ("human", "agent"):
        raise ApiError(403, "forbidden", "Invalid sender")

    visible_after = membership.joined_seq if membership else 0
    mentions = mentions or []
    text_value = content_text(content)
    if not text_value.strip():
        raise ApiError(422, "invalid_content", "Message preview/fallback text must not be blank")
    if len(text_value) > settings.max_message_chars:
        raise ApiError(422, "invalid_content", "Message text is too long")

    # Serialise writers per conversation; the lock is the seq allocator.
    conv = db.execute(select(Conversation).where(Conversation.id == conversation.id).with_for_update()).scalar_one()
    # Authoritative membership re-check inside the transaction (lock order: conversation, then membership).
    locked_membership = db.scalar(
        select(ConversationMembership)
        .where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.principal_id == sender.id,
            ConversationMembership.status == "active",
        )
        .with_for_update()
    )
    if not locked_membership:
        raise ApiError(404, "not_found", "Resource not found")
    visible_after = locked_membership.joined_seq

    existing = db.scalar(
        select(Message).where(
            Message.conversation_id == conv.id,
            Message.sender_principal_id == sender.id,
            Message.client_message_id == client_message_id,
        )
    )
    if existing:
        if _message_fingerprint(db, existing) == _fingerprint(content, mention_ids(mentions), reply_to_id):
            return existing, False
        raise ApiError(409, "idempotency_conflict", "client_message_id was already used with different content")

    mention_pids = mention_ids(mentions)
    if len(mention_pids) > 50:
        raise ApiError(422, "invalid_mentions", "Too many mentions")
    if mention_pids:
        member_rows = db.scalars(
            select(ConversationMembership).where(
                ConversationMembership.conversation_id == conv.id,
                ConversationMembership.principal_id.in_(mention_pids),
                ConversationMembership.status == "active",
            )
        )
        member_ids = {m.principal_id for m in member_rows}
        missing = [pid for pid in mention_pids if pid not in member_ids]
        if missing:
            raise ApiError(422, "invalid_mentions", "Mentioned principals are not conversation members")

    if reply_to_id:
        _validate_reply(db, conv, reply_to_id, visible_after)

    seq = conv.next_seq
    conv.next_seq = seq + 1
    conv.last_activity_at = utcnow()

    message = Message(
        tenant_id=conv.tenant_id,
        conversation_id=conv.id,
        seq=seq,
        sender_principal_id=sender.id,
        client_message_id=client_message_id,
        content_type=content.get("type", "text"),
        content_version=int(content.get("version", 1)),
        content_json=content,
        reply_to_id=reply_to_id,
    )
    db.add(message)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(
            select(Message).where(
                Message.conversation_id == conversation.id,
                Message.sender_principal_id == sender.id,
                Message.client_message_id == client_message_id,
            )
        )
        if existing and _message_fingerprint(db, existing) == _fingerprint(content, mention_ids(mentions), reply_to_id):
            return existing, False
        raise ApiError(409, "idempotency_conflict", "Concurrent message with the same client_message_id") from None

    for m in mentions:
        db.add(
            MessageMention(
                tenant_id=conv.tenant_id,
                message_id=message.id,
                mentioned_principal_id=m["principal_id"],
                span_start=m.get("span_start"),
                span_end=m.get("span_end"),
            )
        )

    if sender.kind == "human":
        _enqueue_agent_deliveries(db, conv=conv, message=message, sender=sender, mention_pids=mention_pids)
    _enqueue_push_deliveries(db, conv=conv, message=message, sender=sender)
    # New activity restores an archived chat in every member's list.
    db.execute(
        ConversationMembership.__table__.update()
        .where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.status == "active",
            ConversationMembership.archived.is_(True),
        )
        .values(archived=False)
    )

    # Transactional wake-up; listeners re-read durable state.
    db.execute(
        text(f"SELECT pg_notify('{REALTIME_CHANNEL}', :payload)"),
        {"payload": json.dumps({"tenant_id": conv.tenant_id, "conversation_id": conv.id, "message_id": message.id, "seq": seq})},
    )

    db.commit()
    db.refresh(message)
    return message, True


def _enqueue_agent_deliveries(
    db: Session, *, conv: Conversation, message: Message, sender: Principal, mention_pids: list[str]
) -> None:
    rows = db.execute(
        select(ConversationMembership, AgentConversationGrant)
        .join(Principal, Principal.id == ConversationMembership.principal_id)
        .join(
            AgentConversationGrant,
            (AgentConversationGrant.agent_id == Principal.agent_id)
            & (AgentConversationGrant.conversation_id == ConversationMembership.conversation_id)
            & (AgentConversationGrant.active.is_(True)),
        )
        .where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.status == "active",
            Principal.kind == "agent",
            Principal.status == "active",
        )
    ).all()
    for membership, grant in rows:
        if grant.delivery_mode == "mention_only" and membership.principal_id not in mention_pids:
            continue
        agent_id = db.scalar(select(Principal.agent_id).where(Principal.id == membership.principal_id))
        if not agent_id:
            continue
        context = db.scalar(
            select(ConversationContextLink).where(
                ConversationContextLink.agent_id == agent_id,
                ConversationContextLink.conversation_id == conv.id,
                ConversationContextLink.status == "active",
            )
        )
        link = db.scalar(
            select(IdentityLink).where(
                IdentityLink.agent_id == agent_id,
                IdentityLink.human_principal_id == sender.id,
                IdentityLink.status == "verified",
            )
        )
        payload = {
            "schema_version": 1,
            "event": "message.received",
            "tenant_id": conv.tenant_id,
            "agent_id": agent_id,
            "conversation": {"id": conv.id, "type": conv.kind, "seq": str(message.seq)},
            "message": {
                "id": message.id,
                "content": message.content_json,
                "reply_to_message_id": message.reply_to_id,
            },
            "sender": {"principal_id": sender.id, "type": sender.kind, "display_name": sender.display_name},
            "mentions": mention_pids,
            "identity_link": {"external_subject_id": link.external_subject_id, "status": "verified", "version": link.version}
            if link
            else None,
            "context_ref": {"id": context.context_ref, "version": context.version} if context else None,
            "delivery_mode": grant.delivery_mode,
            "grant_revision": grant.revision,
        }
        db.add(
            OutboxEvent(
                tenant_id=conv.tenant_id,
                kind="agent.webhook",
                aggregate_id=message.id,
                conversation_id=conv.id,
                payload=payload,
                target_type="agent",
                target_id=agent_id,
                dedupe_key=f"agent:{agent_id}:message:{message.id}",
            )
        )


def _enqueue_push_deliveries(db: Session, *, conv: Conversation, message: Message, sender: Principal) -> None:
    recipients = db.scalars(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.status == "active",
            ConversationMembership.muted.is_(False),
            ConversationMembership.principal_id != sender.id,
        )
    )
    for m in recipients:
        principal = db.get(Principal, m.principal_id)
        if not principal or principal.kind != "human" or not principal.user_id:
            continue
        subs = db.scalars(
            select(PushSubscription).where(
                PushSubscription.user_id == principal.user_id,
                PushSubscription.tenant_id == conv.tenant_id,
                PushSubscription.status == "active",
            )
        )
        for sub in subs:
            db.add(
                OutboxEvent(
                    tenant_id=conv.tenant_id,
                    kind="push",
                    aggregate_id=message.id,
                    conversation_id=conv.id,
                    payload={
                        "user_id": principal.user_id,
                        "principal_id": principal.id,
                        "conversation_id": conv.id,
                        "message_id": message.id,
                        "subscription_id": sub.id,
                        "seq": str(message.seq),
                        "tenant_id": conv.tenant_id,
                        "preview": content_text(message.content_json)[:160],
                        "sender_name": sender.display_name,
                    },
                    target_type="push",
                    target_id=sub.id,
                    dedupe_key=f"push:{message.id}:{principal.id}:{sub.id}",
                )
            )


def latest_message(db: Session, conversation_id: str, after_seq: int = 0) -> Message | None:
    return db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.seq > after_seq)
        .order_by(Message.seq.desc())
        .limit(1)
    )


def unread_count(db: Session, membership: ConversationMembership) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.conversation_id == membership.conversation_id,
                Message.seq > membership.last_read_seq,
                Message.seq > membership.joined_seq,
                Message.sender_principal_id != membership.principal_id,
            )
        )
        or 0
    )


def members_public(db: Session, conversation_id: str) -> list[dict[str, Any]]:
    ms = active_memberships(db, conversation_id)
    principals = principals_by_id(db, [m.principal_id for m in ms])
    out = []
    for m in ms:
        p = principals.get(m.principal_id)
        if not p:
            continue
        out.append(
            {
                "principal_id": p.id,
                "kind": p.kind,
                "display_name": p.display_name,
                "role": m.role,
                "joined_seq": m.joined_seq,
                "last_read_seq": m.last_read_seq,
            }
        )
    return out
