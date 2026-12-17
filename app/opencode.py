import hashlib
import json
import time
from collections.abc import Callable

import httpx

from app.config import settings


class OpenCodeError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class OpenCodeCancelled(OpenCodeError):
    pass


def _session_id(tenant_id: str, agent_id: str, external_session_id: str) -> str:
    value = f"{tenant_id}\0{agent_id}\0{external_session_id}".encode("utf-8")
    return f"ses_{hashlib.sha256(value).hexdigest()[:32]}"


def session_id_for(tenant_id: str, agent_id: str, external_session_id: str = "default") -> str:
    return _session_id(tenant_id, agent_id, external_session_id)


def _message_id(task_id: str) -> str:
    return f"msg_{hashlib.sha256(task_id.encode('utf-8')).hexdigest()[:32]}"


def _model_reference() -> dict[str, str]:
    provider_id, separator, model = settings.opencode_model.partition("/")
    if not separator or not provider_id or not model:
        raise OpenCodeError("OPENCODE_MODEL must use provider/model format")
    model_id, separator, variant = model.partition("#")
    if not model_id or (separator and not variant):
        raise OpenCodeError("OPENCODE_MODEL must use provider/model[#variant] format")
    reference = {"providerID": provider_id, "id": model_id}
    if variant:
        reference["variant"] = variant
    return reference


def _request(client: httpx.Client, method: str, url: str, **kwargs) -> httpx.Response:
    try:
        response = client.request(method, url, **kwargs)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:500]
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


def _prompt_with_events(
    client: httpx.Client,
    base_url: str,
    session_id: str,
    prompt_id: str,
    prompt_payload: dict[str, object],
    cancelled_check: Callable[[], bool] | None,
    on_text_delta: Callable[[str], None] | None,
) -> None:
    assistant_ids: set[str] = set()
    pending_deltas: dict[str, list[str]] = {}
    completed = False
    last_cancel_check = time.monotonic()

    try:
        with client.stream("GET", f"{base_url}/global/event") as event_response:
            event_response.raise_for_status()
            _request(
                client,
                "POST",
                f"{base_url}/api/session/{session_id}/prompt",
                json=prompt_payload,
            )
            for line in event_response.iter_lines():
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
                        completed = (
                            isinstance(event_time, dict)
                            and event_time.get("completed") is not None
                        )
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
                    raise OpenCodeError(f"OpenCode session failed: {detail}")

                if completed:
                    break
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:500]
        raise OpenCodeError(
            f"OpenCode event stream returned HTTP {exc.response.status_code}: {detail}",
            status_code=exc.response.status_code,
        ) from exc
    except httpx.TimeoutException as exc:
        raise OpenCodeError("OpenCode event stream timed out") from exc
    except httpx.RequestError as exc:
        raise OpenCodeError(f"OpenCode event stream failed: {exc}") from exc

    if not completed:
        raise OpenCodeError("OpenCode event stream ended before the assistant response completed")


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
) -> dict[str, object]:
    base_url = opencode_base_url.rstrip("/")
    session_id = _session_id(tenant_id, agent_id, external_session_id)
    directory = session_directory_for(workspace)

    with _client() as client:
        created = _json_payload(_request(
            client,
            "POST",
            f"{base_url}/api/session",
            json={
                "id": session_id,
                "title": f"Hermes Agent {agent_id}",
                "location": {"directory": directory},
                "model": _model_reference(),
            },
        ))
        if not isinstance(created.get("data"), dict):
            raise OpenCodeError("OpenCode failed to create a session")
        if cancelled_check and cancelled_check():
            raise OpenCodeCancelled("OpenCode task was cancelled before prompt submission")
        message_id = _message_id(task_id)
        prompt_input: dict[str, object] = {"text": prompt}
        if files:
            prompt_input["files"] = files
        prompt_payload: dict[str, object] = {
            "id": message_id,
            "prompt": prompt_input,
            "delivery": "queue",
        }
        _prompt_with_events(
            client=client,
            base_url=base_url,
            session_id=session_id,
            prompt_id=message_id,
            prompt_payload=prompt_payload,
            cancelled_check=cancelled_check,
            on_text_delta=on_text_delta,
        )
        if cancelled_check and cancelled_check():
            raise OpenCodeCancelled("OpenCode task was cancelled")
        messages = _json_list_payload(
            _request(
                client,
                "GET",
                f"{base_url}/api/session/{session_id}/message",
                params={"order": "desc", "limit": 50},
            ),
            detail="session message",
        )
        try:
            changes = _json_list_payload(
                _request(
                    client,
                    "GET",
                    f"{base_url}/session/{session_id}/diff",
                ),
                detail="session diff",
            )
        except OpenCodeError as exc:
            changes = None
            changes_warning = str(exc)
        else:
            changes_warning = None

    for message in messages:
        info = message.get("info") if isinstance(message, dict) else None
        parts = message.get("parts") if isinstance(message, dict) else None
        if not isinstance(info, dict) or info.get("role") != "assistant" or not isinstance(parts, list):
            continue
        output = "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict)
            and part.get("type") == "text"
            and isinstance(part.get("text"), str)
        ).strip()
        if output:
            usage = info.get("tokens")
            cost = info.get("cost")
            return {
                "output": output,
                "model": settings.opencode_model,
                "usage": usage if isinstance(usage, dict) else {},
                "provider": "opencode",
                "cost": cost if isinstance(cost, (int, float)) else 0,
                "changes": changes,
                "warnings": [changes_warning] if changes_warning else [],
            }
    raise OpenCodeError("OpenCode completed the session without a text response")
