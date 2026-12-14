from __future__ import annotations

import ipaddress
import secrets
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user, utcnow
from ..errors import ApiError, not_found
from ..models import (
    Agent,
    PushSubscription,
    AgentConversationGrant,
    AgentCredential,
    ContactGrant,
    Conversation,
    ConversationContextLink,
    ConversationMembership,
    IdentityLink,
    Invitation,
    OutboxEvent,
    Principal,
    Tenant,
    TenantMember,
    User,
)
from ..schemas import (
    AgentCreateIn,
    AgentGrantIn,
    AgentPatchIn,
    ContactGrantIn,
    ContextLinkIn,
    ContactPolicyIn,
    CredentialOut,
    IdentityLinkIn,
    InvitationCreateIn,
    MemberPatchIn,
    PasswordResetCreateIn,
    TenantCreateIn,
)
from ..security import hash_password, hash_token, new_secret, normalize_email
from ..services import authz
from ..services.audit import audit
from ..services.crypto import encrypt_secret
from .conversations import notify

router = APIRouter(prefix="/tenants/{tenant_id}/admin", tags=["admin"])
platform_router = APIRouter(prefix="/platform", tags=["platform"])


def _admin(db: Session, tenant_id: str, user: User) -> tuple[TenantMember, Principal]:
    return authz.require_admin(db, tenant_id, user)


def _create_invitation(
    db: Session, *, tenant_id: str, email: str, role: str, display_name: str | None, actor_id: str, purpose: str, ttl_minutes: int
) -> tuple[Invitation, str]:
    token = new_secret(32)
    inv = Invitation(
        tenant_id=tenant_id,
        intended_email=normalize_email(email),
        token_hash=hash_token(token),
        purpose=purpose,
        role=role,
        display_name=display_name,
        expires_at=utcnow() + timedelta(minutes=ttl_minutes),
        created_by=actor_id,
    )
    db.add(inv)
    db.flush()
    return inv, token


def _invitation_out(inv: Invitation, token: str | None) -> dict:
    return {
        "id": inv.id,
        "email": inv.intended_email,
        "role": inv.role,
        "expires_at": inv.expires_at.isoformat(),
        "token": token,
    }


@router.post("/invitations", status_code=201)
def create_invitation(
    tenant_id: str,
    payload: InvitationCreateIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    target_email = normalize_email(str(payload.email))
    existing = db.scalar(select(User).where(User.normalized_email == target_email))
    if existing:
        member = db.scalar(
            select(TenantMember).where(TenantMember.tenant_id == tenant_id, TenantMember.user_id == existing.id)
        )
        if member and member.status == "active":
            raise ApiError(409, "already_member", "This email is already an active member of the tenant")
    inv, token = _create_invitation(
        db,
        tenant_id=tenant_id,
        email=target_email,
        role=payload.role,
        display_name=payload.display_name,
        actor_id=user.id,
        purpose="invite",
        ttl_minutes=settings.invitation_ttl_hours * 60,
    )
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="invitation.create", target_type="invitation", target_id=inv.id, request=request, meta={"role": payload.role})
    db.commit()
    return _invitation_out(inv, token)


@router.post("/password-resets", status_code=201)
def create_password_reset(
    tenant_id: str,
    payload: PasswordResetCreateIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    target = db.scalar(select(User).where(User.normalized_email == normalize_email(str(payload.email))))
    if not target:
        raise not_found()
    member = db.scalar(
        select(TenantMember).where(TenantMember.tenant_id == tenant_id, TenantMember.user_id == target.id)
    )
    if not member:
        raise not_found()
    active_tenants = db.scalar(
        select(func.count()).select_from(TenantMember).where(
            TenantMember.user_id == target.id, TenantMember.status == "active"
        )
    )
    if (active_tenants or 0) > 1:
        raise ApiError(
            409,
            "shared_account",
            "This account belongs to multiple organisations; a platform operator must handle the reset",
        )
    inv, token = _create_invitation(
        db,
        tenant_id=tenant_id,
        email=target.normalized_email,
        role="member",
        display_name=None,
        actor_id=user.id,
        purpose="reset",
        ttl_minutes=settings.reset_ttl_minutes,
    )
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="password_reset.create", target_type="user", target_id=target.id, request=request)
    db.commit()
    return _invitation_out(inv, token)


