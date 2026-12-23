import hashlib
import json
import logging
import time
from collections.abc import Callable

import httpx

from app.config import settings
from app.model_ref import ModelRefError, model_segments
from app.providers import builtin_ids
from app.redact import vendor_body

logger = logging.getLogger(__name__)

COLD_START_MARKER = "model unavailable"


class OpenCodeError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class OpenCodeCancelled(OpenCodeError):
    pass


class OpenCodeTurnTimeout(OpenCodeError):
    """The whole assistant turn exceeded OPENCODE_TURN_TIMEOUT_SECONDS, regardless of stream activity."""


class OpenCodeModelFailure(OpenCodeError):
    """OpenCode ran the turn but the model call itself failed (unreachable endpoint, transport error)."""

    def __init__(self, message: str, *, turn_started: bool = True):
        super().__init__(message)
        # Nothing was emitted means the turn never ran, so re-submitting cannot duplicate effects.
        self.turn_started = turn_started


class OpenCodeStreamFailure(OpenCodeError):
    """The event stream broke: bad status, transport error, or it ended without a terminal event."""


def _session_id(tenant_id: str, agent_id: str, external_session_id: str) -> str:
    value = f"{tenant_id}\0{agent_id}\0{external_session_id}".encode("utf-8")
    return f"ses_{hashlib.sha256(value).hexdigest()[:32]}"


def session_id_for(tenant_id: str, agent_id: str, external_session_id: str = "default") -> str:
    return _session_id(tenant_id, agent_id, external_session_id)


def _message_id(task_id: str, task_attempt: int = 1, submission: int = 0) -> str:
    """Prompt id for one submission of one attempt; the runtime treats an admitted id as durable."""
    value = f"{task_id}\0{task_attempt}\0{submission}"
    return f"msg_{hashlib.sha256(value.encode('utf-8')).hexdigest()[:32]}"


def _model_reference(
    business_model: str | None = None,
    runtime_provider_ref: str | None = None,
) -> dict[str, str]:
    configured = settings.opencode_model
    provider_id, separator, configured_model = configured.partition("/")
    if not separator:
        provider_id = settings.opencode_provider
    else:
        provider_id = provider_id or settings.opencode_provider
    # A provider segment in the Agent's model text is a Hermes Provider id, not an OpenCode
    # Provider id, so it never becomes providerID; the row's runtime_provider_ref does that.
    # Only the built-in labels are stripped here: the write path stores the bare vendor id, so a
    # leading segment that is not a built-in is part of the vendor's own name (OpenRouter style).
    # An empty business model is not an invalid reference: it means the Agent set no model and
    # the deployment default below takes over.
    requested_model = ""
    business_text = (business_model or "").strip()
    if business_text:
        try:
            _, requested_model = model_segments(business_text, known_providers=builtin_ids())
        except ModelRefError as exc:
            raise OpenCodeError(f"Agent model reference is invalid: {exc}") from exc
    # A deployment-wide default must not outrank the model the Agent's business setting chose.
    model_id = requested_model.strip() or configured_model.strip()
    provider_id = (runtime_provider_ref or "").strip() or provider_id.strip()
    if not provider_id:
        raise OpenCodeError(
            "OpenCode provider identifier is empty: set OPENCODE_PROVIDER, or give "
            "OPENCODE_MODEL a provider segment"
        )
    if not model_id:
        raise OpenCodeError(
            "OpenCode model identifier is empty: set the Agent's model business setting, "
            "or the model segment of OPENCODE_MODEL in the deployment environment"
        )
    model, variant_separator, variant = model_id.partition("#")
    if variant_separator and not variant.strip():
        raise OpenCodeError("Model reference has an empty variant segment after '#'")
    reference = {"providerID": provider_id, "id": model.strip()}
    if variant.strip():
        reference["variant"] = variant.strip()
    return reference


def _reference_text(reference: dict[str, str]) -> str:
    model = reference["id"]
    if "variant" in reference:
        model = f"{model}#{reference['variant']}"
    return f"{reference['providerID']}/{model}"


