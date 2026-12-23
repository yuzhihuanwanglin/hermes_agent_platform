import asyncio

import json
import logging
import math
import time

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_tenant
from app.config import settings
from app.database import SessionLocal, get_db
from app.execution import execute_task
from app.marketplace import (
    ADMISSION_PRODUCT_KEY,
    OPEN_CALL_STATUSES,
    MarketplaceError,
    enforce_call_gate,
    reap_stale_open_calls,
)
from app.memory import (
    build_memory_context,
    extract_long_term_memories,
    save_conversation,
)
from app.model_ref import ModelRefError, model_segments
from app.model_tiers import model_parameters_for_tier, select_model_tier
from app.models import Agent, FileAsset, Task, Tenant, utcnow
from app.observability import audit
from app.opencode import OpenCodeError, opencode_interrupt
from app.providers import (
    PLATFORM_PROVIDER_ID,
    ModelProviderError,
    chat_completion_stream_with_failover,
    known_provider_labels,
    model_attempts,
    provider_snapshot,
    resolve_provider,
)
from app.redact import public_error_text
from app.routing import classify_task, decompose_mixed_request, select_model_route
from app.usage import attempted_vendor_calls, record_usage_event
from app.schemas import TaskCreate, TaskOut
from app.worker import execute_task_by_id
from app.webhooks import validate_webhook_url

router = APIRouter(prefix="/v1/tasks", tags=["tasks"])
logger = logging.getLogger(__name__)


def _gate_headers(exc: MarketplaceError) -> dict[str, str]:
    """Machine-readable companion to the refusal sentence.

    A client cannot act on prose: it needs to know which rule refused, how much of the ceiling is
    left, and when to come back. Only a quota refusal has a window, so the retry headers appear on
    the 429 and the reason header on every refusal.
    """
    verdict = exc.verdict
    headers = {"X-Hermes-Reason": verdict.get("reason") or "marketplace_denied"}
    if verdict.get("quota_policy_id"):
        headers["X-Hermes-Quota-Policy"] = str(verdict["quota_policy_id"])
    window = verdict.get("window") or {}
    if window:
        headers["X-Hermes-Quota-Period"] = str(window.get("period") or "")
        headers["X-Hermes-Window-Start"] = str(window.get("window_start") or "")
        headers["X-Hermes-Window-End"] = str(window.get("window_end") or "")
        reset = _seconds_until(window.get("window_end"))
        if reset is not None:
            headers["Retry-After"] = str(max(1, math.ceil(reset)))
        headers["X-Hermes-Calls-Used"] = str(window.get("requests_counted", 0))
        headers["X-Hermes-Tokens-Used"] = str(window.get("total_tokens", 0))
    return headers


def _seconds_until(moment: object) -> float | None:
    if not isinstance(moment, datetime):
        return None
    now = datetime.now(timezone.utc)
    if moment.tzinfo is None:
        # Window bounds are stored as naive UTC, the same convention ``utcnow`` writes.
        return (moment - now.replace(tzinfo=None)).total_seconds()
    return (moment - now).total_seconds()


def _marketplace_gate(db: Session, tenant: Tenant, provider_id: str, model: str) -> dict:
    """Refuse a call the marketplace has not opened for this tenant, before anything is booked.

    One gate function serves every entry point here; a refusal emits an audit event and nothing
    else, so no task row or ledger row exists for a call that never started.
    """
    try:
        return enforce_call_gate(db, tenant_id=tenant.id, provider_id=provider_id, model_ref=model)
    except MarketplaceError as exc:
        audit(
            "marketplace_call_denied",
            tenant_id=tenant.id,
            provider_id=provider_id,
            model_ref=str(model)[:200],
            status_code=exc.status_code,
            reason=exc.reason,
            detail=exc.detail,
        )
        raise HTTPException(
            status_code=exc.status_code, detail=exc.detail, headers=_gate_headers(exc)
        ) from exc


