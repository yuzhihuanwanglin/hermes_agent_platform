from datetime import datetime
import logging

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.memory import (
    build_memory_context,
    extract_long_term_memories,
    save_conversation,
)
from app.models import Agent, Task
from app.opencode import opencode_completion
from app.providers import ModelProviderError, chat_completion

logger = logging.getLogger(__name__)


def execute_task(db: Session, task: Task, agent: Agent, re_raise: bool = False) -> bool:
    db.refresh(task)
    if task.status == "cancelled":
        return False
    task.status = "running"
    task.started_at = datetime.utcnow()
    task.progress = 10
    db.commit()

    try:
        prompt = str(task.input.get("prompt") or task.input.get("message") or "")
        backend = task.config_snapshot.get("execution_backend", "hermes")
        memory_session_id = None
        if backend == "opencode":
            base_url = task.config_snapshot.get("opencode_base_url")
            if not base_url:
                raise ValueError("OpenCode runtime is not configured for this task")
            if (
                base_url != agent.opencode_base_url
                or task.config_snapshot.get("coding_workspace") != agent.coding_workspace
            ):
                raise ValueError("OpenCode runtime configuration changed after the task was queued")
            result = opencode_completion(
                tenant_id=task.tenant_id,
                agent_id=agent.id,
                external_session_id=str(task.input.get("session_id") or "default"),
                task_id=task.id,
                prompt=prompt,
                opencode_base_url=base_url,
            )
        elif backend == "hermes":
            memory_session_id, context = build_memory_context(
                db=db,
                tenant_id=task.tenant_id,
                agent_id=agent.id,
                memory_mode=agent.memory_mode,
                session_id=str(task.input.get("session_id") or "") or None,
                query=prompt,
            )
            result = chat_completion(
                model=agent.model,
                prompt=prompt,
                system_prompt=agent.system_prompt,
                parameters=agent.model_parameters,
                context=context,
            )
        else:
            raise ValueError(f"Unknown task execution backend: {backend}")
        task.progress = 100
        task.status = "succeeded"
        task.result = {
            "output": result["output"],
            "model": result["model"],
            "usage": result["usage"],
            "provider": result["provider"],
            "execution_backend": backend,
            "memory_mode": agent.memory_mode,
        }
        task.completed_at = datetime.utcnow()
    except Exception as exc:
        task.status = "failed"
        task.error = str(exc)
        task.completed_at = datetime.utcnow()
        db.commit()
        if re_raise:
            raise
    else:
        backend = task.config_snapshot.get("execution_backend", "hermes")
        if backend == "hermes" and agent.memory_mode != "none":
            save_conversation(
                db=db,
                tenant_id=task.tenant_id,
                agent_id=agent.id,
                memory_session_id=memory_session_id,
                prompt=prompt,
                output=result["output"],
                memory_mode=agent.memory_mode,
                model=agent.model,
            )
            if agent.memory_mode == "long_term":
                try:
                    extract_long_term_memories(
                        db, task.tenant_id, agent.id, agent.model, prompt, result["output"]
                    )
                except (ModelProviderError, ValueError):
                    logger.exception("Could not extract long-term memories for task %s", task.id)
        db.commit()
        return True
    return False


def execute_task_by_id(task_id: str) -> None:
    db = SessionLocal()
    try:
        task = db.query(Task).filter(Task.id == task_id).first()
        if task is None:
            return
        agent = db.query(Agent).filter(Agent.id == task.agent_id).first()
        if agent is None:
            task.status = "failed"
            task.error = "Agent not found"
            task.completed_at = datetime.utcnow()
            db.commit()
            return
        execute_task(db, task, agent)
    finally:
        db.close()
