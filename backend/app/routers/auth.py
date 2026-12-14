from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import check_origin, current_login_session, current_user, limiter, rate_limit, utcnow
from ..errors import ApiError, forbidden, not_found, unauthenticated
from ..instance import ensure_instance_workspace
from ..models import LoginSession, Principal, PushSubscription, Tenant, TenantMember, User
from ..schemas import InvitationAcceptIn, LoginIn, MeOut, RedeemIn, RegisterIn, ResetIn
from ..security import (
    hash_password,
    hash_token,
    new_secret,
    normalize_email,
    session_expiries,
    verify_password,
)
from ..services.audit import audit
from ..models import Invitation

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/config")
def public_config() -> dict:
    """Public, non-sensitive deployment policy for the login screen."""
    return {
        "single_tenant": settings.single_tenant,
        "allow_public_signup": settings.allow_public_signup,
        "instance_name": settings.instance_name,
    }


def _set_auth_cookies(response: Response, session_token: str) -> None:
    max_age = settings.session_absolute_days * 86400
    response.set_cookie(
        settings.session_cookie,
        session_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        settings.csrf_cookie,
        new_secret(24),
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(settings.session_cookie, path="/")
    response.delete_cookie(settings.csrf_cookie, path="/")


def issue_session(db: Session, user: User, device_label: str | None) -> tuple[str, LoginSession]:
    token = new_secret(32)
    idle, absolute = session_expiries()
    session = LoginSession(
        token_hash=hash_token(token),
        user_id=user.id,
        device_label=device_label,
        last_seen_at=utcnow(),
        idle_expires_at=idle,
        absolute_expires_at=absolute,
    )
    db.add(session)
    db.flush()
    return token, session


def _tenant_list(db: Session, user: User) -> list[dict]:
    query = (
        select(TenantMember, Tenant, Principal)
        .join(Tenant, Tenant.id == TenantMember.tenant_id)
        .join(Principal, (Principal.tenant_id == TenantMember.tenant_id) & (Principal.user_id == user.id))
        .where(TenantMember.user_id == user.id, TenantMember.status == "active", Tenant.status == "active")
    )
    if settings.single_tenant:
        query = query.where(Tenant.slug == settings.instance_slug)
    rows = db.execute(query).all()
    return [
        {
            "id": t.id,
            "slug": t.slug,
            "name": t.name,
            "role": m.role,
            "principal_id": p.id,
            "contact_policy": t.contact_policy,
        }
        for m, t, p in rows
    ]


def _require_instance_invitation(db: Session, tenant_id: str) -> None:
    if not settings.single_tenant:
        return
    tenant = db.scalar(select(Tenant).where(Tenant.slug == settings.instance_slug))
    if not tenant or tenant.id != tenant_id:
        raise ApiError(400, "invalid_token", "This link is invalid or has expired")


def _invitation_by_token(db: Session, token: str, purpose: str, lock: bool = False) -> Invitation:
    query = select(Invitation).where(Invitation.token_hash == hash_token(token))
    if lock:
        query = query.with_for_update()
    inv = db.scalar(query)
    now = utcnow()
    if (
        not inv
        or inv.purpose != purpose
        or inv.used_at is not None
        or inv.revoked_at is not None
        or inv.expires_at < now
    ):
        raise ApiError(400, "invalid_token", "This link is invalid or has expired")
    return inv


@router.post("/invitations/redeem", dependencies=[Depends(check_origin), Depends(rate_limit("redeem", 20, 60))])
def redeem_invitation(
    payload: RedeemIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> dict:
    inv = _invitation_by_token(db, payload.token, "invite", lock=True)
    _require_instance_invitation(db, inv.tenant_id)

    user = db.scalar(select(User).where(User.normalized_email == normalize_email(inv.intended_email)))
    if user and user.password_hash:
        raise ApiError(409, "account_exists", "An account already exists for this invitation; sign in instead")
    if not user:
        user = User(
            normalized_email=normalize_email(inv.intended_email),
            display_name=payload.display_name or inv.intended_email.split("@")[0],
            password_hash=hash_password(payload.password),
            status="active",
        )
        db.add(user)
        db.flush()
    else:
        user.password_hash = hash_password(payload.password)
        if payload.display_name:
            user.display_name = payload.display_name

    tenant = db.get(Tenant, inv.tenant_id)
    if not tenant or tenant.status != "active":
        raise not_found()

    membership = db.scalar(
        select(TenantMember).where(TenantMember.tenant_id == tenant.id, TenantMember.user_id == user.id)
    )
    if not membership:
        membership = TenantMember(tenant_id=tenant.id, user_id=user.id, role=inv.role, status="active")
        db.add(membership)
        db.flush()
    else:
        membership.role = inv.role if membership.role != "admin" else "admin"
        membership.status = "active"

    principal = db.scalar(
        select(Principal).where(
            Principal.tenant_id == tenant.id, Principal.user_id == user.id, Principal.kind == "human"
        )
    )
    if not principal:
        principal = Principal(
            tenant_id=tenant.id,
            kind="human",
            user_id=user.id,
            display_name=payload.display_name or user.display_name,
            status="active",
        )
        db.add(principal)
    else:
        principal.status = "active"
        if payload.display_name:
            principal.display_name = payload.display_name

    inv.used_at = utcnow()
    token, session = issue_session(db, user, "invitation")
    audit(
        db,
        tenant_id=tenant.id,
        actor_id=user.id,
        action="invitation.redeem",
        target_type="invitation",
        target_id=inv.id,
        request=request,
    )
    db.commit()

    _set_auth_cookies(response, token)
    return {
        "user": {"id": user.id, "email": user.normalized_email, "display_name": user.display_name},
        "tenants": _tenant_list(db, user),
        "current_tenant_id": tenant.id,
        "session_id": session.id,
    }


def _mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    visible = local[:2] if len(local) > 2 else local[:1]
    return f"{visible}***@{domain}"


@router.get("/invitations/preview", dependencies=[Depends(rate_limit("invite_preview", 30, 60))])
def preview_invitation(token: str, db: Session = Depends(get_db)) -> dict:
    inv = _invitation_by_token(db, token, "invite")
    _require_instance_invitation(db, inv.tenant_id)
    tenant = db.get(Tenant, inv.tenant_id)
    if not tenant or tenant.status != "active":
        raise not_found()
    return {
        "tenant_name": tenant.name,
        "tenant_slug": tenant.slug,
        "email_masked": _mask_email(inv.intended_email),
        "role": inv.role,
        "expires_at": inv.expires_at.isoformat(),
        "purpose": inv.purpose,
    }


@router.post("/invitations/accept", dependencies=[Depends(rate_limit("invite_accept", 20, 60))])
def accept_invitation(
    payload: InvitationAcceptIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    inv = _invitation_by_token(db, payload.token, "invite", lock=True)
    _require_instance_invitation(db, inv.tenant_id)
    if normalize_email(inv.intended_email) != user.normalized_email:
        raise ApiError(400, "invalid_token", "This invitation is not for the signed-in account")
    tenant = db.get(Tenant, inv.tenant_id)
    if not tenant or tenant.status != "active":
        raise not_found()

    membership = db.scalar(
        select(TenantMember)
        .where(TenantMember.tenant_id == tenant.id, TenantMember.user_id == user.id)
        .with_for_update()
    )
    if membership and membership.status == "disabled":
        raise ApiError(403, "membership_disabled", "This account is disabled in that organisation")
    if membership and membership.status == "active":
        inv.used_at = inv.used_at or utcnow()
        db.commit()
        return {"tenant": {"id": tenant.id, "slug": tenant.slug, "name": tenant.name}, "already_member": True}

    if not membership:
        membership = TenantMember(tenant_id=tenant.id, user_id=user.id, role=inv.role, status="active")
        db.add(membership)
    else:
        membership.role = inv.role if membership.role != "admin" else "admin"
        membership.status = "active"

    principal = db.scalar(
        select(Principal).where(
            Principal.tenant_id == tenant.id, Principal.user_id == user.id, Principal.kind == "human"
        )
    )
    if not principal:
        principal = Principal(
            tenant_id=tenant.id, kind="human", user_id=user.id, display_name=user.display_name, status="active"
        )
        db.add(principal)
    else:
        principal.status = "active"

    inv.used_at = utcnow()
    audit(db, tenant_id=tenant.id, actor_id=user.id, action="invitation.accept", target_type="invitation", target_id=inv.id, request=request)
    db.commit()
    return {"tenant": {"id": tenant.id, "slug": tenant.slug, "name": tenant.name}, "already_member": False}


@router.post("/login", dependencies=[Depends(check_origin), Depends(rate_limit("login", 10, 60))])
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.normalized_email == normalize_email(str(payload.email))))
    ok = verify_password(payload.password, user.password_hash if user else None)
    if not user or not ok or user.status != "active" or not user.password_hash:
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect")
    if settings.single_tenant and not _tenant_list(db, user):
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect")
    token, session = issue_session(db, user, payload.device_label)
    db.commit()
    _set_auth_cookies(response, token)
    return {
        "user": {"id": user.id, "email": user.normalized_email, "display_name": user.display_name},
        "tenants": _tenant_list(db, user),
        "session_id": session.id,
    }


@router.post("/register", status_code=201, dependencies=[Depends(check_origin), Depends(rate_limit("register", 10, 60))])
def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    if not settings.single_tenant:
        raise ApiError(403, "registration_requires_instance", "Self-registration is only available in single-tenant mode")
    if not settings.allow_public_signup:
        raise ApiError(403, "registration_closed", "Self-registration is disabled for this deployment")

    email = normalize_email(str(payload.email))
    if db.scalar(select(User).where(User.normalized_email == email)):
        raise ApiError(409, "account_exists", "An account with this email already exists")

    tenant = ensure_instance_workspace(db)
    # Serialize the first-admin decision for this deployment.
    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant.id).with_for_update())
    if not tenant:
        raise ApiError(503, "instance_unavailable", "The workspace is not ready")

    admin_exists = db.scalar(
        select(TenantMember.id).where(
            TenantMember.tenant_id == tenant.id,
            TenantMember.role == "admin",
            TenantMember.status == "active",
        ).limit(1)
    )
    configured_admin = normalize_email(settings.instance_admin_email) if settings.instance_admin_email else ""
    role = "admin" if (email == configured_admin) or (not admin_exists and not configured_admin) else "member"

    user = User(
        normalized_email=email,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()
    db.add(TenantMember(tenant_id=tenant.id, user_id=user.id, role=role, status="active"))
    db.add(Principal(tenant_id=tenant.id, kind="human", user_id=user.id, display_name=user.display_name))
    audit(db, tenant_id=tenant.id, actor_id=user.id, action="account.register", target_type="user", target_id=user.id, request=request)
    token, session = issue_session(db, user, payload.device_label)
    db.commit()
    _set_auth_cookies(response, token)
    return {
        "user": {"id": user.id, "email": user.normalized_email, "display_name": user.display_name},
        "tenants": _tenant_list(db, user),
        "session_id": session.id,
        "role": role,
    }


@router.post("/logout", dependencies=[Depends(check_origin)])
def logout(
    response: Response,
    db: Session = Depends(get_db),
    session: LoginSession = Depends(current_login_session),
) -> dict:
    session.revoked_at = utcnow()
    for sub in db.scalars(
        select(PushSubscription).where(PushSubscription.session_id == session.id, PushSubscription.status == "active")
    ):
        sub.status = "revoked"
    db.commit()
    _clear_auth_cookies(response)
    return {"ok": True}


@router.post("/reset", dependencies=[Depends(check_origin), Depends(rate_limit("reset", 10, 60))])
def complete_reset(payload: ResetIn, request: Request, db: Session = Depends(get_db)) -> dict:
    inv = _invitation_by_token(db, payload.token, "reset", lock=True)
    user = db.scalar(select(User).where(User.normalized_email == normalize_email(inv.intended_email)))
    if not user or user.status != "active":
        raise ApiError(400, "invalid_token", "This link is invalid or has expired")
    user.password_hash = hash_password(payload.new_password)
    inv.used_at = utcnow()
    for s in db.scalars(select(LoginSession).where(LoginSession.user_id == user.id, LoginSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()
    for sub in db.scalars(
        select(PushSubscription).where(PushSubscription.user_id == user.id, PushSubscription.status == "active")
    ):
        sub.status = "revoked"
    audit(db, tenant_id=None, actor_id=user.id, action="password.reset", target_type="user", target_id=user.id, request=request)
    db.commit()
    return {"ok": True}


# ---- /me -------------------------------------------------------------------------------------

me_router = APIRouter(prefix="/me", tags=["me"])


@me_router.get("")
def get_me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return {
        "id": user.id,
        "email": user.normalized_email,
        "display_name": user.display_name,
        "is_platform_operator": user.is_platform_operator,
        "single_tenant": settings.single_tenant,
        "tenants": _tenant_list(db, user),
    }


@me_router.get("/tenants")
def get_my_tenants(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return {"items": _tenant_list(db, user)}


@me_router.get("/sessions")
def get_my_sessions(
    user: User = Depends(current_user),
    session: LoginSession = Depends(current_login_session),
    db: Session = Depends(get_db),
) -> dict:
    rows = db.scalars(
        select(LoginSession)
        .where(LoginSession.user_id == user.id, LoginSession.revoked_at.is_(None))
        .order_by(LoginSession.created_at.desc())
    )
    now = utcnow()
    return {
        "items": [
            {
                "id": s.id,
                "device_label": s.device_label,
                "created_at": s.created_at.isoformat(),
                "last_seen_at": s.last_seen_at.isoformat(),
                "current": s.id == session.id,
                "expired": s.absolute_expires_at < now,
            }
            for s in rows
        ]
    }


@me_router.delete("/sessions/{session_id}")
def revoke_my_session(
    session_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    s = db.get(LoginSession, session_id)
    if not s or s.user_id != user.id:
        raise not_found()
    s.revoked_at = utcnow()
    for sub in db.scalars(
        select(PushSubscription).where(PushSubscription.session_id == s.id, PushSubscription.status == "active")
    ):
        sub.status = "revoked"
    db.commit()
    return {"ok": True}


@me_router.post("/sessions/revoke-all")
def revoke_all_sessions(
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    for s in db.scalars(select(LoginSession).where(LoginSession.user_id == user.id, LoginSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()
    for sub in db.scalars(
        select(PushSubscription).where(PushSubscription.user_id == user.id, PushSubscription.status == "active")
    ):
        sub.status = "revoked"
    db.commit()
    _clear_auth_cookies(response)
    return {"ok": True}
