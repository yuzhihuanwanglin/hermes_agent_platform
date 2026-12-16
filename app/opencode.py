import hashlib
import json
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


def opencode_interrupt(
    tenant_id: str,
    agent_id: str,
    external_session_id: str,
    opencode_base_url: str,
) -> bool:
    session_id = _session_id(tenant_id, agent_id, external_session_id)
    with _client(settings.opencode_health_timeout_seconds) as client:
        try:
            payload = _json_payload(
                _request(
                    client,
                    "POST",
                    f"{opencode_base_url.rstrip('/')}/api/session/{session_id}/interrupt",
                )
            )
        except OpenCodeError as exc:
            if exc.status_code == 404:
                return False
            raise
    interrupted = payload.get("interrupted")
    if not isinstance(interrupted, bool):
        raise OpenCodeError("OpenCode returned an invalid interrupt response")
    return interrupted


def opencode_completion(
    tenant_id: str,
    agent_id: str,
    external_session_id: str,
    task_id: str,
    prompt: str,
    opencode_base_url: str,
    cancelled_check: Callable[[], bool] | None = None,
    files: list[dict[str, str]] | None = None,
) -> dict[str, object]:
    base_url = opencode_base_url.rstrip("/")
    session_id = _session_id(tenant_id, agent_id, external_session_id)

    with _client() as client:
        created = _json_payload(_request(
            client,
            "POST",
            f"{base_url}/api/session",
            json={
                "id": session_id,
                "title": f"Hermes Agent {agent_id}",
                "location": {"directory": "/workspace"},
                "model": _model_reference(),
            },
        ))
        if not isinstance(created.get("data"), dict):
            raise OpenCodeError("OpenCode failed to create a session")
        if cancelled_check and cancelled_check():
            raise OpenCodeCancelled("OpenCode task was cancelled before prompt submission")
        prompt_payload: dict[str, object] = {
            "id": _message_id(task_id),
            "text": prompt,
            "delivery": "queue",
        }
        if files:
            prompt_payload["files"] = files
        _request(
            client,
            "POST",
            f"{base_url}/api/session/{session_id}/prompt",
            json=prompt_payload,
        )
        if cancelled_check and cancelled_check():
            _request(
                client,
                "POST",
                f"{base_url}/api/session/{session_id}/interrupt",
            )
            raise OpenCodeCancelled("OpenCode task was cancelled")
        _request(
            client,
            "POST",
            f"{base_url}/api/experimental/session/{session_id}/wait",
        )
        if cancelled_check and cancelled_check():
            raise OpenCodeCancelled("OpenCode task was cancelled")
        messages = _json_payload(
            _request(
                client,
                "GET",
                f"{base_url}/api/session/{session_id}/message",
                params={"order": "desc", "limit": 50},
            )
        )
        try:
            changes = _json_payload(
                _request(
                    client,
                    "GET",
                    f"{base_url}/api/session/{session_id}/diff",
                )
            ).get("data")
            if not isinstance(changes, list):
                raise OpenCodeError("OpenCode returned an invalid session diff")
        except OpenCodeError as exc:
            changes = None
            changes_warning = str(exc)
        else:
            changes_warning = None

    message_list = messages.get("data")
    if not isinstance(message_list, list):
        raise OpenCodeError("OpenCode returned an invalid session message list")
    for message in message_list:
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
            return {
                "output": output,
                "model": settings.opencode_model,
                "usage": {},
                "provider": "opencode",
                "changes": changes,
                "warnings": [changes_warning] if changes_warning else [],
            }
    raise OpenCodeError("OpenCode completed the session without a text response")
