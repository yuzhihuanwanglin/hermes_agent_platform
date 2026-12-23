import logging

from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded
from celery.signals import after_setup_logger, after_setup_task_logger

from app.config import settings
from app.marketplace import OPEN_CALL_STATUSES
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
    from app.opencode import OpenCodeTurnTimeout
    from app.providers import SPEND_UNKNOWN, ModelProviderError
    from app.redact import public_error_text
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
            if task.status == "failed" and self.request.retries + 1 >= attempts:
                # The last attempt: execute_task already wrote and committed the failed row before
                # re-raising, so the suppression below is the only branch left and the notification
                # would never fire. terminate() skips the status write for an already-settled row
                # and still delivers the Webhook, which is what the documented promise -- terminal
                # delivery once attempts are exhausted -- needs on the real failure path.
                logger.warning(
                    "Final task attempt settled the row as failed before raising; delivering the "
                    "notification without re-writing status",
                    extra={
                        "task_id": task.id,
                        "tenant_id": task.tenant_id,
                        "agent_id": task.agent_id,
                        "attempt": self.request.retries + 1,
                        "max_attempts": attempts,
                    },
                )
                terminate(db, task, "failed", task.error)
                return
            if task.status not in OPEN_CALL_STATUSES:
                # The row already carries a terminal answer, so re-running the task would dial a
                # vendor a second time for a result that is already published and already booked.
                logger.warning(
                    "Task failed after it was already settled; not retrying",
                    extra={
                        "task_id": task.id,
                        "tenant_id": task.tenant_id,
                        "agent_id": task.agent_id,
                        "task_status": task.status,
                        "attempt": self.request.retries + 1,
                    },
                )
                audit(
                    "task_retry_suppressed_after_terminal_state",
                    task_id=task.id,
                    tenant_id=task.tenant_id,
                    agent_id=task.agent_id,
                    task_status=task.status,
                    detail=str(exc)[:500],
                )
                return
            if isinstance(exc, OpenCodeTurnTimeout):
                # The turn budget elapsed with the runtime turn still open, so the vendor may already
                # have been billed and tools may already have run. Absence of a first token proves
                # nothing about the vendor having processed the request, so no automatic retry here.
                logger.warning(
                    "Task attempt hit the OpenCode turn budget; not retrying",
                    extra={
                        "task_id": task.id,
                        "tenant_id": task.tenant_id,
                        "agent_id": task.agent_id,
                        "attempt": self.request.retries + 1,
                        "max_attempts": attempts,
                        "turn_budget_seconds": settings.opencode_turn_timeout_seconds,
                    },
                )
                audit(
                    "task_retry_suppressed_turn_timeout",
                    task_id=task.id,
                    tenant_id=task.tenant_id,
                    agent_id=task.agent_id,
                    attempt=self.request.retries + 1,
                    turn_budget_seconds=settings.opencode_turn_timeout_seconds,
                    detail=str(exc)[:500],
                )
                terminate(db, task, "timed_out", public_error_text(exc))
                return
            if isinstance(exc, ModelProviderError) and exc.spend == SPEND_UNKNOWN:
                # The request left this process and its outcome is unknown, so a further attempt
                # could dial a second vendor for a call the first one may already have billed. The
                # row settles as failed and the attempt chain names the vendor to reconcile against.
                logger.warning(
                    "Task attempt ended with an unknown spend; not retrying",
                    extra={
                        "task_id": task.id,
                        "tenant_id": task.tenant_id,
                        "agent_id": task.agent_id,
                        "attempt": self.request.retries + 1,
                        "max_attempts": attempts,
                    },
                )
                audit(
                    "task_retry_suppressed_unknown_spend",
                    task_id=task.id,
                    tenant_id=task.tenant_id,
                    agent_id=task.agent_id,
                    attempt=self.request.retries + 1,
                    detail=str(exc)[:500],
                )
                terminate(db, task, "failed", public_error_text(exc))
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
            terminate(db, task, "failed", public_error_text(exc))
    finally:
        db.close()