@router.patch("/members/{user_id}")
def patch_member(
    tenant_id: str,
    user_id: str,
    payload: MemberPatchIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    tm, me = _admin(db, tenant_id, user)
    target = db.scalar(
        select(TenantMember).where(TenantMember.tenant_id == tenant_id, TenantMember.user_id == user_id)
    )
    if not target:
        raise not_found()
    if target.user_id == user.id:
        raise ApiError(409, "cannot_modify_self", "Admins cannot change their own role or status here")

    if payload.role is not None and payload.role != target.role:
        if target.role == "admin":
            admins = db.scalar(
                select(func.count()).select_from(TenantMember).where(
                    TenantMember.tenant_id == tenant_id,
                    TenantMember.role == "admin",
                    TenantMember.status == "active",
                )
            )
            if admins and admins <= 1:
                raise ApiError(409, "last_admin", "The tenant must keep at least one active admin")
        target.role = payload.role
    if payload.status is not None:
        target.status = payload.status
        principal = authz.human_principal(db, tenant_id, target.user_id)
        if principal:
            principal.status = "active" if payload.status == "active" else "disabled"
        if payload.status == "disabled":
            from ..models import LoginSession

            for s in db.scalars(select(LoginSession).where(LoginSession.user_id == target.user_id, LoginSession.revoked_at.is_(None))):
                s.revoked_at = utcnow()
            for sub in db.scalars(
                select(PushSubscription).where(
                    PushSubscription.user_id == target.user_id,
                    PushSubscription.tenant_id == tenant_id,
                    PushSubscription.status == "active",
                )
            ):
                sub.status = "revoked"
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="member.update", target_type="user", target_id=user_id, request=request, meta={"role": payload.role, "status": payload.status})
    db.commit()
    return {"user_id": user_id, "role": target.role, "status": target.status}


@router.post("/contact-grants", status_code=201)
def create_contact_grant(
    tenant_id: str,
    payload: ContactGrantIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    a = authz.principal_for_tenant(db, tenant_id, payload.principal_a)
    b = authz.principal_for_tenant(db, tenant_id, payload.principal_b)
    if a.id == b.id:
        raise ApiError(422, "invalid_request", "Cannot grant contact between a principal and itself")
    lo, hi = sorted([a.id, b.id])
    existing = db.scalar(
        select(ContactGrant).where(
            ContactGrant.tenant_id == tenant_id, ContactGrant.principal_a == lo, ContactGrant.principal_b == hi
        )
    )
    if existing:
        existing.status = "active"
        grant = existing
    else:
        grant = ContactGrant(tenant_id=tenant_id, principal_a=lo, principal_b=hi, granted_by=user.id)
        db.add(grant)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="contact_grant.create", target_type="contact_grant", target_id=grant.id, request=request)
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=a.id)
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=b.id)
    db.commit()
    return {"id": grant.id, "status": grant.status}


