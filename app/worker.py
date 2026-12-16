from datetime import datetime
import logging

from celery import Celery

from app.config import settings

logger = logging.getLogger(__name__)


celery_app = Celery(
    "hermes",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend_url,
)
celery_app.conf.update(
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=settings.task_max_runtime_seconds,
    task_time_limit=settings.task_max_runtime_seconds + 30,
)


@celery_app.task(name="tasks.execute", bind=True, max_retries=settings.task_retry_limit)
def execute_task_by_id(self, task_id: str) -> None:
    from app.database import SessionLocal
    from app.execution import execute_task
    from app.models import Agent, Task
    from app.webhooks import deliver_webhook

    db = SessionLocal()
    try:
        task = db.query(Task).filter(Task.id == task_id).first()
        if task is None:
            return
        if task.status == "cancelled":
            return
        agent = db.query(Agent).filter(Agent.id == task.agent_id).first()
        if agent is None:
            task.status = "failed"
            task.error = "Agent not found"
            task.completed_at = datetime.utcnow()
            db.commit()
            if task.webhook_url:
                deliver_webhook(task.webhook_url, {
                    "task_id": task.id,
                    "status": task.status,
                    "error": task.error,
                }, task.webhook_secret)
            return
        try:
            succeeded = execute_task(
                db,
                task,
                agent,
                re_raise=True,
                attempt=self.request.retries + 1,
            )
            if succeeded:
                db.refresh(task)
                if task.webhook_url:
                    deliver_webhook(task.webhook_url, {
                        "task_id": task.id,
                        "status": task.status,
                        "result": task.result,
                    }, task.webhook_secret)
        except Exception as exc:
            db.refresh(task)
            if task.status == "cancelled":
                return
            if self.request.retries < settings.task_retry_limit:
                logger.warning(
                    "Task attempt failed; scheduling retry",
                    extra={
                        "task_id": task.id,
                        "tenant_id": task.tenant_id,
                        "agent_id": task.agent_id,
                        "attempt": self.request.retries + 1,
                        "retry_limit": settings.task_retry_limit,
                    },
                )
                raise self.retry(
                    exc=exc,
                    countdown=settings.task_retry_backoff_seconds * (2 ** self.request.retries),
                )
            task.status = "failed"
            task.error = str(exc)
            task.completed_at = datetime.utcnow()
            db.commit()
            if task.webhook_url:
                deliver_webhook(task.webhook_url, {
                    "task_id": task.id,
                    "status": task.status,
                    "error": task.error,
                }, task.webhook_secret)
    finally:
        db.close()
