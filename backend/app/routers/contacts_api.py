from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, rate_limit, utcnow
from ..errors import ApiError, forbidden, not_found
from ..models import (
    ContactGrant,
    ContactInvite,
    ContactRequest,
    Principal,
    Tenant,
    User,
)
from ..schemas import ContactInviteRedeemIn
from ..security import hash_token, new_secret
from ..services import authz
from ..services.audit import audit
from ..routers.conversations import notify

router = APIRouter(prefix="/tenants/{tenant_id}", tags=["contacts"])

CONTACT_INVITE_TTL_HOURS = 72


def _request_public(db: Session, req: ContactRequest) -> dict:
    frm = db.get(Principal, req.from_principal_id)
    to = db.get(Principal, req.to_principal_id)
    return {
        "id": req.id,
        "status": req.status,
        "from": {"principal_id": req.from_principal_id, "display_name": frm.display_name if frm else "Unknown"},
        "to": {"principal_id": req.to_principal_id, "display_name": to.display_name if to else "Unknown"},
        "created_at": req.created_at.isoformat(),
    }


@router.post("/contact-invites", status_code=201, dependencies=[Depends(rate_limit("contact_invite", 10, 60))])
def create_contact_invite(
    tenant_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.contact_policy != "mutual_invite":
        raise ApiError(403, "policy_admin_only", "This organisation requires an admin to approve contacts")
    token = new_secret(32)
    inv = ContactInvite(
        tenant_id=tenant_id,
        inviter_principal_id=me.id,
        token_hash=hash_token(token),
        expires_at=utcnow() + timedelta(hours=CONTACT_INVITE_TTL_HOURS),
    )
    db.add(inv)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="contact_invite.create", target_type="contact_invite", target_id=inv.id, request=request)
    db.commit()
    return {"id": inv.id, "token": token, "expires_at": inv.expires_at.isoformat()}


@router.post("/contact-invites/redeem", dependencies=[Depends(rate_limit("contact_invite_redeem", 20, 60))])
def redeem_contact_invite(
    tenant_id: str,
    payload: ContactInviteRedeemIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.contact_policy != "mutual_invite":
        raise ApiError(403, "policy_admin_only", "This organisation requires an admin to approve contacts")
    inv = db.scalar(
        select(ContactInvite).where(ContactInvite.token_hash == hash_token(payload.token)).with_for_update()
    )
    if (
        not inv
        or inv.tenant_id != tenant_id
        or inv.used_at is not None
        or inv.revoked_at is not None
        or inv.expires_at < utcnow()
    ):
        raise ApiError(400, "invalid_token", "This contact invitation is invalid or has expired")
    if inv.inviter_principal_id == me.id:
        raise ApiError(422, "invalid_request", "You cannot add yourself")
    inviter = authz.principal_for_tenant(db, tenant_id, inv.inviter_principal_id)
    if inviter.kind != "human":
        raise ApiError(422, "invalid_request", "Contact invitations must target a human")
    a, b = sorted([me.id, inviter.id])
    existing_grant = db.scalar(
        select(ContactGrant).where(
            ContactGrant.tenant_id == tenant_id,
            ContactGrant.principal_a == a,
            ContactGrant.principal_b == b,
            ContactGrant.status == "active",
        )
    )
    if existing_grant:
        inv.used_at = utcnow()
        db.commit()
        return {"status": "already_contacts"}
    pending = db.scalar(
        select(ContactRequest).where(
            ContactRequest.tenant_id == tenant_id,
            ContactRequest.from_principal_id == me.id,
            ContactRequest.to_principal_id == inviter.id,
            ContactRequest.status == "pending",
        )
    )
    if pending:
        inv.used_at = utcnow()
        db.commit()
        return {"status": "pending", "request": _request_public(db, pending)}
    req = ContactRequest(
        tenant_id=tenant_id, from_principal_id=me.id, to_principal_id=inviter.id, status="pending"
    )
    db.add(req)
    inv.used_at = utcnow()
    db.flush()
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=inviter.id)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="contact_request.create", target_type="contact_request", target_id=req.id, request=request)
    db.commit()
    return {"status": "pending", "request": _request_public(db, req)}


