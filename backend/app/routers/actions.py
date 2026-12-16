from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import MessageActionInvocation, User
from ..schemas import ActionInvokeIn
from ..services import authz
from ..services.actions import action_public, invoke_action
from ..services.audit import audit

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["actions"])


@router.post("/conversations/{conversation_id}/messages/{message_id}/actions/{action_id}")
def invoke_message_action(
    tenant_id: str,
    conversation_id: str,
    message_id: str,
    action_id: str,
    request: Request,
    payload: ActionInvokeIn | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    authz.conversation_for_member(db, tenant_id, conversation_id, me)
    inv, created = invoke_action(
        db,
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        action_id=action_id,
        actor=me,
        client_action_id=payload.client_action_id if payload else None,
    )
    if created:
        audit(
            db,
            tenant_id=tenant_id,
            actor_id=user.id,
            action="message.action_invoked",
            target_type="message",
            target_id=message_id,
            request=request,
            meta={"action_id": action_id, "invocation_id": inv.id},
        )
        db.commit()
    return {"action": action_public(inv), "created": created}


@router.get("/conversations/{conversation_id}/messages/{message_id}/actions")
def list_message_actions(
    tenant_id: str,
    conversation_id: str,
    message_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    authz.conversation_for_member(db, tenant_id, conversation_id, me)
    rows = db.scalars(
        select(MessageActionInvocation).where(
            MessageActionInvocation.message_id == message_id,
            MessageActionInvocation.conversation_id == conversation_id,
            MessageActionInvocation.actor_principal_id == me.id,
        )
    )
    return {"items": [action_public(r) for r in rows]}