@router.get("/members")
def admin_members(
    tenant_id: str,
    query: str | None = None,
    limit: int = 100,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    q = (
        select(TenantMember, User, Principal)
        .join(User, User.id == TenantMember.user_id)
        .join(Principal, (Principal.tenant_id == TenantMember.tenant_id) & (Principal.user_id == User.id))
        .where(TenantMember.tenant_id == tenant_id)
    )
    if query:
        like = f"%{query.strip().lower()}%"
        q = q.where((func.lower(User.normalized_email).like(like)) | (func.lower(User.display_name).like(like)))
    rows = db.execute(q.order_by(User.display_name).limit(min(limit, 200))).all()
    return {
        "items": [
            {
                "user_id": u.id,
                "principal_id": p.id,
                "email": u.normalized_email,
                "display_name": u.display_name,
                "role": m.role,
                "status": m.status,
            }
            for m, u, p in rows
        ]
    }


@router.get("/invitations")
def admin_invitations(
    tenant_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    _admin(db, tenant_id, user)
    now = utcnow()
    rows = db.scalars(
        select(Invitation)
        .where(Invitation.tenant_id == tenant_id, Invitation.purpose == "invite")
        .order_by(Invitation.created_at.desc())
        .limit(200)
    )
    items = []
    for inv in rows:
        status = "used" if inv.used_at else "revoked" if inv.revoked_at else "expired" if inv.expires_at < now else "active"
        items.append(
            {
                "id": inv.id,
                "email": inv.intended_email,
                "role": inv.role,
                "status": status,
                "expires_at": inv.expires_at.isoformat(),
                "created_at": inv.created_at.isoformat(),
            }
        )
    return {"items": items}


@router.delete("/invitations/{invitation_id}")
def revoke_invitation(
    tenant_id: str,
    invitation_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    inv = db.get(Invitation, invitation_id)
    if not inv or inv.tenant_id != tenant_id or inv.purpose != "invite":
        raise not_found()
    if inv.used_at:
        raise ApiError(409, "already_used", "This invitation has already been used")
    inv.revoked_at = utcnow()
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="invitation.revoke", target_type="invitation", target_id=inv.id, request=request)
    db.commit()
    return {"ok": True}


@router.get("/contact-grants")
def admin_contact_grants(
    tenant_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    _admin(db, tenant_id, user)
    from sqlalchemy.orm import aliased

    pa = aliased(Principal)
    pb = aliased(Principal)
    rows = db.execute(
        select(ContactGrant, pa, pb)
        .join(pa, pa.id == ContactGrant.principal_a)
        .join(pb, pb.id == ContactGrant.principal_b)
        .where(ContactGrant.tenant_id == tenant_id)
    ).all()
    items = []
    for grant, a, b in rows:
        items.append(
            {
                "id": grant.id,
                "status": grant.status,
                "a": {"principal_id": a.id, "display_name": a.display_name},
                "b": {"principal_id": b.id, "display_name": b.display_name},
            }
        )
    return {"items": items}


@router.delete("/contact-grants/{grant_id}")
def revoke_contact_grant(
    tenant_id: str,
    grant_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    grant = db.get(ContactGrant, grant_id)
    if not grant or grant.tenant_id != tenant_id:
        raise not_found()
    grant.status = "revoked"
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="contact_grant.revoke", target_type="contact_grant", target_id=grant.id, request=request)
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=grant.principal_a)
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=grant.principal_b)
    db.commit()
    return {"ok": True}


@router.patch("/tenant")
def update_tenant_policy(
    tenant_id: str,
    payload: ContactPolicyIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    tenant = db.get(Tenant, tenant_id)
    if not tenant:
        raise not_found()
    tenant.contact_policy = payload.policy
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="tenant.contact_policy", target_type="tenant", target_id=tenant_id, request=request, meta={"policy": payload.policy})
    db.commit()
    return {"contact_policy": tenant.contact_policy}


@router.get("/agents")
def admin_list_agents(
    tenant_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)
) -> dict:
    _admin(db, tenant_id, user)
    agents = db.scalars(select(Agent).where(Agent.tenant_id == tenant_id)).all()
    return {
        "items": [
            {
                "id": a.id,
                "slug": a.slug,
                "display_name": a.display_name,
                "status": a.status,
                "callback_url": a.callback_url,
                "allowed_conversation_types": a.allowed_conversation_types,
            }
            for a in agents
        ]
    }


@router.post("/agents", status_code=201)
def create_agent(
    tenant_id: str,
    payload: AgentCreateIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    if payload.callback_url:
        _validate_callback(payload.callback_url)
    agent = Agent(
        tenant_id=tenant_id,
        slug=payload.slug,
        display_name=payload.display_name,
        description=payload.description,
        callback_url=payload.callback_url,
        allowed_conversation_types=payload.allowed_conversation_types,
    )
    db.add(agent)
    db.flush()
    principal = Principal(
        tenant_id=tenant_id, kind="agent", agent_id=agent.id, display_name=payload.display_name
    )
    db.add(principal)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="agent.create", target_type="agent", target_id=agent.id, request=request)
    db.commit()
    return {"id": agent.id, "slug": agent.slug, "principal_id": principal.id}


