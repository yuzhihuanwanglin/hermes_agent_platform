from datetime import datetime
import logging

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.database import get_db
from app.execution import execute_task
from app.memory import (
    build_memory_context,
    extract_long_term_memories,
    save_conversation,
)
from app.models import Agent, Task
from app.providers import ModelProviderError, chat_completion_stream
from app.schemas import TaskCreate, TaskOut
from app.worker import execute_task_by_id
from app.webhooks import validate_webhook_url

router = APIRouter(prefix="/v1/tasks", tags=["tasks"])
logger = logging.getLogger(__name__)


@router.post("/stream")
async def stream_task(
    payload: TaskCreate,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
):
    tenant = get_tenant(db, authorization)
    agent = db.query(Agent).filter(
        Agent.id == payload.agent_id,
        Agent.tenant_id == tenant.id,
        Agent.enabled.is_(True),
    ).first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Enabled Agent not found")
    prompt = str(payload.input.get("prompt") or payload.input.get("message") or "")
    memory_session_id, memory_context = build_memory_context(
        db=db,
        tenant_id=tenant.id,
        agent_id=agent.id,
        memory_mode=agent.memory_mode,
        session_id=payload.session_id,
        query=prompt,
    )
    output_chunks = []

    async def event_stream():
        async for chunk in chat_completion_stream(
            model=agent.model,
            prompt=prompt,
            system_prompt=agent.system_prompt,
            parameters=agent.model_parameters,
            context=memory_context,
        ):
            output_chunks.append(chunk)
            yield f"data: {chunk}\n\n"
        yield "data: [DONE]\n\n"
        save_conversation(
            db=db,
            tenant_id=tenant.id,
            agent_id=agent.id,
            memory_session_id=memory_session_id,
            prompt=prompt,
            output="".join(output_chunks),
            memory_mode=agent.memory_mode,
            model=agent.model,
        )
        if agent.memory_mode == "long_term":
            try:
                extract_long_term_memories(
                    db,
                    tenant.id,
                    agent.id,
                    agent.model,
                    prompt,
                    "".join(output_chunks),
                )
            except (ModelProviderError, ValueError):
                logger.exception("Could not extract long-term memories for agent %s", agent.id)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("", response_model=TaskOut, status_code=202)
def create_task(
    payload: TaskCreate,
    db: Session = Depends(get_db),
    authorization: str = Header(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    tenant = get_tenant(db, authorization)
    if payload.webhook_url and not validate_webhook_url(payload.webhook_url):
        raise HTTPException(status_code=400, detail="Invalid or unsafe Webhook URL")
    running = db.query(Task).filter(
        Task.tenant_id == tenant.id,
        Task.status.in_(("queued", "running")),
    ).count()
    if running >= tenant.concurrency_limit:
        raise HTTPException(status_code=429, detail="Tenant concurrency limit exceeded")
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
        webhook_url=payload.webhook_url,
        webhook_secret=payload.webhook_secret,
        input={
            **payload.input,
            "file_ids": payload.file_ids,
            "session_id": payload.session_id,
        },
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
        celery_priority = max(0, min(9, (100 - payload.priority) // 10))
        execute_task_by_id.apply_async(
            args=(task.id,),
            task_id=task.id,
            priority=celery_priority,
        )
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
