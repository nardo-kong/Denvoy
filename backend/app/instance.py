from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .models import Tenant


def ensure_instance_workspace(db: Session) -> Tenant:
    """Return the one workspace for this deployment, creating it if needed.

    In single-tenant mode `tenants` is an implementation detail: the deployment
    has exactly one row.  The slug is stable so re-deploys and migrations keep
    pointing at the same workspace.
    """
    tenant = db.scalar(select(Tenant).where(Tenant.slug == settings.instance_slug))
    if tenant:
        return tenant
    # A single workspace starts with self-service contact links; an admin can
    # switch to admin_only in Admin -> Contacts.
    tenant = Tenant(slug=settings.instance_slug, name=settings.instance_name, contact_policy="mutual_invite")
    db.add(tenant)
    try:
        db.flush()
    except IntegrityError:
        # Another process created it between the SELECT and INSERT.
        db.rollback()
        tenant = db.scalar(select(Tenant).where(Tenant.slug == settings.instance_slug))
        if not tenant:
            raise
    return tenant
