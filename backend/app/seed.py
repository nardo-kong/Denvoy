"""Development seed data. Never run this in production.

Creates two isolated tenants, human accounts, agents and a demo group.
All data is synthetic; passwords come from SEED_PASSWORD.
"""
from __future__ import annotations

import os
import secrets as pysecrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import SessionLocal
from .models import (
    Agent,
    AgentConversationGrant,
    AgentCredential,
    ContactGrant,
    Conversation,
    ConversationContextLink,
    ConversationMembership,
    IdentityLink,
    Principal,
    Tenant,
    TenantMember,
    User,
)
from .security import hash_password, hash_token, normalize_email
from .services.crypto import encrypt_secret

PASSWORD = os.environ.get("SEED_PASSWORD") or ""
if len(PASSWORD) < 12:
    raise SystemExit("SEED_PASSWORD (>=12 chars) must be set to seed demo users")
AGENT_SECRET = os.environ.get("SEED_AGENT_SECRET") or pysecrets.token_urlsafe(24)
WEBHOOK_SECRET = os.environ.get("SEED_WEBHOOK_SECRET") or pysecrets.token_urlsafe(24)


def user(db: Session, email: str, name: str, operator: bool = False) -> User:
    u = db.scalar(select(User).where(User.normalized_email == normalize_email(email)))
    if not u:
        u = User(
            normalized_email=normalize_email(email),
            display_name=name,
            password_hash=hash_password(PASSWORD),
            is_platform_operator=operator,
        )
        db.add(u)
        db.flush()
    return u


def member(db: Session, tenant: Tenant, u: User, role: str = "member") -> Principal:
    tm = db.scalar(select(TenantMember).where(TenantMember.tenant_id == tenant.id, TenantMember.user_id == u.id))
    if not tm:
        db.add(TenantMember(tenant_id=tenant.id, user_id=u.id, role=role))
        db.flush()
    p = db.scalar(select(Principal).where(Principal.tenant_id == tenant.id, Principal.user_id == u.id))
    if not p:
        p = Principal(tenant_id=tenant.id, kind="human", user_id=u.id, display_name=u.display_name)
        db.add(p)
        db.flush()
    return p


def tenant(db: Session, slug: str, name: str) -> Tenant:
    t = db.scalar(select(Tenant).where(Tenant.slug == slug))
    if not t:
        t = Tenant(slug=slug, name=name)
        db.add(t)
        db.flush()
    return t


def agent(db: Session, t: Tenant, slug: str, name: str, types: str, callback: str, key_id: str) -> tuple[Agent, Principal]:
    a = db.scalar(select(Agent).where(Agent.tenant_id == t.id, Agent.slug == slug))
    if not a:
        a = Agent(tenant_id=t.id, slug=slug, display_name=name, callback_url=callback, allowed_conversation_types=types)
        db.add(a)
        db.flush()
    p = db.scalar(select(Principal).where(Principal.tenant_id == t.id, Principal.agent_id == a.id))
    if not p:
        p = Principal(tenant_id=t.id, kind="agent", agent_id=a.id, display_name=name)
        db.add(p)
        db.flush()
    cred = db.scalar(select(AgentCredential).where(AgentCredential.key_id == key_id))
    if not cred:
        db.add(
            AgentCredential(
                agent_id=a.id,
                key_id=key_id,
                secret_hash=hash_token(AGENT_SECRET),
                scopes=["messages:read", "messages:send", "identity:read"],
                webhook_secret_enc=encrypt_secret(WEBHOOK_SECRET),
            )
        )
    return a, p


def grant(db: Session, t: Tenant, a: str, b: str, by: str) -> None:
    lo, hi = sorted([a, b])
    g = db.scalar(select(ContactGrant).where(ContactGrant.tenant_id == t.id, ContactGrant.principal_a == lo, ContactGrant.principal_b == hi))
    if not g:
        db.add(ContactGrant(tenant_id=t.id, principal_a=lo, principal_b=hi, granted_by=by))


