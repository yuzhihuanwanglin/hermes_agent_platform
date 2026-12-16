import math
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Agent, Task, Tenant
from app.opencode import OpenCodeError, opencode_runtime_health
from app.schemas import AgentCodingRuntimeUpdate, TenantCreate, TenantOut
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
    active_by_agent = dict(
        db.query(Task.agent_id, func.count(Task.id))
        .filter(Task.status.in_(("queued", "running")))
        .group_by(Task.agent_id)
        .all()
    )
    threshold = max(1, math.ceil(settings.opencode_runtime_concurrency_limit * 0.8))
    capacity_alerts = []
    for agent in db.query(Agent).filter(
        Agent.coding_workspace.is_not(None),
        Agent.opencode_base_url.is_not(None),
    ):
        active = active_by_agent.get(agent.id, 0)
        if active >= threshold:
            capacity_alerts.append({
                "agent_id": agent.id,
                "agent_name": agent.name,
                "active_tasks": active,
                "limit": settings.opencode_runtime_concurrency_limit,
                "severity": (
                    "critical"
                    if active >= settings.opencode_runtime_concurrency_limit
                    else "warning"
                ),
            })
    return {
        "tenant_count": db.query(func.count(Tenant.id)).scalar() or 0,
        "agent_count": db.query(func.count(Agent.id)).scalar() or 0,
        "running_tasks": db.query(func.count(Task.id)).filter(Task.status == "running").scalar() or 0,
        "queued_tasks": db.query(func.count(Task.id)).filter(Task.status == "queued").scalar() or 0,
        "capacity_alerts": capacity_alerts,
    }


@router.get("/agents")
def list_admin_agents(db: Session = Depends(get_db), authorization: str = Header(...)):
    require_admin(authorization)
    agents = db.query(Agent).order_by(Agent.name, Agent.id).all()
    return [
        {
            "id": agent.id,
            "name": agent.name,
            "tenant_id": agent.tenant_id,
            "coding_enabled": bool(agent.coding_workspace and agent.opencode_base_url),
            "workspace_path": agent.coding_workspace,
            "opencode_url": agent.opencode_base_url,
        }
        for agent in agents
    ]


@router.get("/agents/{agent_id}/coding-runtime")
def get_agent_coding_runtime(
    agent_id: str,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    require_admin(authorization)
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if not agent.coding_workspace or not agent.opencode_base_url:
        return {
            "agent_id": agent.id,
            "coding_enabled": False,
            "workspace_path": agent.coding_workspace,
            "opencode_url": agent.opencode_base_url,
            "status": "unconfigured",
            "detail": None,
        }
    try:
        opencode_runtime_health(agent.opencode_base_url)
    except OpenCodeError as exc:
        status = "unavailable"
        detail = str(exc)
    else:
        status = "healthy"
        detail = None
    return {
        "agent_id": agent.id,
        "coding_enabled": True,
        "workspace_path": agent.coding_workspace,
        "opencode_url": agent.opencode_base_url,
        "status": status,
        "detail": detail,
    }


@router.patch("/agents/{agent_id}/coding-runtime")
def configure_agent_coding_runtime(
    agent_id: str,
    payload: AgentCodingRuntimeUpdate,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    require_admin(authorization)
    if not settings.opencode_password:
        raise HTTPException(status_code=503, detail="OPENCODE_PASSWORD is not configured")

    relative = PurePosixPath(payload.workspace_path)
    if (
        relative.is_absolute()
        or "\\" in payload.workspace_path
        or ".." in relative.parts
        or not payload.workspace_path.strip()
    ):
        raise HTTPException(status_code=400, detail="workspace_path must be a relative path")
    try:
        workspace_root = Path(settings.opencode_workspace_root).resolve(strict=True)
        workspace = (workspace_root / relative).resolve(strict=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail="Workspace path does not exist") from exc
    if not workspace.is_dir() or not workspace.is_relative_to(workspace_root) or workspace == workspace_root:
        raise HTTPException(status_code=400, detail="Workspace must be a child directory within OPENCODE_WORKSPACE_ROOT")

    parsed = urlsplit(payload.opencode_url)
    try:
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid OpenCode runtime port") from exc
    allowed_hosts = {
        host.strip().lower()
        for host in settings.opencode_runtime_hosts.split(",")
        if host.strip()
    }
    if (
        parsed.scheme != "http"
        or not parsed.hostname
        or parsed.hostname.lower() not in allowed_hosts
        or (port is not None and not 1 <= port <= 65535)
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(status_code=400, detail="opencode_url must use an allowed internal runtime host")
    base_url = f"http://{parsed.netloc}"

    agent = db.query(Agent).filter(Agent.id == agent_id).with_for_update().first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    workspace_path = workspace.relative_to(workspace_root).as_posix()
    if (agent.coding_workspace, agent.opencode_base_url) != (workspace_path, base_url):
        active_tasks = db.query(Task.id).filter(
            Task.agent_id == agent.id,
            Task.status.in_(("queued", "running")),
        ).first()
        if active_tasks:
            raise HTTPException(
                status_code=409,
                detail="Cannot change the OpenCode runtime while the Agent has active tasks",
            )
    duplicate = db.query(Agent.id).filter(
        Agent.opencode_base_url == base_url,
        Agent.id != agent.id,
    ).first()
    if duplicate:
        raise HTTPException(status_code=409, detail="This OpenCode runtime is already assigned to another Agent")
    agent.coding_workspace = workspace_path
    agent.opencode_base_url = base_url
    db.commit()
    return {
        "agent_id": agent.id,
        "workspace_path": agent.coding_workspace,
        "opencode_url": agent.opencode_base_url,
        "coding_enabled": True,
    }


@router.delete("/agents/{agent_id}/coding-runtime", status_code=204)
def remove_agent_coding_runtime(
    agent_id: str,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    require_admin(authorization)
    agent = db.query(Agent).filter(Agent.id == agent_id).with_for_update().first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if agent.coding_workspace or agent.opencode_base_url:
        active_tasks = db.query(Task.id).filter(
            Task.agent_id == agent.id,
            Task.status.in_(("queued", "running")),
        ).first()
        if active_tasks:
            raise HTTPException(
                status_code=409,
                detail="Cannot remove the OpenCode runtime while the Agent has active tasks",
            )
    agent.coding_workspace = None
    agent.opencode_base_url = None
    db.commit()
