from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Agent, Task, Tenant
from app.schemas import TenantCreate, TenantOut
from app.security import api_key_hash

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def require_admin(authorization: str) -> None:
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() != "bearer" or credentials != settings.admin_api_key:
        raise HTTPException(status_code=401, detail="Admin API key required")


@router.post("/tenants", response_model=TenantOut, status_code=201)
def create_tenant(payload: TenantCreate, db: Session = Depends(get_db), authorization: str = Header(...)):
    require_admin(authorization)
    key_hash = api_key_hash(payload.api_key)
    if db.query(Tenant).filter(Tenant.api_key == key_hash).first():
        raise HTTPException(status_code=409, detail="API key already exists")
    tenant_data = payload.model_dump()
    tenant_data["api_key"] = key_hash
    tenant = Tenant(**tenant_data)
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    return {
        "id": tenant.id,
        "name": tenant.name,
        "api_key": payload.api_key,
        "status": tenant.status,
        "concurrency_limit": tenant.concurrency_limit,
    }


@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(db: Session = Depends(get_db), authorization: str = Header(...)):
    require_admin(authorization)
    tenants = db.query(Tenant).all()
    return [
        {
            "id": tenant.id,
            "name": tenant.name,
            "api_key": f"sha256:{tenant.api_key[:8]}...",
            "status": tenant.status,
            "concurrency_limit": tenant.concurrency_limit,
        }
        for tenant in tenants
    ]


@router.get("/overview")
def overview(db: Session = Depends(get_db), authorization: str = Header(...)):
    require_admin(authorization)
    return {
        "tenant_count": db.query(func.count(Tenant.id)).scalar() or 0,
        "agent_count": db.query(func.count(Agent.id)).scalar() or 0,
        "running_tasks": db.query(func.count(Task.id)).filter(Task.status == "running").scalar() or 0,
        "queued_tasks": db.query(func.count(Task.id)).filter(Task.status == "queued").scalar() or 0,
    }