def main() -> None:
    if settings.app_env == "production":
        raise SystemExit("Refusing to seed demo data in production")
    db = SessionLocal()
    try:
        ops = user(db, "ops@example.com", "Platform Operator", operator=True)

        hotel = tenant(db, "wm-hotel", "WM Hotel")
        acme = tenant(db, "acme", "Acme Enterprise")

        admin = user(db, "admin@wmhotel.test", "Hotel Admin")
        admin_p = member(db, hotel, admin, "admin")
        bride = user(db, "bride@example.test", "Bride")
        bride_p = member(db, hotel, bride)
        groom = user(db, "groom@example.test", "Groom")
        groom_p = member(db, hotel, groom)
        coord = user(db, "coordinator@example.test", "Coordinator")
        coord_p = member(db, hotel, coord)
        guest = user(db, "guest@example.test", "A-Guest")
        guest_p = member(db, hotel, guest)

        for a, b in ((bride_p, groom_p), (bride_p, coord_p), (groom_p, coord_p), (coord_p, admin_p)):
            grant(db, hotel, a.id, b.id, admin.id)

        ent_admin = user(db, "admin@acme.test", "Acme Admin")
        ent_admin_p = member(db, acme, ent_admin, "admin")
        emp1 = user(db, "employee1@acme.test", "Employee One")
        emp1_p = member(db, acme, emp1)
        emp2 = user(db, "employee2@acme.test", "Employee Two")
        emp2_p = member(db, acme, emp2)
        grant(db, acme, ent_admin_p.id, emp1_p.id, ent_admin.id)
        grant(db, acme, ent_admin_p.id, emp2_p.id, ent_admin.id)

        elli, elli_p = agent(db, hotel, "elli", "Elli", "dm,group", "http://echo:9000/webhook/elli", "ak_seed_elli")
        sf, sf_p = agent(db, acme, "sf-agent", "SF Agent", "dm", "http://echo:9000/webhook/sf", "ak_seed_sf")
        echo_h, echo_hp = agent(db, hotel, "echo", "Echo Agent", "dm,group", "http://echo:9000/webhook/echo", "ak_seed_echo")

        # Demo group in the hotel tenant.
        conv = db.scalar(
            select(Conversation).where(Conversation.tenant_id == hotel.id, Conversation.title == "Our Wedding")
        )
        if not conv:
            conv = Conversation(
                tenant_id=hotel.id, kind="group", title="Our Wedding", owner_principal_id=bride_p.id, next_seq=1
            )
            db.add(conv)
            db.flush()
            for p, role in ((bride_p, "owner"), (groom_p, "member"), (coord_p, "admin"), (elli_p, "member"), (echo_hp, "member")):
                db.add(
                    ConversationMembership(
                        tenant_id=hotel.id, conversation_id=conv.id, principal_id=p.id, role=role, joined_seq=0
                    )
                )
            db.flush()
            db.add(
                AgentConversationGrant(
                    tenant_id=hotel.id,
                    agent_id=elli.id,
                    conversation_id=conv.id,
                    delivery_mode="observe_all",
                    scopes=["messages:read", "messages:send"],
                )
            )
            db.add(
                AgentConversationGrant(
                    tenant_id=hotel.id,
                    agent_id=echo_h.id,
                    conversation_id=conv.id,
                    delivery_mode="mention_only",
                    scopes=["messages:read", "messages:send"],
                )
            )
            db.add(
                ConversationContextLink(
                    tenant_id=hotel.id, agent_id=elli.id, conversation_id=conv.id, context_ref="ELLI-EVENT-456"
                )
            )
            db.flush()
            db.add(
                IdentityLink(
                    tenant_id=hotel.id,
                    agent_id=elli.id,
                    human_principal_id=bride_p.id,
                    external_subject_id="elli_person_001",
                    verified_by=admin.id,
                )
            )

        # SF direct conversation.
        agent_principal_id = db.scalar(select(Principal.id).where(Principal.agent_id == sf.id))
        dm_key = ":".join(sorted([emp1_p.id, agent_principal_id]))
        dm = db.scalar(select(Conversation).where(Conversation.tenant_id == acme.id, Conversation.dm_key == dm_key))
        if not dm:
            dm = Conversation(
                tenant_id=acme.id, kind="direct", owner_principal_id=emp1_p.id, next_seq=1, dm_key=dm_key
            )
            db.add(dm)
            db.flush()
            db.add(ConversationMembership(tenant_id=acme.id, conversation_id=dm.id, principal_id=emp1_p.id, role="owner"))
            db.add(ConversationMembership(tenant_id=acme.id, conversation_id=dm.id, principal_id=agent_principal_id, role="member"))
            db.add(
                AgentConversationGrant(
                    tenant_id=acme.id,
                    agent_id=sf.id,
                    conversation_id=dm.id,
                    delivery_mode="mention_only",
                    scopes=["messages:read", "messages:send"],
                )
            )
            db.flush()
            db.add(
                IdentityLink(
                    tenant_id=acme.id,
                    agent_id=sf.id,
                    human_principal_id=emp1_p.id,
                    external_subject_id="SF-USER-1001",
                    verified_by=ent_admin.id,
                )
            )

        db.commit()
        print("Seed complete")
        print(f"  platform operator: ops@example.com / {PASSWORD}")
        print(f"  hotel admin: admin@wmhotel.test / {PASSWORD}")
        print(f"  bride: bride@example.test / {PASSWORD}")
        print(f"  coordinator: coordinator@example.test / {PASSWORD}")
        print(f"  employee1: employee1@acme.test / {PASSWORD}")
        print(f"  elli token: ak_seed_elli.{AGENT_SECRET}")
        print(f"  echo token: ak_seed_echo.{AGENT_SECRET}")
        print(f"  sf token: ak_seed_sf.{AGENT_SECRET}")
        print(f"  webhook signing secret: {WEBHOOK_SECRET}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
