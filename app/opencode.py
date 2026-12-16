import hashlib
import json

import httpx

from app.config import settings


class OpenCodeError(RuntimeError):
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
            f"OpenCode returned HTTP {exc.response.status_code}: {detail}"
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


def opencode_completion(
    tenant_id: str,
    agent_id: str,
    external_session_id: str,
    task_id: str,
    prompt: str,
    opencode_base_url: str,
) -> dict[str, object]:
    if not settings.opencode_password:
        raise OpenCodeError("OPENCODE_PASSWORD is not configured")
    base_url = opencode_base_url.rstrip("/")
    session_id = _session_id(tenant_id, agent_id, external_session_id)
    auth = httpx.BasicAuth("opencode", settings.opencode_password)

    with httpx.Client(auth=auth, timeout=settings.opencode_timeout_seconds) as client:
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
        _request(
            client,
            "POST",
            f"{base_url}/api/session/{session_id}/prompt",
            json={
                "id": _message_id(task_id),
                "text": prompt,
                "delivery": "queue",
            },
        )
        _request(
            client,
            "POST",
            f"{base_url}/api/experimental/session/{session_id}/wait",
        )
        messages = _json_payload(
            _request(
                client,
                "GET",
                f"{base_url}/api/session/{session_id}/message",
                params={"order": "desc", "limit": 50},
            )
        )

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
            }
    raise OpenCodeError("OpenCode completed the session without a text response")