def _assert_tenant_capacity(db: Session, tenant: Tenant) -> None:
    """Refuse once the tenant already has ``concurrency_limit`` calls open.

    Called with the tenant row locked: counted before the lock, two submissions that arrive in the
    same instant both read the same open set, both pass, and the ceiling is exceeded by however
    many of them happened to overlap.
    """
    running = db.query(Task).filter(
        Task.tenant_id == tenant.id,
        Task.status.in_(OPEN_CALL_STATUSES),
    ).count()
    if running >= tenant.concurrency_limit:
        raise HTTPException(
            status_code=429,
            detail=(
                f"Tenant concurrency limit exceeded: {running} of "
                f"{tenant.concurrency_limit} queued or running task(s); the ceiling is "
                "tenants.concurrency_limit"
            ),
            headers={
                "X-Hermes-Reason": "tenant_concurrency_exceeded",
                "X-Hermes-Concurrency-Limit": str(tenant.concurrency_limit),
                "X-Hermes-Concurrency-Open": str(running),
            },
        )


def _admit_task_call(db: Session, tenant: Tenant, provider_id: str, model: str) -> dict:
    """``_marketplace_gate`` for a call that creates a task row in this same transaction.

    The ceiling is compared against booked rows plus the task rows already in flight, so the read
    and the row that makes this call visible have to be atomic. Locking the tenant row holds the
    reading until the insert commits; a second submission for this tenant then judges itself
    against a window that already contains the first call.

    The stale sweep commits, so it runs above the lock: a commit while the lock is held ends the
    transaction and drops it, and the capacity read and marketplace verdict below would then run
    in a new unlocked transaction against a window a concurrent submission could still move.
    """
    reap_stale_open_calls(db, tenant_id=tenant.id)
    db.query(Tenant).filter(Tenant.id == tenant.id).with_for_update().first()
    _assert_tenant_capacity(db, tenant)
    return _marketplace_gate(db, tenant, provider_id, model)