def model_reference_text(
    business_model: str | None = None,
    runtime_provider_ref: str | None = None,
) -> str:
    return _reference_text(_model_reference(business_model, runtime_provider_ref))


def _request(client: httpx.Client, method: str, url: str, **kwargs) -> httpx.Response:
    try:
        response = client.request(method, url, **kwargs)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        # Screened at the source: this excerpt travels into OpenCodeError text, which lands in
        # tenant-visible warning rows and task error columns, not only in the operator log.
        detail = vendor_body(exc.response.text)
        raise OpenCodeError(
            f"OpenCode returned HTTP {exc.response.status_code}: {detail}",
            status_code=exc.response.status_code,
        ) from exc
    except httpx.TimeoutException as exc:
        raise OpenCodeError("OpenCode request timed out") from exc
    except httpx.RequestError as exc:
        raise OpenCodeError(f"OpenCode request failed: {exc}") from exc
    return response


def _json_payload(response: httpx.Response) -> dict:
    try:
        payload = response.json()
    except json.JSONDecodeError as exc:
        raise OpenCodeError("OpenCode returned invalid JSON") from exc
    if not isinstance(payload, dict):
        raise OpenCodeError("OpenCode returned an invalid JSON object")
    return payload


def _json_list_payload(response: httpx.Response, *, detail: str) -> list:
    """Accept both the bare-array and the {"data": [...]} shapes OpenCode returns."""
    try:
        payload = response.json()
    except json.JSONDecodeError as exc:
        raise OpenCodeError(f"OpenCode returned invalid JSON for {detail}") from exc
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return payload["data"]
    raise OpenCodeError(f"OpenCode returned an invalid {detail} list")


def _event_payload(line: str) -> tuple[str, dict[str, object]] | None:
    if not line.startswith("data:"):
        return None
    try:
        event = json.loads(line[5:].strip())
    except json.JSONDecodeError as exc:
        raise OpenCodeError("OpenCode returned invalid event JSON") from exc
    if not isinstance(event, dict):
        raise OpenCodeError("OpenCode returned an invalid event")
    payload = event.get("payload")
    if isinstance(payload, dict):
        event_type = payload.get("type")
        properties = payload.get("properties")
    else:
        event_type = event.get("type")
        properties = event.get("data", event.get("properties"))
    if not isinstance(event_type, str) or not isinstance(properties, dict):
        return None
    return event_type, properties


def _remaining_turn_seconds(deadline: float) -> float:
    return deadline - time.monotonic()


def _turn_read_timeout(deadline: float) -> float:
    """Per-read timeout for the event stream, never longer than the remaining turn budget."""
    return max(0.1, min(float(settings.opencode_timeout_seconds), _remaining_turn_seconds(deadline)))


def _post_read_timeout(started: float) -> float:
    """Bound the reads after a finished turn so the Celery soft limit is never what fires first."""
    remaining = settings.task_max_runtime_seconds - (time.monotonic() - started)
    return max(1.0, min(float(settings.opencode_timeout_seconds), remaining))


def _turn_timeout_error(client: httpx.Client, base_url: str, session_id: str) -> OpenCodeTurnTimeout:
    outcome = _interrupt_turn(client, base_url, session_id)
    return OpenCodeTurnTimeout(
        f"{_turn_timeout_message()}; event stream closed, interrupt {outcome}"
    )


def _turn_timeout_message() -> str:
    return (
        "OpenCode assistant turn exceeded the "
        f"{settings.opencode_turn_timeout_seconds}-second wall-clock budget"
    )


def _interrupt_turn(client: httpx.Client, base_url: str, session_id: str) -> str:
    """Best effort release of the runtime side turn; never masks the timeout it follows."""
    try:
        response = client.request(
            "POST",
            f"{base_url}/api/session/{session_id}/interrupt",
            timeout=settings.opencode_health_timeout_seconds,
        )
    except Exception:  # noqa: BLE001 — the budget has expired, so report instead of raising again
        return "failed"
    return "accepted" if response.status_code in (200, 204) else f"rejected {response.status_code}"


