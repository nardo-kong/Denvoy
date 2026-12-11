from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from ..models import AuditLog


def audit(
    db: Session,
    *,
    tenant_id: str | None,
    actor_id: str | None,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    outcome: str = "ok",
    request: Request | None = None,
    meta: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            outcome=outcome,
            request_id=getattr(request.state, "request_id", None) if request else None,
            safe_metadata=meta or {},
        )
    )