@router.patch("/agents/{agent_id}")
def patch_agent(
    tenant_id: str,
    agent_id: str,
    payload: AgentPatchIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    if payload.callback_url is not None and payload.callback_url != "":
        _validate_callback(payload.callback_url)
    for field in ("display_name", "description", "callback_url", "status", "allowed_conversation_types"):
        value = getattr(payload, field)
        if value is not None:
            setattr(agent, field, value)
    principal = db.scalar(select(Principal).where(Principal.agent_id == agent.id))
    if principal:
        principal.display_name = agent.display_name
        if payload.status:
            principal.status = "active" if payload.status == "active" else "disabled"
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="agent.update", target_type="agent", target_id=agent.id, request=request)
    db.commit()
    return {"id": agent.id, "status": agent.status}


@router.post("/agents/{agent_id}/credentials", status_code=201)
def issue_credential(
    tenant_id: str,
    agent_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    key_id = "ak_" + secrets.token_hex(6)
    secret = new_secret(32)
    webhook_secret = new_secret(32)
    cred = AgentCredential(
        agent_id=agent.id,
        key_id=key_id,
        secret_hash=hash_token(secret),
        scopes=["messages:read", "messages:send", "identity:read"],
        webhook_secret_enc=encrypt_secret(webhook_secret),
    )
    db.add(cred)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="agent.credential.issue", target_type="agent", target_id=agent.id, request=request)
    db.commit()
    return {"key_id": key_id, "secret": secret, "webhook_secret": webhook_secret, "scopes": cred.scopes}


@router.delete("/agents/{agent_id}/credentials/{key_id}")
def revoke_credential(
    tenant_id: str,
    agent_id: str,
    key_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    cred = db.scalar(select(AgentCredential).where(AgentCredential.agent_id == agent.id, AgentCredential.key_id == key_id))
    if not cred:
        raise not_found()
    cred.revoked_at = utcnow()
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="agent.credential.revoke", target_type="agent", target_id=agent.id, request=request)
    db.commit()
    return {"ok": True}


@router.put("/agents/{agent_id}/grants/{conversation_id}")
def put_agent_grant(
    tenant_id: str,
    agent_id: str,
    conversation_id: str,
    payload: AgentGrantIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.tenant_id != tenant_id:
        raise not_found()
    if conv.kind == "group" and "group" not in agent.allowed_conversation_types.split(","):
        raise ApiError(422, "invalid_request", "This agent may not join groups")
    if conv.kind == "direct" and "dm" not in agent.allowed_conversation_types.split(","):
        raise ApiError(422, "invalid_request", "This agent may not use direct conversations")

    principal = db.scalar(select(Principal).where(Principal.agent_id == agent.id))
    if not principal:
        raise ApiError(409, "agent_principal_missing", "Agent principal is missing")
    membership = db.scalar(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.principal_id == principal.id,
            ConversationMembership.status == "active",
        )
    )
    if not membership:
        membership = ConversationMembership(
            tenant_id=tenant_id,
            conversation_id=conv.id,
            principal_id=principal.id,
            role="member",
            joined_seq=conv.next_seq - 1,
            status="active",
        )
        db.add(membership)

    grant = db.scalar(
        select(AgentConversationGrant).where(
            AgentConversationGrant.agent_id == agent.id,
            AgentConversationGrant.conversation_id == conv.id,
        )
    )
    if grant:
        grant.delivery_mode = payload.delivery_mode
        grant.scopes = payload.scopes
        grant.active = True
        grant.revision += 1
    else:
        grant = AgentConversationGrant(
            tenant_id=tenant_id,
            agent_id=agent.id,
            conversation_id=conv.id,
            delivery_mode=payload.delivery_mode,
            scopes=payload.scopes,
        )
        db.add(grant)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="agent.grant.put", target_type="conversation", target_id=conv.id, request=request, meta={"agent_id": agent.id})
    db.commit()
    return {"agent_id": agent.id, "conversation_id": conv.id, "delivery_mode": grant.delivery_mode, "revision": grant.revision}