def _prompt_with_events(
    client: httpx.Client,
    base_url: str,
    session_id: str,
    prompt_id: str,
    prompt_payload: dict[str, object],
    cancelled_check: Callable[[], bool] | None,
    on_text_delta: Callable[[str], None] | None,
    deadline: float,
) -> set[str]:
    assistant_ids: set[str] = set()
    pending_deltas: dict[str, list[str]] = {}
    completed = False
    message_completed = False
    timed_out = False
    last_cancel_check = time.monotonic()

    try:
        with client.stream(
            "GET",
            f"{base_url}/global/event",
            timeout=_turn_read_timeout(deadline),
        ) as event_response:
            event_response.raise_for_status()
            try:
                _request(
                    client,
                    "POST",
                    f"{base_url}/api/session/{session_id}/prompt",
                    json=prompt_payload,
                    timeout=_turn_read_timeout(deadline),
                )
            except OpenCodeError as exc:
                if _remaining_turn_seconds(deadline) <= 0:
                    raise _turn_timeout_error(client, base_url, session_id) from exc
                raise
            for line in event_response.iter_lines():
                if _remaining_turn_seconds(deadline) <= 0:
                    timed_out = True
                    break
                now = time.monotonic()
                if cancelled_check and now - last_cancel_check >= 1:
                    last_cancel_check = now
                    if cancelled_check():
                        raise OpenCodeCancelled("OpenCode task was cancelled")

                event = _event_payload(line)
                if event is None:
                    continue
                event_type, data = event
                if data.get("sessionID") != session_id:
                    continue

                if event_type == "message.updated":
                    info = data.get("info")
                    if (
                        isinstance(info, dict)
                        and info.get("role") == "assistant"
                        and info.get("parentID") == prompt_id
                        and isinstance(info.get("id"), str)
                    ):
                        assistant_id = info["id"]
                        assistant_ids.add(assistant_id)
                        for delta in pending_deltas.pop(assistant_id, []):
                            if on_text_delta:
                                on_text_delta(delta)
                        event_time = info.get("time")
                        # v1 `message.updated` carries no stop reason (AssistantMessage has no
                        # `finish`), so a tool-call step reports time.completed too: keep it as a
                        # candidate and let the idle/terminal events below end the turn.
                        if (
                            isinstance(event_time, dict)
                            and event_time.get("completed") is not None
                        ):
                            message_completed = True
                elif event_type == "message.part.delta":
                    message_id = data.get("messageID")
                    delta = data.get("delta")
                    if (
                        isinstance(message_id, str)
                        and isinstance(delta, str)
                        and data.get("field") == "text"
                    ):
                        if message_id in assistant_ids:
                            if on_text_delta:
                                on_text_delta(delta)
                        else:
                            pending_deltas.setdefault(message_id, []).append(delta)
                elif event_type == "session.next.text.delta":
                    assistant_id = data.get("assistantMessageID")
                    delta = data.get("delta")
                    if isinstance(assistant_id, str) and isinstance(delta, str):
                        assistant_ids.add(assistant_id)
                        if on_text_delta:
                            on_text_delta(delta)
                elif event_type == "session.next.step.ended":
                    assistant_id = data.get("assistantMessageID")
                    if isinstance(assistant_id, str):
                        assistant_ids.add(assistant_id)
                    finish = data.get("finish")
                    # A step whose finish names a tool call continues the turn; any other
                    # finish (stop/length/content-filter) is the last step of this turn.
                    completed = isinstance(finish, str) and "tool" not in finish
                elif event_type == "session.next.step.failed":
                    detail = json.dumps(data.get("error", {}), ensure_ascii=False)[:500]
                    raise OpenCodeModelFailure(
                        f"OpenCode assistant turn failed: {detail}",
                        turn_started=bool(assistant_ids),
                    )
                elif event_type == "session.idle":
                    completed = bool(assistant_ids)
                elif event_type == "session.status":
                    status = data.get("status")
                    if (
                        assistant_ids
                        and isinstance(status, dict)
                        and status.get("type") == "idle"
                    ):
                        completed = True
                elif event_type == "session.error":
                    detail = json.dumps(data.get("error", {}), ensure_ascii=False)[:500]
                    raise OpenCodeModelFailure(f"OpenCode session failed: {detail}")

                if completed:
                    break
    except httpx.HTTPStatusError as exc:
        detail = vendor_body(exc.response.text)
        raise OpenCodeStreamFailure(
            f"OpenCode event stream returned HTTP {exc.response.status_code}: {detail}",
            status_code=exc.response.status_code,
        ) from exc
    except httpx.TimeoutException as exc:
        if _remaining_turn_seconds(deadline) <= 0:
            raise _turn_timeout_error(client, base_url, session_id) from exc
        raise OpenCodeStreamFailure(
            f"OpenCode event stream read timed out after {settings.opencode_timeout_seconds} "
            "seconds without the turn budget expiring"
        ) from exc
    except httpx.RequestError as exc:
        raise OpenCodeStreamFailure(f"OpenCode event stream failed: {exc}") from exc

    if timed_out:
        raise _turn_timeout_error(client, base_url, session_id)
    if not completed and not message_completed:
        raise OpenCodeStreamFailure(
            "OpenCode event stream ended before the assistant response completed"
        )
    return assistant_ids