def _open_stream_call(
    db: Session,
    tenant: Tenant,
    agent: Agent,
    payload: TaskCreate,
    *,
    route: str,
    execution_plan: list[dict[str, str]] | None,
    provider_id: str,
    model: str,
    model_tier: str,
    route_decision: dict | None,
) -> Task:
    """Open the task row a streamed answer runs under, judged and booked in one transaction.

    A stream has no queue and no worker, so without a row of its own the call is invisible to
    every later ceiling read: N concurrent streams all judge themselves against the same booked
    rows and all pass. Locking the tenant, judging the ceiling and inserting the row inside one
    transaction is what the task routes already do, so the streamed answer is metered by that one
    rule rather than by a second rule that only runs after the answer is over.
    """
    # The streamed branch creates its row here, so it is admitted by the same rule as a task
    # submission: tenant lock, ceiling read, marketplace verdict, insert, all in one transaction.
    verdict = _admit_task_call(db, tenant, provider_id, model)
    task = Task(
        tenant_id=tenant.id,
        agent_id=agent.id,
        mode="sync",
        status="running",
        priority=payload.priority,
        input={
            **payload.input,
            "file_ids": payload.file_ids,
            "session_id": payload.session_id,
        },
        config_snapshot={
            "model": model,
            "model_parameters": agent.model_parameters,
            "model_tier": model_tier,
            **provider_snapshot(agent),
            "model_provider": provider_id,
            ADMISSION_PRODUCT_KEY: verdict["product_id"],
            "model_route": route_decision,
            "tools": agent.tools,
            "memory_mode": agent.memory_mode,
            "execution_backend": "hermes",
            "routing_decision": route,
            "execution_plan": execution_plan,
            "coding_workspace": None,
            "opencode_base_url": None,
        },
        progress=10,
        started_at=utcnow(),
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def _settle_stream_call(task_id: str, status: str, error: str | None = None) -> None:
    """Move a streamed call out of the in-flight set when the request session cannot do it.

    A client disconnect ends the generator before its success path runs, and a row left running
    would keep spending the tenant's ceiling until the window rolls over. This writes through a
    session of its own and touches only a row that is still queued or running.
    """
    db = SessionLocal()
    try:
        db.query(Task).filter(
            Task.id == task_id,
            Task.status.in_(OPEN_CALL_STATUSES),
        ).update(
            {Task.status: status, Task.completed_at: utcnow(), Task.error: error},
            synchronize_session=False,
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not settle streamed task %s", task_id)
    finally:
        db.close()


def _dispatch_to_queue(db: Session, task: Task) -> None:
    """Hand a committed task row to Celery, and settle it here if the broker never took it.

    The row is already visible to the ceiling read, so a submission that raises would otherwise
    leave a queued row that no worker will ever run: the tenant keeps paying for a call that never
    started until the admission sweep reaches its worst-case bound.
    """
    try:
        execute_task_by_id.apply_async(
            args=(task.id,),
            task_id=task.id,
            priority=max(0, min(9, (100 - task.priority) // 10)),
        )
    except Exception as exc:
        logger.exception("Could not hand task %s to the queue", task.id)
        db.query(Task).filter(
            Task.id == task.id,
            Task.status.in_(OPEN_CALL_STATUSES),
        ).update(
            {
                Task.status: "failed",
                Task.completed_at: utcnow(),
                Task.error: "Task queue is unavailable; the call was not started",
            },
            synchronize_session=False,
        )
        db.commit()
        audit("task_enqueue_failed", task_id=task.id, tenant_id=task.tenant_id, detail=str(exc)[:500])
        raise HTTPException(
            status_code=503, detail="Task queue is unavailable; the call was not started"
        ) from exc


def _validate_coding_runtime(agent: Agent) -> None:
    if not agent.coding_workspace or not agent.opencode_base_url:
        raise HTTPException(
            status_code=409,
            detail="This coding task requires an admin-registered OpenCode runtime for the Agent",
        )
    if not settings.opencode_password:
        raise HTTPException(status_code=503, detail="OpenCode authentication is not configured")


def _validate_coding_files(db: Session, tenant_id: str, payload: TaskCreate) -> None:
    if not payload.file_ids:
        return
    if len(payload.file_ids) > 10:
        raise HTTPException(status_code=413, detail="OpenCode accepts at most 10 attached files")
    if len(set(payload.file_ids)) != len(payload.file_ids):
        raise HTTPException(status_code=422, detail="file_ids must not contain duplicates")
    files = db.query(FileAsset).filter(
        FileAsset.tenant_id == tenant_id,
        FileAsset.id.in_(payload.file_ids),
    ).all()
    if len(files) != len(payload.file_ids):
        raise HTTPException(status_code=404, detail="One or more attached files were not found")
    total_size = sum(asset.size_bytes for asset in files)
    if total_size > settings.opencode_attachment_max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"OpenCode attachments exceed {settings.opencode_attachment_max_bytes} bytes",
        )


def _sse_text(output: str):
    for line in output.splitlines():
        yield f"data: {line}\n"
    yield "\n"


def _sse_token(text: str) -> str:
    return f"event: token\ndata: {json.dumps(text, ensure_ascii=False)}\n\n"


def _route_for(payload: TaskCreate, prompt: str) -> str:
    return classify_task(prompt) if payload.route == "auto" else payload.route


def _execution_plan(payload: TaskCreate, prompt: str) -> list[dict[str, str]] | None:
    if payload.route != "auto":
        return None
    return decompose_mixed_request(prompt)


def _read_task_state(task_id: str, tenant_id: str) -> dict | None:
    db = SessionLocal()
    try:
        task = db.query(Task).filter(Task.id == task_id, Task.tenant_id == tenant_id).first()
        if task is None:
            return None
        return {
            "status": task.status,
            "progress": task.progress,
            "result": task.result,
            "error": task.error,
        }
    finally:
        db.close()


def _model_selection(
    db: Session,
    agent: Agent,
    prompt: str,
    requested_tier: str | None = None,
) -> tuple[str, str, str, dict | None]:
    """Pick the vendor, model and tier for one request.

    Precedence: a vendor/model routing rule overrules the Agent's own choice, but an
    explicitly requested tier still outranks the rule's tier. An unusable rule fails the
    request instead of quietly falling back to a provider nobody selected.
    """
    provider_id = agent.model_provider or PLATFORM_PROVIDER_ID
    model = agent.model
    tier = requested_tier or agent.model_tier or "auto"
    # Read once: the same registry decides both the Agent's model and the routing rule's.
    labels = known_provider_labels(db)
    try:
        _, model = model_segments(model, known_providers=labels)
    except ModelRefError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    route = select_model_route(prompt) if prompt.strip() else None
    if route is None:
        return provider_id, model, tier, None
    provider_id = route["provider"] or provider_id
    if route["model"]:
        try:
            _, model = model_segments(route["model"], known_providers=labels)
        except ModelRefError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Routing rule '{route['name']}' has an invalid model: {exc}",
            ) from exc
    if route["tier"] and not requested_tier:
        tier = route["tier"]
    try:
        row = resolve_provider(db, provider_id)
    except ModelProviderError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Routing rule '{route['name']}' cannot be applied: {exc}",
        ) from exc
    if not row.enabled:
        raise HTTPException(
            status_code=422,
            detail=f"Routing rule '{route['name']}' selects provider '{row.id}', which is disabled",
        )
    return row.id, model, tier, {"name": route["name"], "provider": row.id, "model": model, "tier": route["tier"]}


@router.post("/stream")
async def stream_task(
    payload: TaskCreate,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
):
    agent = db.query(Agent).filter(
        Agent.id == payload.agent_id,
        Agent.tenant_id == tenant.id,
        Agent.enabled.is_(True),
    ).with_for_update().first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Enabled Agent not found")
    prompt = str(payload.input.get("prompt") or payload.input.get("message") or "")
    execution_plan = _execution_plan(payload, prompt)
    route = "hybrid" if execution_plan else _route_for(payload, prompt)
    # One entry point decides vendor, model and tier for both branches of this route, the way
    # POST /v1/tasks does: a coding call is admitted and booked against what it will actually dial,
    # not against the Agent's own fields.
    provider_id, model, requested_model_tier, route_decision = _model_selection(
        db, agent, prompt, payload.model_tier
    )
    if route in ("coding", "hybrid"):
        execution_backend = "hybrid" if route == "hybrid" else "opencode"
        _validate_coding_runtime(agent)
        _validate_coding_files(db, tenant.id, payload)
        if payload.webhook_url and not validate_webhook_url(payload.webhook_url):
            raise HTTPException(status_code=400, detail="Invalid or unsafe Webhook URL")
        verdict = _admit_task_call(db, tenant, provider_id, model)
        task = Task(
            tenant_id=tenant.id,
            agent_id=agent.id,
            mode="async",
            priority=payload.priority,
            webhook_url=payload.webhook_url,
            webhook_secret=payload.webhook_secret,
            input={
                **payload.input,
                "file_ids": payload.file_ids,
                "session_id": payload.session_id,
            },
            config_snapshot={
                "model": model,
                "model_parameters": agent.model_parameters,
                "model_tier": requested_model_tier,
                **provider_snapshot(agent),
                "model_provider": provider_id,
                ADMISSION_PRODUCT_KEY: verdict["product_id"],
                "model_route": route_decision,
                "tools": agent.tools,
                "memory_mode": agent.memory_mode,
                "execution_backend": execution_backend,
                "routing_decision": route,
                "execution_plan": execution_plan,
                "coding_workspace": agent.coding_workspace,
                "opencode_base_url": agent.opencode_base_url,
            },
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        _dispatch_to_queue(db, task)

        async def coding_event_stream():
            yield "event: task\n"
            yield f"data: {json.dumps({'task_id': task.id, 'status': 'queued'})}\n\n"
            max_wait = settings.task_max_attempts_seconds
            deadline = time.monotonic() + max_wait
            last_progress = None
            last_heartbeat = time.monotonic()
            streamed_output = ""
            while time.monotonic() < deadline:
                state = await asyncio.to_thread(_read_task_state, task.id, tenant.id)
                if state is None:
                    yield "event: error\ndata: {\"detail\":\"Task record disappeared\"}\n\n"
                    return
                status = state["status"]
                result = state["result"] if isinstance(state["result"], dict) else {}
                current_output = result.get("partial_output")
                if not isinstance(current_output, str):
                    current_output = result.get("output", "")
                if (
                    isinstance(current_output, str)
                    and current_output.startswith(streamed_output)
                ):
                    delta = current_output[len(streamed_output):]
                    if delta:
                        yield _sse_token(delta)
                        streamed_output = current_output
                if status in ("succeeded", "failed", "cancelled", "timed_out"):
                    if status == "succeeded":
                        final_output = str(result.get("output", ""))
                        if not streamed_output:
                            for event in _sse_text(final_output):
                                yield event
                        elif final_output.startswith(streamed_output):
                            remainder = final_output[len(streamed_output):]
                            if remainder:
                                yield _sse_token(remainder)
                        yield f"event: result\ndata: {json.dumps(result, ensure_ascii=False)}\n\n"
                        yield "data: [DONE]\n\n"
                    else:
                        error = {"task_id": task.id, "status": status, "detail": state["error"]}
                        yield f"event: error\ndata: {json.dumps(error, ensure_ascii=False)}\n\n"
                    return
                progress = (status, state["progress"])
                if progress != last_progress:
                    yield f"event: progress\ndata: {json.dumps({'task_id': task.id, 'status': status, 'progress': state['progress']})}\n\n"
                    last_progress = progress
                    last_heartbeat = time.monotonic()
                elif time.monotonic() - last_heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    last_heartbeat = time.monotonic()
                await asyncio.sleep(0.1)
            error = {"task_id": task.id, "detail": "Timed out waiting for the coding task; query task status to check its final result"}
            yield f"event: error\ndata: {json.dumps(error, ensure_ascii=False)}\n\n"

        return StreamingResponse(coding_event_stream(), media_type="text/event-stream")

    memory_session_id, memory_context = build_memory_context(
        db=db,
        tenant_id=tenant.id,
        agent_id=agent.id,
        memory_mode=agent.memory_mode,
        session_id=payload.session_id,
        query=prompt,
    )
    chat_task = _open_stream_call(
        db,
        tenant,
        agent,
        payload,
        route=route,
        execution_plan=execution_plan,
        provider_id=provider_id,
        model=model,
        model_tier=requested_model_tier,
        route_decision=route_decision,
    )
    try:
        # The routing rule may name a provider other than the Agent's own, so the vendor is
        # resolved from the request's selection; an Agent-level token only follows its own vendor.
        selection_snapshot = {**provider_snapshot(agent), "model_provider": provider_id}
        model_credentials, attempts = model_attempts(db, agent, selection_snapshot, model)
        model_tier_decision = select_model_tier(
            requested_tier=requested_model_tier,
            prompt=prompt,
            provider=model_credentials,
            model=model,
        )
    except ModelProviderError as exc:
        # The row was admitted, so it has to leave the in-flight set even though no answer ran.
        # Both exits carry the redacted text; the audit line inside the provider layer keeps the
        # vendor wording, which is the only place an administrator reads a response body.
        reason = public_error_text(exc)
        _settle_stream_call(chat_task.id, "failed", reason)
        raise HTTPException(status_code=422, detail=reason) from exc
    model_parameters = model_parameters_for_tier(
        agent.model_parameters,
        model_tier_decision,
    )
    output_chunks = []
    stream_started = time.monotonic()
    streamed_attempts: list[dict] = []
    streamed_usage: dict[str, object] = {}
    published = False

    def capture_attempt_ledger(ledger) -> None:
        # the callback runs once per failover and once more on success, so the last snapshot is
        # the whole chain; replacing beats appending a second copy of the earlier attempts
        streamed_attempts[:] = ledger.as_dict()

    def capture_usage(usage: dict) -> None:
        # A protocol may report the counters across frames (input first, output last), so the
        # holder merges numeric keys instead of letting a later frame drop what an earlier one said.
        for name, value in usage.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                streamed_usage[name] = value

    def stream_cancelled() -> bool:
        # The failover chain consults this before dialling the next vendor, so a task cancelled
        # mid-chain stops the remaining attempts instead of billing for an answer nobody reads.
        db.refresh(chat_task)
        return chat_task.status == "cancelled"

    async def event_stream():
        nonlocal published
        try:
            if route_decision is not None:
                yield (
                    "event: model_route\n"
                    f"data: {json.dumps(route_decision, ensure_ascii=False)}\n\n"
                )
            yield (
                "event: model_tier\n"
                f"data: {json.dumps({'tier': model_tier_decision.tier, 'reason': model_tier_decision.reason}, ensure_ascii=False)}\n\n"
            )
            try:
                async for chunk in chat_completion_stream_with_failover(
                    db,
                    attempts,
                    prompt=prompt,
                    system_prompt=agent.system_prompt,
                    parameters=model_parameters,
                    context=memory_context,
                    on_attempt=capture_attempt_ledger,
                    on_usage=capture_usage,
                    cancelled_check=stream_cancelled,
                ):
                    output_chunks.append(chunk)
                    yield f"data: {chunk}\n\n"
            except ModelProviderError as exc:
                logger.exception("Model provider stream failed for agent %s", agent.id)
                published = True
                db.refresh(chat_task)
                if chat_task.status == "cancelled":
                    # The chain stopped on a cancel, but a vendor that was already dialled keeps its
                    # quota spend. Booked without a money figure, so the answer that was never
                    # delivered stays unbilled.
                    carried = getattr(exc, "provider_attempts", None)
                    attempts_seen = streamed_attempts or (carried if isinstance(carried, list) else [])
                    if attempted_vendor_calls(attempts_seen) > 0:
                        record_usage_event(
                            db,
                            chat_task,
                            reported_provider=model_credentials.provider_id,
                            model_ref=model,
                            usage=streamed_usage or None,
                            provider_attempts=attempts_seen,
                            duration_ms=round((time.monotonic() - stream_started) * 1000),
                            billable=False,
                        )
                        db.commit()
                reason = public_error_text(exc)
                _settle_stream_call(chat_task.id, "failed", reason)
                yield (
                    "event: error\n"
                    f"data: {json.dumps({'detail': reason}, ensure_ascii=False)}\n\n"
                )
                return
            yield "data: [DONE]\n\n"
            duration_ms = round((time.monotonic() - stream_started) * 1000)
            db.refresh(chat_task)
            if chat_task.status == "cancelled":
                # Cancelled while it ran: the cancel stays terminal, and under the owner's 12-23
                # rule the call keeps its request-count spend -- booked with the vendor-reported
                # counters and no money figure, so an answer the caller walked away from is
                # unbilled while the dial it already spent stops reading as free traffic.
                if streamed_attempts or output_chunks:
                    record_usage_event(
                        db,
                        chat_task,
                        reported_provider=model_credentials.provider_id,
                        model_ref=model,
                        usage=streamed_usage or None,
                        provider_attempts=streamed_attempts,
                        duration_ms=duration_ms,
                        billable=False,
                    )
                    db.commit()
                published = True
                return
            chat_task.status = "succeeded"
            chat_task.progress = 100
            chat_task.completed_at = utcnow()
            chat_task.error = None
            chat_task.result = {
                "output": "".join(output_chunks),
                "model": model,
                "usage": dict(streamed_usage),
                "execution_backend": "hermes",
                "memory_mode": agent.memory_mode,
                "streamed": True,
                "model_tier": model_tier_decision.tier,
                "metrics": {"duration_ms": duration_ms},
            }
            if streamed_attempts:
                chat_task.result["provider_attempts"] = streamed_attempts
            # The ledger row is staged in this same transaction, so the ceiling read goes from
            # "one call in flight" to "one call booked" in a single commit and never sees both.
            booked = record_usage_event(
                db,
                chat_task,
                reported_provider=model_credentials.provider_id,
                model_ref=model,
                usage=streamed_usage or None,
                provider_attempts=streamed_attempts,
                duration_ms=duration_ms,
            )
            if not booked:
                # The answer was already delivered, so the row stays succeeded; the flag is what
                # makes an unbilled call findable in the table instead of only in the log line.
                chat_task.result["usage_write_failed"] = True
            db.commit()
            published = True
            # Memory bookkeeping runs after the publish: an answer the client already received is
            # not allowed to lose its ledger row because an entry could not be stored.
            try:
                save_conversation(
                    db=db,
                    tenant_id=tenant.id,
                    agent_id=agent.id,
                    memory_session_id=memory_session_id,
                    prompt=prompt,
                    output="".join(output_chunks),
                    memory_mode=agent.memory_mode,
                    model=model,
                    credentials=model_credentials,
                )
            except Exception:
                logger.exception("Could not store the streamed conversation for agent %s", agent.id)
                audit(
                    "stream_conversation_write_failed",
                    task_id=chat_task.id,
                    tenant_id=tenant.id,
                    agent_id=agent.id,
                )
                db.rollback()
            if agent.memory_mode == "long_term":
                try:
                    extract_long_term_memories(
                        db,
                        tenant.id,
                        agent.id,
                        model,
                        prompt,
                        "".join(output_chunks),
                        credentials=model_credentials,
                    )
                except Exception:
                    # Nothing after the publish may reach the retry path: an answer the client
                    # already holds must not cost a second vendor dial because extraction threw.
                    logger.exception("Could not extract long-term memories for agent %s", agent.id)
                    audit(
                        "stream_memory_extract_failed",
                        task_id=chat_task.id,
                        tenant_id=tenant.id,
                        agent_id=agent.id,
                    )
        finally:
            # A client disconnect ends the generator before any terminal write; without this the
            # admitted row would keep spending the tenant's ceiling until the window rolls over.
            if not published:
                _settle_stream_call(
                    chat_task.id,
                    "failed",
                    "Streamed answer ended before it was published (client disconnected)",
                )

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("", response_model=TaskOut, status_code=202)
def create_task(
    payload: TaskCreate,
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if payload.webhook_url and not validate_webhook_url(payload.webhook_url):
        raise HTTPException(status_code=400, detail="Invalid or unsafe Webhook URL")
    if idempotency_key:
        existing = db.query(Task).filter(Task.tenant_id == tenant.id, Task.idempotency_key == idempotency_key).first()
        if existing:
            return existing

    agent = db.query(Agent).filter(
        Agent.id == payload.agent_id,
        Agent.tenant_id == tenant.id,
        Agent.enabled.is_(True),
    ).with_for_update().first()
    if agent is None:
        raise HTTPException(status_code=404, detail="Enabled Agent not found")
    prompt = str(payload.input.get("prompt") or payload.input.get("message") or "")
    execution_plan = _execution_plan(payload, prompt)
    route = "hybrid" if execution_plan else _route_for(payload, prompt)
    backend = "hybrid" if route == "hybrid" else "opencode" if route == "coding" else "hermes"
    if backend in ("opencode", "hybrid"):
        _validate_coding_runtime(agent)
        _validate_coding_files(db, tenant.id, payload)
    execution_mode = "async" if backend in ("opencode", "hybrid") else payload.mode
    provider_id, model, model_tier, route_decision = _model_selection(
        db, agent, prompt, payload.model_tier
    )
    verdict = _admit_task_call(db, tenant, provider_id, model)

    task = Task(
        tenant_id=tenant.id,
        agent_id=agent.id,
        idempotency_key=idempotency_key,
        mode=execution_mode,
        priority=payload.priority,
        webhook_url=payload.webhook_url,
        webhook_secret=payload.webhook_secret,
        input={
            **payload.input,
            "file_ids": payload.file_ids,
            "session_id": payload.session_id,
        },
        config_snapshot={
            "model": model,
            "model_parameters": agent.model_parameters,
            "model_tier": model_tier,
            **provider_snapshot(agent),
            "model_provider": provider_id,
            ADMISSION_PRODUCT_KEY: verdict["product_id"],
            "model_route": route_decision,
            "tools": agent.tools,
            "memory_mode": agent.memory_mode,
            "execution_backend": backend,
            "routing_decision": route,
            "execution_plan": execution_plan,
            "coding_workspace": agent.coding_workspace if backend in ("opencode", "hybrid") else None,
            "opencode_base_url": agent.opencode_base_url if backend in ("opencode", "hybrid") else None,
        },
    )
    db.add(task)
    try:
        db.commit()
    except IntegrityError:
        # A concurrent request already claimed this (tenant, Idempotency-Key) pair, so the
        # unique index rejected the insert; serve the task that won instead of a 500.
        db.rollback()
        if not idempotency_key:
            raise
        existing = (
            db.query(Task)
            .filter(Task.tenant_id == tenant.id, Task.idempotency_key == idempotency_key)
            .order_by(Task.created_at.asc(), Task.id.asc())
            .first()
        )
        if existing is None:
            raise
        return existing
    db.refresh(task)

    if execution_mode == "async":
        _dispatch_to_queue(db, task)
        return task

    execute_task(db, task, agent)
    return task


@router.get("", response_model=list[TaskOut])
def list_tasks(
    db: Session = Depends(get_db),
    tenant: Tenant = Depends(get_tenant),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    status: str | None = Query(
        default=None,
        pattern="^(queued|running|succeeded|failed|cancelled|timed_out)$",
    ),
):
    query = db.query(Task).filter(Task.tenant_id == tenant.id)
    if status is not None:
        query = query.filter(Task.status == status)
    return query.order_by(Task.created_at.desc(), Task.id.desc()).offset(offset).limit(limit).all()


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: str, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    task = db.query(Task).filter(Task.id == task_id, Task.tenant_id == tenant.id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.post("/{task_id}/cancel", response_model=TaskOut)
def cancel_task(task_id: str, db: Session = Depends(get_db), tenant: Tenant = Depends(get_tenant)):
    task = db.query(Task).filter(
        Task.id == task_id,
        Task.tenant_id == tenant.id,
    ).with_for_update().populate_existing().first()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status in ("queued", "running"):
        if task.status == "running" and task.config_snapshot.get("execution_backend") in ("opencode", "hybrid"):
            base_url = task.config_snapshot.get("opencode_base_url")
            if not base_url:
                raise HTTPException(status_code=409, detail="OpenCode runtime is missing from this task")
            try:
                opencode_interrupt(
                    tenant_id=task.tenant_id,
                    agent_id=task.agent_id,
                    external_session_id=str(task.input.get("session_id") or task.id),
                    opencode_base_url=base_url,
                )
            except OpenCodeError as exc:
                # The runtime's body belongs to the operator log, not to the caller: it can carry
                # internal paths and echoed request text.
                raise HTTPException(
                    status_code=502,
                    detail=f"Could not interrupt OpenCode task: {public_error_text(exc)}",
                ) from exc
        task.status = "cancelled"
        task.completed_at = utcnow()
        db.commit()
        db.refresh(task)
    return task
