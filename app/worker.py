import logging

from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded
from celery.signals import after_setup_logger, after_setup_task_logger

from app.config import settings
from app.observability import audit, configure_logging

logger = logging.getLogger(__name__)


@after_setup_logger.connect
@after_setup_task_logger.connect
def _apply_log_format(**_kwargs) -> None:
    """Celery installs its colour-coded root handler after import; hand the format back."""
    configure_logging(settings.log_format, settings.log_level)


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


@celery_app.task(
    name="tasks.execute",
    bind=True,
    max_retries=max(0, settings.task_max_attempts - 1),
)
def execute_task_by_id(self, task_id: str) -> None:
    from app.database import SessionLocal
    from app.execution import execute_task
    from app.models import Agent, Task, utcnow
    from app.webhooks import deliver_webhook

    def terminate(db, task, status: str, error: str | None = None) -> None:
        if task.status != status:
            task.status = status
            task.error = error
            task.completed_at = utcnow()
            db.commit()
        if task.webhook_url:
            deliver_webhook(
                task.webhook_url,
                {
                    "task_id": task.id,
                    "status": task.status,
                    "result": task.result,
                    "error": task.error,
                },
                task.webhook_secret,
                resolve=True,
            )

    attempts = settings.task_max_attempts
    db = SessionLocal()
    try:
        task = db.query(Task).filter(Task.id == task_id).first()
        if task is None:
            return
        if task.status == "cancelled":
            return
        agent = db.query(Agent).filter(Agent.id == task.agent_id).first()
        if agent is None:
            terminate(db, task, "failed", "Agent not found")
            return
        try:
            succeeded = execute_task(
                db,
                task,
                agent,
                re_raise=True,
                attempt=self.request.retries + 1,
                terminal=self.request.retries + 1 >= attempts,
            )
            if succeeded:
                db.refresh(task)
                if task.webhook_url:
                    deliver_webhook(task.webhook_url, {
                        "task_id": task.id,
                        "status": task.status,
                        "result": task.result,
                    }, task.webhook_secret, resolve=True)
        except SoftTimeLimitExceeded:
            db.refresh(task)
            if task.status == "cancelled":
                return
            logger.error(
                "Task hit the Celery soft time limit; not retrying",
                extra={
                    "task_id": task.id,
                    "tenant_id": task.tenant_id,
                    "agent_id": task.agent_id,
                    "attempt": self.request.retries + 1,
                    "soft_time_limit_seconds": settings.task_max_runtime_seconds,
                },
            )
            audit(
                "task_timed_out",
                task_id=task.id,
                tenant_id=task.tenant_id,
                agent_id=task.agent_id,
                attempt=self.request.retries + 1,
                soft_time_limit_seconds=settings.task_max_runtime_seconds,
            )
            terminate(
                db,
                task,
                "timed_out",
                f"Task exceeded the {settings.task_max_runtime_seconds}s soft time limit",
            )
            return
        except Exception as exc:
            db.refresh(task)
            if task.status == "cancelled":
                return
            if self.request.retries + 1 < attempts:
                logger.warning(
                    "Task attempt failed; scheduling retry",
                    extra={
                        "task_id": task.id,
                        "tenant_id": task.tenant_id,
                        "agent_id": task.agent_id,
                        "attempt": self.request.retries + 1,
                        "max_attempts": attempts,
                    },
                )
                raise self.retry(
                    exc=exc,
                    countdown=settings.task_retry_backoff_seconds * (2 ** self.request.retries),
                )
            terminate(db, task, "failed", str(exc))
    finally:
        db.close()