def _assistant_row(message: object) -> dict[str, object] | None:
    """Normalise an assistant row from either channel: legacy nests {"info", "parts"}, v2 is flat {"type", "content"}."""
    if not isinstance(message, dict):
        return None
    info = message.get("info")
    if isinstance(info, dict) and info.get("role") == "assistant":
        return {
            "text": _row_text(message.get("parts")),
            "usage": info.get("tokens"),
            "cost": info.get("cost"),
            "error": info.get("error"),
        }
    if message.get("type") == "assistant":
        return {
            "text": _row_text(message.get("content")),
            "usage": message.get("tokens"),
            "cost": message.get("cost"),
            "error": message.get("error"),
        }
    return None


def _changes_from_tool_parts(
    messages: list[object],
    only_ids: set[str] | None = None,
) -> list[dict[str, object]]:
    """File changes recovered from assistant tool parts.

    ``GET /session/{id}/diff`` is snapshot-based and answers with an empty list while the workspace is
    outside version control, which is the normal state of a bound Hermes workspace. The write and edit
    tool parts still name the file each call touched, so the change rows come from them. ``only_ids``
    keeps the reading to the turn just run: every task of one Agent shares the runtime session, so the
    fetched message window also holds earlier turns' edits.
    """
    changes: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()
    for message in messages:
        if not isinstance(message, dict):
            continue
        info = message.get("info")
        message_key = message.get("id") if isinstance(message.get("id"), str) else None
        if isinstance(info, dict) and isinstance(info.get("id"), str):
            message_key = info["id"]
        if only_ids is not None and message_key not in only_ids:
            continue
        is_assistant = message.get("type") == "assistant" or (
            isinstance(info, dict) and info.get("role") == "assistant"
        )
        if not is_assistant:
            continue
        parts = message.get("content") or message.get("parts") or []
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            state = part.get("state") if isinstance(part.get("state"), dict) else {}
            structured = state.get("structured") if isinstance(state.get("structured"), dict) else {}
            tool_input = state.get("input") if isinstance(state.get("input"), dict) else {}
            path = str(structured.get("target") or tool_input.get("path")
                       or tool_input.get("filePath") or "").strip()
            if not path:
                continue
            operation = str(structured.get("operation") or part.get("name") or "").strip()
            if (operation, path) in seen:
                continue
            seen.add((operation, path))
            changes.append(
                {
                    "path": path,
                    "operation": operation,
                    "tool": part.get("name"),
                    "status": state.get("status"),
                    "source": "tool-part",
                }
            )
    return changes


def _row_text(parts: object) -> str:
    if not isinstance(parts, list):
        return ""
    return "".join(
        part.get("text", "")
        for part in parts
        if isinstance(part, dict)
        and part.get("type") == "text"
        and isinstance(part.get("text"), str)
    ).strip()


