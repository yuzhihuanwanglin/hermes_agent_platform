import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.observability import configure_logging, counter_lines, observe_request, render_prometheus
from app.marketplace import usage_counter_series
from app.models import Agent, Task, TaskStatus, Tenant
from app.routes import admin, agents, files, marketplace, memory, models, providers, tasks, tools
from app.routes.admin import require_admin

configure_logging(settings.log_format, settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # uvicorn configures its logging after importing this module, so re-apply here.
    configure_logging(settings.log_format, settings.log_level)
    logger.info(
        "Hermes API started",
        extra={
            "version": settings.app_name,
            "cors_origins": app.state.cors_origins,
            "admin_key_configured": bool(settings.admin_api_key and settings.admin_api_key != "change-me"),
        },
    )
    yield


class MetricsMiddleware:
    """Pure ASGI middleware so SSE streaming responses stay unbuffered."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status_code = 500

        async def wrapped_send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        started = time.perf_counter()
        try:
            await self.app(scope, receive, wrapped_send)
        finally:
            observe_request(
                scope.get("method", "GET"),
                scope.get("path", "/"),
                status_code,
                time.perf_counter() - started,
            )


app = FastAPI(title=settings.app_name, lifespan=lifespan)
cors_origins = [origin.strip() for origin in settings.cors_allowed_origins.split(",") if origin.strip()]
app.state.cors_origins = cors_origins
if not cors_origins:
    logger.warning(
        "CORS_ALLOWED_ORIGINS is empty; browser clients will be rejected",
        extra={"configured": settings.cors_allowed_origins},
    )
app.add_middleware(MetricsMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Tenant-Id"],
)

app.include_router(models.router)
app.include_router(agents.router)
app.include_router(providers.router)
app.include_router(marketplace.admin_router)
app.include_router(marketplace.admin_marketplace_router)
app.include_router(marketplace.public_router)
app.include_router(tasks.router)
app.include_router(admin.router)
app.include_router(tools.router)
app.include_router(files.router)
app.include_router(memory.router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics")
def metrics(
    request: Request,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
):
    require_admin(request, authorization)
    body = render_prometheus()
    status_counts = dict(
        db.query(Task.status, func.count(Task.id)).group_by(Task.status).all()
    )
    usage = usage_counter_series(db)
    lines = [
        "# TYPE hermes_tasks gauge",
        *(
            f'hermes_tasks{{status="{status.value}"}} {status_counts.get(status.value, 0)}'
            for status in TaskStatus
        ),
        f'hermes_tasks{{status="total"}} {sum(status_counts.values())}',
        "# TYPE hermes_tenants gauge",
        f"hermes_tenants {db.query(func.count(Tenant.id)).scalar() or 0}",
        "# TYPE hermes_agents gauge",
        f"hermes_agents {db.query(func.count(Agent.id)).scalar() or 0}",
        "# TYPE hermes_coding_agents gauge",
        f"hermes_coding_agents {db.query(func.count(Agent.id)).filter(Agent.opencode_base_url.is_not(None)).scalar() or 0}",
        *counter_lines("hermes_usage_tokens_total", [(labels, tokens) for labels, tokens, _ in usage]),
        *counter_lines(
            "hermes_usage_cost_minor_units_total", [(labels, cost) for labels, _, cost in usage]
        ),
    ]
    return Response(
        content="\n".join(lines) + "\n" + body,
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