@router.get("/contact-requests")
def list_contact_requests(
    tenant_id: str,
    direction: str = "incoming",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    q = select(ContactRequest).where(ContactRequest.tenant_id == tenant_id, ContactRequest.status == "pending")
    if direction == "incoming":
        q = q.where(ContactRequest.to_principal_id == me.id)
    elif direction == "outgoing":
        q = q.where(ContactRequest.from_principal_id == me.id)
    else:
        raise ApiError(422, "invalid_request", "direction must be incoming or outgoing")
    rows = db.scalars(q.order_by(ContactRequest.created_at.desc()).limit(100))
    return {"items": [_request_public(db, r) for r in rows]}


@router.post("/contact-requests/{request_id}/accept")
def accept_contact_request(
    tenant_id: str,
    request_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.contact_policy != "mutual_invite":
        raise ApiError(403, "policy_admin_only", "This organisation requires an admin to approve contacts")
    req = db.scalar(
        select(ContactRequest).where(ContactRequest.id == request_id).with_for_update()
    )
    if not req or req.tenant_id != tenant_id:
        raise not_found()
    if req.to_principal_id != me.id:
        raise forbidden()
    if req.status != "pending":
        raise ApiError(409, "invalid_state", "This request is no longer pending")
    authz.principal_for_tenant(db, tenant_id, req.from_principal_id)
    a, b = sorted([req.from_principal_id, req.to_principal_id])
    grant = db.scalar(
        select(ContactGrant).where(
            ContactGrant.tenant_id == tenant_id,
            ContactGrant.principal_a == a,
            ContactGrant.principal_b == b,
        )
    )
    if grant:
        grant.status = "active"
    else:
        grant = ContactGrant(tenant_id=tenant_id, principal_a=a, principal_b=b, granted_by=user.id)
        db.add(grant)
    req.status = "accepted"
    req.responded_at = utcnow()
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=req.from_principal_id)
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=req.to_principal_id)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="contact_request.accept", target_type="contact_request", target_id=req.id, request=request)
    db.commit()
    return {"status": "accepted", "grant_id": grant.id}


@router.post("/contact-requests/{request_id}/reject")
def reject_contact_request(
    tenant_id: str,
    request_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    req = db.scalar(select(ContactRequest).where(ContactRequest.id == request_id).with_for_update())
    if not req or req.tenant_id != tenant_id:
        raise not_found()
    if req.to_principal_id != me.id:
        raise forbidden()
    if req.status != "pending":
        raise ApiError(409, "invalid_state", "This request is no longer pending")
    req.status = "rejected"
    req.responded_at = utcnow()
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=req.from_principal_id)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="contact_request.reject", target_type="contact_request", target_id=req.id, request=request)
    db.commit()
    return {"status": "rejected"}


@router.post("/contact-requests/{request_id}/cancel")
def cancel_contact_request(
    tenant_id: str,
    request_id: str,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    _, me = authz.require_member(db, tenant_id, user)
    req = db.scalar(select(ContactRequest).where(ContactRequest.id == request_id).with_for_update())
    if not req or req.tenant_id != tenant_id:
        raise not_found()
    if req.from_principal_id != me.id:
        raise forbidden()
    if req.status != "pending":
        raise ApiError(409, "invalid_state", "This request is no longer pending")
    req.status = "cancelled"
    req.responded_at = utcnow()
    notify(db, "contact.changed", tenant_id=tenant_id, principal_id=req.to_principal_id)
    audit(db, tenant_id=tenant_id, actor_id=user.id, action="contact_request.cancel", target_type="contact_request", target_id=req.id, request=request)
    db.commit()
    return {"status": "cancelled"}
