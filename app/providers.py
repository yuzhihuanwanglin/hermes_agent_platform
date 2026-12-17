from dataclasses import dataclass
from typing import Any
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

import httpx

from app.config import settings
from app.credentials import decrypt_credential
from app.models import Agent


class ModelProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class ProviderCredentials:
    api_base: str
    api_key: str
    provider: str = "openai-compatible"


_PROVIDER_BASES = {
    "openai": "https://api.openai.com/v1",
    "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "deepseek": "https://api.deepseek.com/v1",
}
MODEL_PROVIDER_OPTIONS = [
    {
        "id": "platform",
        "name": "平台默认",
        "models": [],
        "requires_api_token": False,
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "models": ["gpt-4.1", "gpt-4.1-mini", "gpt-4o", "gpt-4o-mini"],
        "requires_api_token": True,
    },
    {
        "id": "qwen",
        "name": "千问",
        "models": ["qwen-max", "qwen-plus", "qwen-turbo", "qwen-long"],
        "requires_api_token": True,
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "requires_api_token": True,
    },
]


def provider_credentials(
    agent: Agent,
    snapshot: dict[str, Any] | None = None,
) -> ProviderCredentials:
    provider = (snapshot or {}).get("model_provider", agent.model_provider)
    if provider == "platform":
        base = settings.openai_api_base
        hostname = (urlsplit(base).hostname or "").lower()
        if "deepseek" in hostname:
            provider = "deepseek"
        elif "dashscope" in hostname or "maas.aliyuncs.com" in hostname:
            provider = "qwen"
        elif hostname == "api.openai.com":
            provider = "openai"
        else:
            provider = "openai-compatible"
        return ProviderCredentials(
            api_base=base,
            api_key=settings.openai_api_key or "",
            provider=provider,
        )
    base = _PROVIDER_BASES.get(provider)
    if base is None:
        raise ModelProviderError(f"Unsupported model provider: {provider}")
    encrypted_key = (snapshot or {}).get(
        "model_api_key_encrypted", agent.model_api_key_encrypted
    )
    if not encrypted_key:
        raise ModelProviderError(
            f"No API token is configured for the {provider} provider"
        )
    return ProviderCredentials(
        api_base=base,
        api_key=decrypt_credential(encrypted_key),
        provider=provider,
    )


def provider_snapshot(agent: Agent) -> dict[str, str | None]:
    return {
        "model_provider": agent.model_provider,
        "model_api_key_encrypted": agent.model_api_key_encrypted,
    }


async def chat_completion_stream(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    credentials: ProviderCredentials | None = None,
) -> AsyncIterator[str]:
    credentials = credentials or ProviderCredentials(
        settings.openai_api_base, settings.openai_api_key or ""
    )
    if not credentials.api_key:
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
    try:
        async with httpx.AsyncClient(timeout=settings.model_request_timeout_seconds) as client:
            async with client.stream(
                "POST",
                f"{credentials.api_base.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {credentials.api_key}", "Content-Type": "application/json"},
                json=payload,
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise ModelProviderError(
                        f"Model provider returned HTTP {response.status_code}: {body[:500]}"
                    )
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
    except httpx.TimeoutException as exc:
        raise ModelProviderError("Model provider request timed out") from exc
    except httpx.RequestError as exc:
        raise ModelProviderError(f"Model provider request failed: {exc}") from exc


def chat_completion(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    credentials: ProviderCredentials | None = None,
) -> dict[str, Any]:
    credentials = credentials or ProviderCredentials(
        settings.openai_api_base, settings.openai_api_key or ""
    )
    if not credentials.api_key:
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

    url = f"{credentials.api_base.rstrip('/')}/chat/completions"
    try:
        response = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {credentials.api_key}",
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