def _client(timeout: float | None = None) -> httpx.Client:
    if not settings.opencode_password:
        raise OpenCodeError("OPENCODE_PASSWORD is not configured")
    return httpx.Client(
        auth=httpx.BasicAuth("opencode", settings.opencode_password),
        timeout=timeout or settings.opencode_timeout_seconds,
    )


def opencode_runtime_health(opencode_base_url: str) -> None:
    with _client(settings.opencode_health_timeout_seconds) as client:
        _request(
            client,
            "GET",
            f"{opencode_base_url.rstrip('/')}/api/session",
            params={"limit": 1},
        )


def opencode_workspace_report(opencode_base_url: str, session_id: str) -> dict[str, object]:
    server: dict[str, object] = {}
    session: dict[str, object] = {}
    with _client(settings.opencode_health_timeout_seconds) as client:
        base_url = opencode_base_url.rstrip("/")
        try:
            server = _json_payload(_request(client, "GET", f"{base_url}/path"))
        except OpenCodeError:
            server = {}
        try:
            payload = _json_payload(
                _request(client, "GET", f"{base_url}/api/session/{session_id}")
            )
            session = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        except OpenCodeError:
            session = {}
    location = session.get("location")
    return {
        "server_directory": server.get("directory"),
        "server_worktree": server.get("worktree"),
        "session_directory": location.get("directory") if isinstance(location, dict) else None,
        "session_project": session.get("projectID"),
    }


def opencode_interrupt(
    tenant_id: str,
    agent_id: str,
    external_session_id: str,
    opencode_base_url: str,
) -> bool:
    session_id = _session_id(tenant_id, agent_id, external_session_id)
    with _client(settings.opencode_health_timeout_seconds) as client:
        try:
            response = _request(
                client,
                "POST",
                f"{opencode_base_url.rstrip('/')}/api/session/{session_id}/interrupt",
            )
        except OpenCodeError as exc:
            if exc.status_code == 404:
                return False
            raise
        if response.status_code == 204:
            return True
        payload = _json_payload(response)
    interrupted = payload.get("interrupted")
    if not isinstance(interrupted, bool):
        raise OpenCodeError("OpenCode returned an invalid interrupt response")
    return interrupted


def session_directory_for(workspace: str | None) -> str:
    """Map the admin-registered relative workspace onto the OpenCode container mount.

    Without OPENCODE_WORKSPACE_MOUNT the historical single-root layout is kept,
    where the OpenCode container itself is mounted at /workspace.
    """
    mount = (settings.opencode_workspace_mount or "").rstrip("/")
    relative = (workspace or "").strip("/")
    if not mount or not relative:
        return "/workspace"
    return f"{mount}/{relative}"