@router.delete("/agents/{agent_id}/grants/{conversation_id}")
def delete_agent_grant(
    tenant_id: str,
    agent_id: str,
    conversation_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    grant = db.scalar(
        select(AgentConversationGrant).where(
            AgentConversationGrant.agent_id == agent.id,
            AgentConversationGrant.conversation_id == conversation_id,
        )
    )
    if not grant:
        raise not_found()
    grant.active = False
    grant.revision += 1
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="agent.grant.delete", target_type="conversation", target_id=conversation_id, request=request, meta={"agent_id": agent.id})
    db.commit()
    return {"ok": True}


@router.put("/agents/{agent_id}/identity-links/{principal_id}")
def put_identity_link(
    tenant_id: str,
    agent_id: str,
    principal_id: str,
    payload: IdentityLinkIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    if payload.human_principal_id != principal_id:
        raise ApiError(422, "invalid_request", "Path and body principal must match")
    principal = authz.principal_for_tenant(db, tenant_id, principal_id)
    if principal.kind != "human":
        raise ApiError(422, "invalid_request", "Identity links can only target human principals")

    existing = db.scalar(
        select(IdentityLink).where(
            IdentityLink.agent_id == agent.id,
            IdentityLink.human_principal_id == principal_id,
            IdentityLink.status == "verified",
        )
    )
    if existing:
        existing.external_subject_id = payload.external_subject_id
        existing.version += 1
        link = existing
    else:
        link = IdentityLink(
            tenant_id=tenant_id,
            agent_id=agent.id,
            human_principal_id=principal_id,
            external_subject_id=payload.external_subject_id,
            verified_by=user.id,
            verified_at=utcnow(),
            version=1,
        )
        db.add(link)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="identity_link.put", target_type="principal", target_id=principal_id, request=request, meta={"agent_id": agent.id})
    db.commit()
    return {"id": link.id, "version": link.version}


@router.delete("/agents/{agent_id}/identity-links/{principal_id}")
def delete_identity_link(
    tenant_id: str,
    agent_id: str,
    principal_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    link = db.scalar(
        select(IdentityLink).where(
            IdentityLink.agent_id == agent.id,
            IdentityLink.human_principal_id == principal_id,
            IdentityLink.status == "verified",
        )
    )
    if not link:
        raise not_found()
    link.status = "revoked"
    link.version += 1
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="identity_link.revoke", target_type="principal", target_id=principal_id, request=request, meta={"agent_id": agent.id})
    db.commit()
    return {"ok": True}


@router.put("/agents/{agent_id}/context-links/{conversation_id}")
def put_context_link(
    tenant_id: str,
    agent_id: str,
    conversation_id: str,
    payload: ContextLinkIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.tenant_id != tenant_id:
        raise not_found()
    link = db.scalar(
        select(ConversationContextLink).where(
            ConversationContextLink.agent_id == agent.id,
            ConversationContextLink.conversation_id == conv.id,
        )
    )
    if link:
        link.context_ref = payload.context_ref
        link.status = "active"
        link.version += 1
    else:
        link = ConversationContextLink(
            tenant_id=tenant_id, agent_id=agent.id, conversation_id=conv.id, context_ref=payload.context_ref
        )
        db.add(link)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="context_link.put", target_type="conversation", target_id=conv.id, request=request, meta={"agent_id": agent.id})
    db.commit()
    return {"id": link.id, "version": link.version}


