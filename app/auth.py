from fastapi import Header, HTTPException
from sqlalchemy.orm import Session
from app.security import api_key_hash
from app.config import settings
from app.models import Tenant


def get_tenant(db: Session, authorization: str = Header(..., alias="Authorization")) -> Tenant:
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() != "bearer" or not credentials:
        raise HTTPException(status_code=401, detail="Bearer API key required")
    if credentials == settings.admin_api_key:
        tenant = db.query(Tenant).filter(Tenant.status == "active").first()
        if tenant:
            return tenant
    credential_hash = api_key_hash(credentials)
    tenant = db.query(Tenant).filter(Tenant.api_key == credential_hash, Tenant.status == "active").first()
    if tenant is None:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return tenant
