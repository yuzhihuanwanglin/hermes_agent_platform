from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.database import get_db
from app.execution import execute_task, execute_task_by_id
from app.models import Agent, Task
from app.schemas import TaskCreate, TaskOut

router = APIRouter(prefix="/v1/tasks", tags=["tasks"])


@router.post("", response_model=TaskOut, status_code=202)
def create_task(
    payload: TaskCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    tenant = get_tenant(db, authorization)
    if idempotency_key:
        existing = db.query(Task).filter(Task.tenant_id == tenant.id, Task.idempotency_key == idempotency_key).first()
        if existing:
            return existing

    agent = db.query(Agent).filter(Agent.id == payload.agent_id, Agent.tenant_id == tenant.id, Agent.enabled.is_(True)).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Enabled Agent not found")

    task = Task(
        tenant_id=tenant.id,
        agent_id=agent.id,
        idempotency_key=idempotency_key,
        mode=payload.mode,
        priority=payload.priority,
        input=payload.input,
        config_snapshot={
            "model": agent.model,
            "model_parameters": agent.model_parameters,
            "tools": agent.tools,
            "memory_mode": agent.memory_mode,
        },
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    if payload.mode == "async":
        background.add_task(execute_task_by_id, task.id)
        return task

    execute_task(db, task, agent)
    return task


@router.get("", response_model=list[TaskOut])
def list_tasks(db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    return db.query(Task).filter(Task.tenant_id == tenant.id).order_by(Task.created_at.desc()).all()


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: str, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    task = db.query(Task).filter(Task.id == task_id, Task.tenant_id == tenant.id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.post("/{task_id}/cancel", response_model=TaskOut)
def cancel_task(task_id: str, db: Session = Depends(get_db), authorization: str = Header(...)):
    tenant = get_tenant(db, authorization)
    task = db.query(Task).filter(Task.id == task_id, Task.tenant_id == tenant.id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status in ("queued", "running"):
        task.status = "cancelled"
        task.completed_at = datetime.utcnow()
        db.commit()
        db.refresh(task)
    return task
