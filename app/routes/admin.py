from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Agent, Task, Tenant
from app.schemas import TenantCreate, TenantOut

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def require_admin(authorization: str) -> None:
    scheme, _, credentials = authorization.partition(" ")
    if scheme.lower() != "bearer" or credentials != settings.admin_api_key:
        raise HTTPException(status_code=401, detail="Admin API key required")


@router.post("/tenants", response_model=TenantOut, status_code=201)
def create_tenant(payload: TenantCreate, db: Session = Depends(get_db), authorization: str = Header(...)):
    require_admin(authorization)
    if db.query(Tenant).filter(Tenant.api_key == payload.api_key).first():
        raise HTTPException(status_code=409, detail="API key already exists")
    tenant = Tenant(**payload.model_dump())
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    return tenant


@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(db: Session = Depends(get_db), authorization: str = Header(...)):
    require_admin(authorization)
    return db.query(Tenant).all()


@router.get("/overview")
def overview(db: Session = Depends(get_db), authorization: str = Header(...)):
    require_admin(authorization)
    return {
        "tenant_count": db.query(func.count(Tenant.id)).scalar() or 0,
        "agent_count": db.query(func.count(Agent.id)).scalar() or 0,
        "running_tasks": db.query(func.count(Task.id)).filter(Task.status == "running").scalar() or 0,
        "queued_tasks": db.query(func.count(Task.id)).filter(Task.status == "queued").scalar() or 0,
    }
