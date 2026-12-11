from __future__ import annotations

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from ..errors import ApiError, forbidden, not_found
from ..models import (
    Agent,
    ContactGrant,
    Conversation,
    ConversationMembership,
    ConversationContextLink,
    Principal,
    Tenant,
    TenantMember,
    User,
)


def tenant_for(db: Session, tenant_id: str) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.status != "active":
        raise not_found()
    return tenant


def membership_for(db: Session, tenant_id: str, user_id: str) -> TenantMember | None:
    return db.scalar(
        select(TenantMember).where(
            TenantMember.tenant_id == tenant_id,
            TenantMember.user_id == user_id,
        )
    )


def human_principal(db: Session, tenant_id: str, user_id: str) -> Principal | None:
    return db.scalar(
        select(Principal).where(
            Principal.tenant_id == tenant_id,
            Principal.user_id == user_id,
            Principal.kind == "human",
        )
    )


def require_member(db: Session, tenant_id: str, user: User) -> tuple[TenantMember, Principal]:
    tenant_for(db, tenant_id)
    membership = membership_for(db, tenant_id, user.id)
    if not membership or membership.status != "active":
        # Do not reveal tenant existence to non-members.
        raise not_found()
    principal = human_principal(db, tenant_id, user.id)
    if not principal or principal.status != "active":
        raise forbidden()
    return membership, principal


def require_admin(db: Session, tenant_id: str, user: User) -> tuple[TenantMember, Principal]:
    membership, principal = require_member(db, tenant_id, user)
    if membership.role != "admin":
        raise forbidden()
    return membership, principal


def principal_for_tenant(db: Session, tenant_id: str, principal_id: str) -> Principal:
    principal = db.get(Principal, principal_id)
    if not principal or principal.tenant_id != tenant_id or principal.status != "active":
        raise not_found()
    return principal


def conversation_for_member(
    db: Session, tenant_id: str, conversation_id: str, principal: Principal
) -> tuple[Conversation, ConversationMembership]:
    conv = db.get(Conversation, conversation_id)
    if not conv or conv.tenant_id != tenant_id or conv.status != "active":
        raise not_found()
    membership = db.scalar(
        select(ConversationMembership).where(
            ConversationMembership.conversation_id == conv.id,
            ConversationMembership.principal_id == principal.id,
            ConversationMembership.status == "active",
        )
    )
    if not membership:
        raise not_found()
    return conv, membership


def active_memberships(db: Session, conversation_id: str) -> list[ConversationMembership]:
    return list(
        db.scalars(
            select(ConversationMembership).where(
                ConversationMembership.conversation_id == conversation_id,
                ConversationMembership.status == "active",
            )
        )
    )


def is_member(db: Session, conversation_id: str, principal_id: str) -> bool:
    return (
        db.scalar(
            select(ConversationMembership.id).where(
                ConversationMembership.conversation_id == conversation_id,
                ConversationMembership.principal_id == principal_id,
                ConversationMembership.status == "active",
            )
        )
        is not None
    )


def principals_by_id(db: Session, ids: list[str]) -> dict[str, Principal]:
    if not ids:
        return {}
    return {p.id: p for p in db.scalars(select(Principal).where(Principal.id.in_(ids)))}


def contact_allowed(db: Session, tenant_id: str, a_id: str, b_id: str) -> bool:
    if a_id == b_id:
        return False
    lo, hi = sorted([a_id, b_id])
    grant = db.scalar(
        select(ContactGrant.id).where(
            ContactGrant.tenant_id == tenant_id,
            ContactGrant.principal_a == lo,
            ContactGrant.principal_b == hi,
            ContactGrant.status == "active",
        )
    )
    if grant:
        return True
    m1 = aliased(ConversationMembership)
    m2 = aliased(ConversationMembership)
    shared = db.scalar(
        select(m1.id)
        .join(m2, m1.conversation_id == m2.conversation_id)
        .where(
            m1.principal_id == a_id,
            m1.status == "active",
            m2.principal_id == b_id,
            m2.status == "active",
        )
    )
    return shared is not None


def require_can_manage(conv: Conversation, membership: ConversationMembership, tenant_member: TenantMember) -> None:
    if tenant_member.role == "admin":
        return
    if membership.role in ("owner", "admin"):
        return
    raise forbidden()


def agent_for_tenant(db: Session, tenant_id: str, agent_id: str) -> Agent:
    agent = db.get(Agent, agent_id)
    if not agent or agent.tenant_id != tenant_id or agent.status != "active":
        raise not_found()
    return agent


def context_ref_for(db: Session, agent_id: str, conversation_id: str) -> ConversationContextLink | None:
    return db.scalar(
        select(ConversationContextLink).where(
            ConversationContextLink.agent_id == agent_id,
            ConversationContextLink.conversation_id == conversation_id,
            ConversationContextLink.status == "active",
        )
    )


def member_public(db: Session, memberships: list[ConversationMembership]) -> list[dict]:
    principals = principals_by_id(db, [m.principal_id for m in memberships])
    out = []
    for m in memberships:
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
            }
        )
    return out


def canonical_dm_key(a: str, b: str) -> str:
    lo, hi = sorted([a, b])
    return f"{lo}:{hi}"