def opencode_completion(
    tenant_id: str,
    agent_id: str,
    external_session_id: str,
    task_id: str,
    prompt: str,
    opencode_base_url: str,
    cancelled_check: Callable[[], bool] | None = None,
    files: list[dict[str, object]] | None = None,
    on_text_delta: Callable[[str], None] | None = None,
    workspace: str | None = None,
    model: str | None = None,
    runtime_provider_ref: str | None = None,
    task_attempt: int = 1,
) -> dict[str, object]:
    base_url = opencode_base_url.rstrip("/")
    session_id = _session_id(tenant_id, agent_id, external_session_id)
    directory = session_directory_for(workspace)
    model_reference = _model_reference(model, runtime_provider_ref)
    model_text = _reference_text(model_reference)
    started = time.monotonic()
    deadline = started + settings.opencode_turn_timeout_seconds

    with _client() as client:
        try:
            try:
                created = _json_payload(_request(
                    client,
                    "POST",
                    f"{base_url}/api/session",
                    json={
                        "id": session_id,
                        "title": f"Hermes Agent {agent_id}",
                        "location": {"directory": directory},
                        "model": model_reference,
                    },
                    timeout=_turn_read_timeout(deadline),
                ))
            except OpenCodeError as exc:
                if _remaining_turn_seconds(deadline) <= 0:
                    raise OpenCodeTurnTimeout(
                        f"{_turn_timeout_message()} before the prompt was submitted"
                    ) from exc
                raise
            if not isinstance(created.get("data"), dict):
                raise OpenCodeError("OpenCode failed to create a session")
            if cancelled_check and cancelled_check():
                raise OpenCodeCancelled("OpenCode task was cancelled before prompt submission")
            prompt_input: dict[str, object] = {"text": prompt}
            if files:
                prompt_input["files"] = files
            turn_ids: set[str] = set()
            for attempt in range(settings.opencode_cold_start_retries + 1):
                # The runtime keeps a prompt id once admitted and rejects or ignores it afterwards, so
                # every resubmission needs a fresh id or the retry never runs.
                message_id = _message_id(task_id, task_attempt, attempt)
                prompt_payload: dict[str, object] = {
                    "id": message_id,
                    "prompt": prompt_input,
                    "delivery": "queue",
                }
                try:
                    turn_ids = _prompt_with_events(
                        client=client,
                        base_url=base_url,
                        session_id=session_id,
                        prompt_id=message_id,
                        prompt_payload=prompt_payload,
                        cancelled_check=cancelled_check,
                        on_text_delta=on_text_delta,
                        deadline=deadline,
                    )
                    break
                except OpenCodeModelFailure as exc:
                    retryable = COLD_START_MARKER in str(exc).lower() and not exc.turn_started
                    waits_left = (settings.opencode_cold_start_retries - attempt) * (
                        settings.opencode_cold_start_retry_seconds + 1
                    )
                    if (
                        not retryable
                        or attempt >= settings.opencode_cold_start_retries
                        or _remaining_turn_seconds(deadline) <= waits_left
                    ):
                        raise
                    logger.warning(
                        "OpenCode cold start retry %s/%s session=%s: %s",
                        attempt + 1,
                        settings.opencode_cold_start_retries,
                        session_id,
                        exc,
                    )
                    time.sleep(settings.opencode_cold_start_retry_seconds)
            if cancelled_check and cancelled_check():
                raise OpenCodeCancelled("OpenCode task was cancelled")
            messages = _json_list_payload(
                _request(
                    client,
                    "GET",
                    f"{base_url}/api/session/{session_id}/message",
                    params={"order": "desc", "limit": 50},
                    timeout=_post_read_timeout(started),
                ),
                detail="session message",
            )
            try:
                changes = _json_list_payload(
                    _request(
                        client,
                        "GET",
                        f"{base_url}/session/{session_id}/diff",
                        params={"messageID": message_id},
                        timeout=_post_read_timeout(started),
                    ),
                    detail="session diff",
                )
            except OpenCodeError as exc:
                changes = None
                changes_warning = str(exc)
            else:
                changes_warning = None
        except OpenCodeCancelled as exc:
            # A cancelled task must also stop the runtime-side turn, otherwise the model keeps
            # spending tokens after the platform has already written the terminal status.
            outcome = _interrupt_turn(client, base_url, session_id)
            raise OpenCodeCancelled(f"{exc}; runtime turn interrupt {outcome}") from exc

    rows = [row for row in (_assistant_row(message) for message in messages) if row is not None]
    if not changes:
        derived = _changes_from_tool_parts(messages, turn_ids)
        if derived:
            changes = derived
    for row in rows:
        output = str(row["text"])
        if output:
            usage = row["usage"]
            cost = row["cost"]
            return {
                "output": output,
                "model": model_text,
                "usage": usage if isinstance(usage, dict) else {},
                "provider": "opencode",
                "cost": cost if isinstance(cost, (int, float)) else 0,
                "changes": changes,
                "warnings": [changes_warning] if changes_warning else [],
            }
    if rows and isinstance(rows[0].get("error"), dict):
        detail = json.dumps(rows[0]["error"], ensure_ascii=False)[:500]
        raise OpenCodeModelFailure(f"OpenCode assistant turn ended with an error: {detail}")
    raise OpenCodeError("OpenCode completed the session without a text response")
