import secrets

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.observability import audit
from app.models import Tenant
from app.security import api_key_hash
from app.throttle import count_credential_rejection, reject_credential_attempts


def _bearer_credentials(authorization: str | None) -> str:
    scheme, _, credentials = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not credentials.strip():
        raise HTTPException(status_code=401, detail="Bearer API key required")
    return credentials.strip()


def _is_admin_key(candidate: str) -> bool:
    expected = settings.admin_api_key or ""
    if not expected:
        return False
    return secrets.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def get_tenant(
    request: Request,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> Tenant:
    reject_credential_attempts("tenant", request)
    try:
        credentials = _bearer_credentials(authorization)
    except HTTPException:
        count_credential_rejection("tenant", request)
        raise
    if _is_admin_key(credentials):
        count_credential_rejection("tenant", request)
        audit(
            "admin_key_tenant_route_rejected",
            method="tenant",
            detail="administrator key carries no tenant identity",
        )
        raise HTTPException(
            status_code=403,
            detail=(
                "Administrator key cannot act as a tenant key. "
                "Tenant API routes are authenticated by a tenant API key only."
            ),
        )
    credential_hash = api_key_hash(credentials)
    tenant = (
        db.query(Tenant)
        .filter(Tenant.api_key == credential_hash, Tenant.status == "active")
        .first()
    )
    if tenant is None:
        count_credential_rejection("tenant", request)
        raise HTTPException(status_code=401, detail="Invalid API key")
    if x_tenant_id and x_tenant_id != tenant.id:
        raise HTTPException(status_code=403, detail="X-Tenant-Id does not match this API key")
    return tenant