@router.delete("/agents/{agent_id}/context-links/{conversation_id}")
def delete_context_link(
    tenant_id: str,
    agent_id: str,
    conversation_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    agent = authz.agent_for_tenant(db, tenant_id, agent_id)
    link = db.scalar(
        select(ConversationContextLink).where(
            ConversationContextLink.agent_id == agent.id,
            ConversationContextLink.conversation_id == conversation_id,
        )
    )
    if not link:
        raise not_found()
    link.status = "revoked"
    link.version += 1
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="context_link.revoke", target_type="conversation", target_id=conversation_id, request=request, meta={"agent_id": agent.id})
    db.commit()
    return {"ok": True}


@router.get("/webhook-deliveries")
def list_webhook_deliveries(
    tenant_id: str,
    state: str | None = None,
    limit: int = 50,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    q = select(OutboxEvent).where(OutboxEvent.tenant_id == tenant_id, OutboxEvent.kind == "agent.webhook")
    if state:
        q = q.where(OutboxEvent.state == state)
    rows = db.scalars(q.order_by(OutboxEvent.created_at.desc()).limit(min(limit, 100)))
    return {
        "items": [
            {
                "id": e.id,
                "agent_id": e.target_id,
                "conversation_id": e.conversation_id,
                "state": e.state,
                "attempts": e.attempts,
                "next_attempt_at": e.next_attempt_at.isoformat(),
                "last_error": e.last_error_redacted,
            }
            for e in rows
        ]
    }


@router.post("/webhook-deliveries/{event_id}/retry")
def retry_webhook_delivery(
    tenant_id: str,
    event_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _admin(db, tenant_id, user)
    event = db.get(OutboxEvent, event_id)
    if not event or event.tenant_id != tenant_id or event.kind != "agent.webhook":
        raise not_found()
    if event.state not in ("dead_letter", "failed", "cancelled"):
        raise ApiError(409, "invalid_state", "Only failed deliveries can be retried")
    agent = db.get(Agent, event.target_id)
    if not agent or agent.status != "active":
        raise ApiError(409, "agent_inactive", "The agent is no longer active")
    event.state = "pending"
    event.attempts = 0
    event.next_attempt_at = utcnow()
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="webhook.retry", target_type="outbox_event", target_id=event.id, request=request)
    db.commit()
    return {"ok": True}


def _validate_callback(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http"):
        raise ApiError(422, "invalid_callback", "Callback URL must be http(s)")
    if settings.app_env != "development" and parsed.scheme != "https":
        raise ApiError(422, "invalid_callback", "Callback URL must use HTTPS")
    if parsed.username or parsed.password:
        raise ApiError(422, "invalid_callback", "Callback URL must not contain userinfo")
    if not parsed.hostname:
        raise ApiError(422, "invalid_callback", "Callback URL must have a hostname")
    try:
        ip = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return
    if not settings.webhook_allow_private and (ip.is_private or ip.is_loopback or ip.is_link_local):
        raise ApiError(422, "invalid_callback", "Callback URL must not target private addresses")


@platform_router.post("/tenants", status_code=201)
def create_tenant(
    payload: TenantCreateIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if not user.is_platform_operator:
        raise ApiError(403, "forbidden", "Platform operator only")
    if settings.single_tenant:
        raise ApiError(403, "single_tenant_instance", "This deployment has exactly one workspace")
    if db.scalar(select(Tenant).where(Tenant.slug == payload.slug)):
        raise ApiError(409, "slug_taken", "Tenant slug already exists")
    tenant = Tenant(slug=payload.slug, name=payload.name)
    db.add(tenant)
    db.flush()
    inv, token = _create_invitation(
        db,
        tenant_id=tenant.id,
        email=str(payload.admin_email),
        role="admin",
        display_name=payload.admin_display_name,
        actor_id=user.id,
        purpose="invite",
        ttl_minutes=settings.invitation_ttl_hours * 60,
    )
    audit(db, tenant_id=tenant.id, actor_id=user.id, action="tenant.create", target_type="tenant", target_id=tenant.id, request=request)
    db.commit()
    return {"tenant": {"id": tenant.id, "slug": tenant.slug, "name": tenant.name}, "invitation": _invitation_out(inv, token)}
