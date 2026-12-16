from celery import Celery

from app.config import settings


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
)


@celery_app.task(name="tasks.execute", bind=True, max_retries=3)
def execute_task_by_id(self, task_id: str) -> None:
    from app.database import SessionLocal
    from app.execution import execute_task
    from app.models import Agent, Task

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
            db.commit()
            return
        execute_task(db, task, agent)
    finally:
        db.close()
