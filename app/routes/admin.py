import math
import secrets
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Agent, FileAsset, MemoryEntry, MemorySession, Task, Tenant
from app.observability import audit
from app.opencode import (
    OpenCodeError,
    session_directory_for,
    opencode_runtime_health,
    opencode_workspace_report,
    session_id_for,
)
from app.schemas import (
    AgentCodingRuntimeUpdate,
    TenantCreate,
    TenantOut,
    TenantUpdate,
)
from app.security import api_key_hash
from app.throttle import count_credential_rejection, reject_credential_attempts

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def require_admin(request: Request, authorization: str | None) -> None:
    reject_credential_attempts("admin", request)
    scheme, _, credentials = (authorization or "").partition(" ")
    expected = settings.admin_api_key or ""
    if scheme.lower() != "bearer" or not credentials.strip():
        count_credential_rejection("admin", request)
        raise HTTPException(status_code=401, detail="Admin API key required")
    if not expected or not secrets.compare_digest(
        credentials.strip().encode("utf-8"), expected.encode("utf-8")
    ):
        count_credential_rejection("admin", request)
        audit("admin_auth_denied")
        raise HTTPException(status_code=401, detail="Admin API key required")


@router.post("/tenants", response_model=TenantOut, status_code=201)
def create_tenant(request: Request, payload: TenantCreate, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    key_hash = api_key_hash(payload.api_key)
    if db.query(Tenant).filter(Tenant.api_key == key_hash).first():
        raise HTTPException(status_code=409, detail="API key already exists")
    tenant_data = payload.model_dump()
    tenant_data["api_key"] = key_hash
    tenant = Tenant(**tenant_data)
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    audit(
        "tenant_created",
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        concurrency_limit=tenant.concurrency_limit,
    )
    return {
        "id": tenant.id,
        "name": tenant.name,
        "api_key": payload.api_key,
        "status": tenant.status,
        "concurrency_limit": tenant.concurrency_limit,
    }


@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(request: Request, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
    tenants = db.query(Tenant).order_by(Tenant.created_at.desc(), Tenant.id.desc()).all()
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


@router.patch("/tenants/{tenant_id}", response_model=TenantOut)
def update_tenant(
    request: Request,
    tenant_id: str,
    payload: TenantUpdate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="At least one field must be provided")
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).with_for_update().first()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    for field, value in changes.items():
        setattr(tenant, field, value)
    db.commit()
    db.refresh(tenant)
    audit(
        "tenant_updated",
        tenant_id=tenant.id,
        changed_fields=sorted(changes),
        status=tenant.status,
        concurrency_limit=tenant.concurrency_limit,
    )
    return {
        "id": tenant.id,
        "name": tenant.name,
        "api_key": f"sha256:{tenant.api_key[:8]}...",
        "status": tenant.status,
        "concurrency_limit": tenant.concurrency_limit,
    }


@router.delete("/tenants/{tenant_id}", status_code=204)
def delete_tenant(
    request: Request,
    tenant_id: str,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).with_for_update().first()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    dependents = {
        "agents": db.query(func.count(Agent.id)).filter(Agent.tenant_id == tenant_id).scalar() or 0,
        "tasks": db.query(func.count(Task.id)).filter(Task.tenant_id == tenant_id).scalar() or 0,
        "files": db.query(func.count(FileAsset.id)).filter(FileAsset.tenant_id == tenant_id).scalar() or 0,
        "memory_entries": db.query(func.count(MemoryEntry.id)).filter(MemoryEntry.tenant_id == tenant_id).scalar() or 0,
        "memory_sessions": db.query(func.count(MemorySession.id)).filter(MemorySession.tenant_id == tenant_id).scalar() or 0,
    }
    blocking = {name: count for name, count in dependents.items() if count}
    if blocking:
        raise HTTPException(
            status_code=409,
            detail=(
                "Tenant still owns records; delete them first or suspend the tenant instead. "
                + ", ".join(f"{name}={count}" for name, count in sorted(blocking.items()))
            ),
        )
    db.delete(tenant)
    db.commit()
    audit("tenant_deleted", tenant_id=tenant_id)


@router.get("/overview")
def overview(request: Request, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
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
def list_admin_agents(request: Request, db: Session = Depends(get_db), authorization: str | None = Header(default=None)):
    require_admin(request, authorization)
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


def _workspace_evidence(db: Session, agent: Agent) -> dict:
    """Report every path a coding task can touch so the binding is provable, not assumed."""
    registered = agent.coding_workspace or ""
    root_text = settings.opencode_workspace_root
    try:
        root = Path(root_text).resolve(strict=True)
        host_path = (root / registered).resolve(strict=True)
        host_exists = host_path.is_dir()
    except OSError:
        root = None
        host_path = None
        host_exists = False
    expected_directory = session_directory_for(registered)
    # A coding run without an explicit conversation keys its runtime session on the task row, so
    # the proof has to read back the session the newest coding task actually used; with no coding
    # task yet there is nothing to observe, and the nominal key keeps the "not reported" wording.
    session_source = None
    for row in (
        db.query(Task)
        .filter(Task.agent_id == agent.id)
        .order_by(Task.created_at.desc(), Task.id.desc())
        .limit(20)
        .all()
    ):
        if (row.config_snapshot or {}).get("execution_backend") in ("opencode", "hybrid"):
            session_source = str(row.input.get("session_id") or row.id)
            break
    session_id = session_id_for(agent.tenant_id, agent.id, session_source or "default")
    evidence: dict = {
        "registered_workspace": registered or None,
        "workspace_root_configured": root_text,
        "workspace_root_absolute": str(root) if root else None,
        "host_workspace_path": str(host_path) if host_path else None,
        "host_workspace_exists": host_exists,
        "opencode_workspace_mount": settings.opencode_workspace_mount,
        "session_id": session_id,
        "expected_session_directory": expected_directory,
        "observed_session_directory": None,
        "observed_server_directory": None,
        "consistency": "unverified",
        "consistency_detail": "OpenCode has not reported this session yet",
    }
    if not agent.opencode_base_url:
        evidence["consistency_detail"] = "No OpenCode runtime bound to this Agent"
        return evidence
    try:
        report = opencode_workspace_report(agent.opencode_base_url, session_id)
    except OpenCodeError as exc:
        evidence["consistency_detail"] = str(exc)[:300]
        return evidence
    evidence["observed_session_directory"] = report.get("session_directory")
    evidence["observed_server_directory"] = report.get("server_directory")
    evidence["project_id"] = report.get("session_project")
    if report.get("session_directory"):
        if report["session_directory"] == expected_directory:
            evidence["consistency"] = "consistent"
            evidence["consistency_detail"] = (
                "OpenCode resolves this session to the directory Hermes requests"
            )
        else:
            evidence["consistency"] = "mismatch"
            evidence["consistency_detail"] = (
                f"OpenCode uses {report['session_directory']} while Hermes requests "
                f"{expected_directory}"
            )
    elif report.get("server_directory"):
        evidence["consistency_detail"] = (
            "OpenCode server root reports "
            f"{report['server_directory']}; no session has been created for this Agent yet"
        )
    return evidence


@router.get("/agents/{agent_id}/coding-runtime")
def get_agent_coding_runtime(
    request: Request,
    agent_id: str,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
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
            "workspace_evidence": _workspace_evidence(db, agent),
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
        "workspace_evidence": _workspace_evidence(db, agent),
    }


@router.patch("/agents/{agent_id}/coding-runtime")
def configure_agent_coding_runtime(
    request: Request,
    agent_id: str,
    payload: AgentCodingRuntimeUpdate,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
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
    audit(
        "coding_runtime_bound",
        agent_id=agent.id,
        tenant_id=agent.tenant_id,
        workspace_path=workspace_path,
        opencode_url=base_url,
    )
    return {
        "agent_id": agent.id,
        "workspace_path": agent.coding_workspace,
        "opencode_url": agent.opencode_base_url,
        "coding_enabled": True,
    }


@router.delete("/agents/{agent_id}/coding-runtime", status_code=204)
def remove_agent_coding_runtime(
    request: Request,
    agent_id: str,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    agent = db.query(Agent).filter(Agent.id == agent_id).with_for_update().first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    previous_workspace = agent.coding_workspace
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
    audit(
        "coding_runtime_unbound",
        agent_id=agent.id,
        tenant_id=agent.tenant_id,
        previous_workspace=previous_workspace,
    )
