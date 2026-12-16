from typing import Any
from collections.abc import AsyncIterator

import httpx

from app.config import settings


class ModelProviderError(RuntimeError):
    pass


async def chat_completion_stream(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
) -> AsyncIterator[str]:
    if not settings.openai_api_key:
        raise ModelProviderError("OPENAI_API_KEY is not configured")
    reserved_keys = {"model", "messages", "stream"}
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt or "You are a helpful assistant."}]
        + list(context or [])
        + [{"role": "user", "content": prompt}],
        "stream": True,
        **{
            key: value
            for key, value in (parameters or {}).items()
            if key not in reserved_keys
        },
    }
    async with httpx.AsyncClient(timeout=settings.model_request_timeout_seconds) as client:
        async with client.stream(
            "POST",
            f"{settings.openai_api_base.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}", "Content-Type": "application/json"},
            json=payload,
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    import json
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                content = delta.get("content")
                if content:
                    yield content


def chat_completion(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    if not settings.openai_api_key:
        raise ModelProviderError("OPENAI_API_KEY is not configured")

    reserved_keys = {"model", "messages"}
    extra_parameters = {
        key: value
        for key, value in (parameters or {}).items()
        if key not in reserved_keys
    }
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt or "You are a helpful assistant."}]
        + list(context or [])
        + [{"role": "user", "content": prompt}],
        **extra_parameters,
    }

    url = f"{settings.openai_api_base.rstrip('/')}/chat/completions"
    try:
        response = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=settings.model_request_timeout_seconds,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise ModelProviderError(
            f"Model provider returned HTTP {exc.response.status_code}: "
            f"{exc.response.text[:500]}"
        ) from exc
    except httpx.TimeoutException as exc:
        raise ModelProviderError("Model provider request timed out") from exc
    except httpx.RequestError as exc:
        raise ModelProviderError(f"Model provider request failed: {exc}") from exc

    data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise ModelProviderError("Model provider returned no choices")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if not isinstance(content, str):
        raise ModelProviderError("Model provider returned no text content")
    usage = data.get("usage") or {}
    return {
        "output": content,
        "model": data.get("model", model),
        "usage": usage,
        "provider": "openai-compatible",
    }


def create_embedding(text: str) -> list[float]:
    if not settings.openai_api_key:
        raise ModelProviderError("OPENAI_API_KEY is not configured")
    try:
        response = httpx.post(
            f"{settings.openai_api_base.rstrip('/')}/embeddings",
            headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={"model": settings.embedding_model, "input": text},
            timeout=settings.model_request_timeout_seconds,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise ModelProviderError(
            f"Embedding provider returned HTTP {exc.response.status_code}: "
            f"{exc.response.text[:500]}"
        ) from exc
    except httpx.TimeoutException as exc:
        raise ModelProviderError("Embedding provider request timed out") from exc
    except httpx.RequestError as exc:
        raise ModelProviderError(f"Embedding provider request failed: {exc}") from exc

    data = response.json().get("data") or []
    embedding = data[0].get("embedding") if data else None
    if (
        not isinstance(embedding, list)
        or len(embedding) != 1536
        or any(not isinstance(value, (int, float)) for value in embedding)
    ):
        raise ModelProviderError("Embedding provider returned an invalid 1536-dimensional vector")
    return [float(value) for value in embedding]
