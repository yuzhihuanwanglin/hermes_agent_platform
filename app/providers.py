import json
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session, object_session

from app.config import settings
from app.credentials import decrypt_credential
from app.model_ref import ModelRef
from app.models import Agent, ModelProvider
from app.observability import audit
from app.redact import public_error_text, vendor_body
from app.webhooks import pin_public_address, url_is_publicly_routable


PLATFORM_PROVIDER_ID = "platform"
DEFAULT_PLATFORM_MODEL = "gpt-4o-mini"
DEFAULT_PROTOCOL = "openai-chat-completions"
ANTHROPIC_PROTOCOL = "anthropic-messages"
# The platform only sends this header, it never negotiates a version. Value = the default the
# vendor's own client sends: anthropic-sdk-python 2.0.0 (released 2026-10-21) sets
# ANTHROPIC_API_VERSION = "2026-10-21" in src/anthropic/_constants.py and attaches it in
# _client.py default_headers (read via Context7 on 2026-12-19, two independent doc queries agreed).
ANTHROPIC_API_VERSION = "2026-10-21"
CAPABILITY_CHAT = "chat"
CAPABILITY_EMBEDDING = "embedding"
PROVIDER_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,59}$")


# Whether a failed call can be proven not to have cost anything. This is the fact the failover
# loop needs: switching vendors after a call the vendor may already have served books the same
# prompt twice, which is the failure mode the marketplace ledger cannot walk back.
SPEND_NONE = "no_spend"
SPEND_UNKNOWN = "unknown"


class ModelProviderError(RuntimeError):
    """A model call that did not produce an answer.

    ``spend`` states whether the platform can prove the vendor was never paid for it. Anything
    raised before a byte is sent is ``SPEND_NONE``; a timeout, a truncation, a 5xx or an
    unparseable success body is ``SPEND_UNKNOWN`` and must not be re-dialled elsewhere.
    ``provider_attempts`` carries the ledger as it stood when the chain stopped, so a caller
    settling a cancelled task can tell a dialled vendor from a skipped one.
    """

    def __init__(
        self,
        message: str,
        *,
        spend: str = SPEND_UNKNOWN,
        status_code: int | None = None,
        attempts: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.spend = spend
        self.status_code = status_code
        self.provider_attempts = attempts


class ProviderRefusal(ModelProviderError):
    """A refusal raised before the prompt left this process, so switching costs nothing extra.

    Every call site of this class is a configuration or capability check; the failover loop reads
    ``spend`` rather than the class, and the class exists so those checks cannot accidentally be
    written with the unknown-spend default.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, spend=SPEND_NONE)


def _spend_for_status(status: int) -> str:
    """A status the vendor actually returned is a refusal it reports as unbilled; a lost request is not.

    Every 4xx and 5xx arrives as a completed answer, so the chain may move on: the request either
    failed validation or the vendor says it did not serve it. 408 and 425 are the two 4xx codes
    whose meaning is "I may have been working on it", and they join the timeouts, dropped reads and
    truncated streams on the unknown side, where a second dial would pay twice for one prompt.
    """
    if status in (408, 425):
        return SPEND_UNKNOWN
    return SPEND_NONE


@dataclass(frozen=True)
class ProviderCredentials:
    api_base: str
    api_key: str
    provider: str = "openai-compatible"
    protocol: str = DEFAULT_PROTOCOL
    provider_id: str = PLATFORM_PROVIDER_ID
    reasoning_pattern: str | None = None
    runtime_provider_ref: str | None = None
    fallback_ids: tuple[str, ...] = ()
    capabilities: tuple[str, ...] = ()
    agent_provider_id: str | None = None
    agent_key_encrypted: str | None = None
    agent_key_version: str | None = None


_BUILTIN_PROVIDERS: dict[str, dict[str, Any]] = {
    PLATFORM_PROVIDER_ID: {
        "name": "平台默认",
        "base_url": None,
        "protocol": DEFAULT_PROTOCOL,
        "models": [DEFAULT_PLATFORM_MODEL],
        "capabilities": ["chat"],
        "reasoning_model_pattern": None,
    },
    "openai": {
        "name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "protocol": DEFAULT_PROTOCOL,
        "models": ["gpt-4.1", "gpt-4.1-mini", "gpt-4o", "gpt-4o-mini"],
        "capabilities": ["chat"],
        "reasoning_model_pattern": r"^(?:o[134](?:-|$)|gpt-(?:5|6)(?:[.-]|$))",
    },
    "qwen": {
        "name": "千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "protocol": DEFAULT_PROTOCOL,
        "models": ["qwen-max", "qwen-plus", "qwen-turbo", "qwen-long"],
        "capabilities": ["chat"],
        "reasoning_model_pattern": r"^(?:qwen4-|qwen3\.(?:6|7|8)-)",
    },
    "deepseek": {
        "name": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "protocol": DEFAULT_PROTOCOL,
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "capabilities": ["chat"],
        "reasoning_model_pattern": r"^deepseek-(?:v4|flash)",
    },
}


# --------------------------------------------------------------------------- #
# Provider Adapter: one wire protocol, registered by name and dispatched by the
# provider row. Adding a vendor with a different request shape means registering
# an adapter here; nothing else in the platform branches on protocol.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class WireAdapter:
    protocol: str
    chat: Callable[..., dict[str, Any]]
    stream: Callable[..., AsyncIterator[str]]
    embedding: Callable[..., list[float]]


_ADAPTERS: dict[str, WireAdapter] = {}


def register_adapter(adapter: WireAdapter) -> None:
    _ADAPTERS[adapter.protocol] = adapter


def supported_protocols() -> tuple[str, ...]:
    return tuple(sorted(_ADAPTERS))


def adapter_for(protocol: str) -> WireAdapter:
    adapter = _ADAPTERS.get(protocol)
    if adapter is None:
        raise ProviderRefusal(
            f"Protocol '{protocol}' has no registered adapter; "
            f"registered protocols: {', '.join(supported_protocols()) or 'none'}"
        )
    return adapter


def row_capabilities(row: ModelProvider) -> tuple[str, ...]:
    return tuple(
        str(capability).strip().lower()
        for capability in (row.capabilities or [])
        if str(capability).strip()
    )


def require_capability(credentials: ProviderCredentials, capability: str) -> None:
    """``model_providers.capabilities`` is a whitelist, and the absence of one is not a refusal.

    An empty declaration means the row has never been described, so the call is allowed through
    unchanged: that is how the pre-existing rows and the credential-free embedding deployment
    (``EMBEDDING_*``, which is not built from a row) keep working. Once a row does declare
    anything, a capability it left out is refused before a single byte is sent.
    """
    declared = tuple(
        str(capability_name).strip().lower()
        for capability_name in (credentials.capabilities or ())
        if str(capability_name).strip()
    )
    if not declared or capability in declared:
        return
    raise ProviderRefusal(
        f"Model provider '{credentials.provider_id}' does not declare the capability "
        f"'{capability}' it needs for this call; the row declares "
        f"{', '.join(declared)} only"
    )


def _platform_wire_label(api_base: str) -> str:
    hostname = (urlsplit(api_base).hostname or "").lower()
    if "deepseek" in hostname:
        return "deepseek"
    if "dashscope" in hostname or "maas.aliyuncs.com" in hostname:
        return "qwen"
    if hostname == "api.openai.com":
        return "openai"
    return "openai-compatible"


def _platform_reasoning_pattern(label: str) -> str | None:
    builtin = _BUILTIN_PROVIDERS.get(label)
    return None if builtin is None else builtin["reasoning_model_pattern"]


def reserved_parameters(parameters: dict[str, Any] | None, drop: set[str]) -> dict[str, Any]:
    return {key: value for key, value in (parameters or {}).items() if key not in drop}


@lru_cache(maxsize=64)
def _compile_reasoning_pattern(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


def supports_reasoning_effort(credentials: ProviderCredentials, model: str) -> bool:
    """Which model names accept ``reasoning_effort`` is vendor knowledge, so it travels with
    the provider row instead of a per-vendor table in code."""
    pattern = (credentials.reasoning_pattern or "").strip()
    if not pattern:
        return False
    try:
        return bool(_compile_reasoning_pattern(pattern).search(model))
    except re.error as exc:
        raise ProviderRefusal(
            f"Provider '{credentials.provider_id}' has an invalid reasoning_model_pattern "
            f"'{pattern}': {exc}"
        ) from exc


def _spend_for_transport_error(exc: httpx.RequestError) -> str:
    """Failures that never handed the request over cost nothing; later ones may have.

    Connect- and pool-stage timeouts, refused sockets and proxy failures all mean the prompt was
    never written to the vendor. A read timeout, a dropped connection mid-response, or a protocol
    error all mean it was, which is exactly when a second dial would double-book the call.
    """
    if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ProxyError)):
        return SPEND_NONE
    return SPEND_UNKNOWN


def _provider_refusal(
    credentials: ProviderCredentials,
    status: int,
    body: str | None,
) -> ModelProviderError:
    """One wording for "the vendor answered and did not accept", with the body screened."""
    return ModelProviderError(
        f"Model provider '{credentials.provider_id}' returned HTTP {status}: "
        f"{vendor_body(body)}",
        spend=_spend_for_status(status),
        status_code=status,
    )


def _transport_failure(credentials: ProviderCredentials, exc: httpx.RequestError) -> ModelProviderError:
    kind = "request timed out" if isinstance(exc, httpx.TimeoutException) else f"request failed: {exc}"
    return ModelProviderError(
        f"Model provider '{credentials.provider_id}' {kind}",
        spend=_spend_for_transport_error(exc),
    )


def _dial_target(
    url: str,
    headers: dict[str, str],
    credentials: ProviderCredentials,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    """Screen the vendor name when the call is actually made, and dial the address that passed.

    ``validate_base_url`` reads only the text an administrator stored, so a name registered as
    public and later pointed at a metadata address would still be dialled there. This is the
    second leg of that screen: resolve once, refuse if the answer is internal, connect to the
    address that was screened -- the same shape the webhook delivery leg uses. The hostname stays on
    the wire as ``Host`` plus the TLS server-name, so the vendor still routes the request and the
    certificate is still checked against the name it was issued for.

    Returns ``(url, headers, request_extensions)``; a refusal happens before a byte is sent.
    """
    target, reason = pin_public_address(
        url, allow_private=settings.model_provider_allow_private_networks
    )
    if target is None:
        # This text travels into the attempt ledger and the tenant-readable task error, so it names
        # the row but never the stored endpoint; the registry on the administrator surface is where
        # an operator reads the base_url itself.
        raise ProviderRefusal(
            f"Model provider '{credentials.provider_id}' endpoint was refused before dialling: "
            f"{reason}. Check the base_url registered for this provider, and set "
            "MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS=true only where the vendor is deliberately a "
            "service inside this network."
        )
    extensions: dict[str, Any] = {}
    if target.sni_hostname:
        extensions["sni_hostname"] = target.sni_hostname
    return target.url, {**headers, **target.headers}, extensions


def _vendor_post(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    credentials: ProviderCredentials,
) -> httpx.Response:
    """One vendor POST, dialed at the screened address and read before the client closes."""
    dial_url, dial_headers, extensions = _dial_target(url, headers, credentials)
    with httpx.Client(timeout=settings.model_request_timeout_seconds) as client:
        request = client.build_request("POST", dial_url, headers=dial_headers, json=payload)
        request.extensions.update(extensions)
        return client.send(request)


def parameters_for_attempt(
    attempt: "ProviderAttempt",
    parameters: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Drop ``reasoning_effort`` before a switch would send it to a vendor that does not take it."""
    if attempt.credentials is None or not parameters or "reasoning_effort" not in parameters:
        return parameters
    if supports_reasoning_effort(attempt.credentials, attempt.model):
        return parameters
    attempt.detail = f"reasoning_effort omitted: {attempt.model} is not matched by provider " \
                     f"'{attempt.provider_id}'"
    return reserved_parameters(parameters, {"reasoning_effort"})


def _openai_chat(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    credentials: ProviderCredentials | None = None,
) -> dict[str, Any]:
    credentials = credentials or _default_credentials()
    if not credentials.api_key:
        raise ProviderRefusal(
            f"No API token for provider '{credentials.provider_id}': set the provider-level "
            "token, the Agent token, or OPENAI_API_KEY for the platform provider"
        )
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt or "You are a helpful assistant."}
        ]
        + list(context or [])
        + [{"role": "user", "content": prompt}],
        **reserved_parameters(parameters, {"model", "messages"}),
    }
    url = f"{credentials.api_base.rstrip('/')}/chat/completions"
    try:
        response = _vendor_post(
            url,
            {
                "Authorization": f"Bearer {credentials.api_key}",
                "Content-Type": "application/json",
            },
            payload,
            credentials,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise _provider_refusal(credentials, exc.response.status_code, exc.response.text) from exc
    except httpx.RequestError as exc:
        raise _transport_failure(credentials, exc) from exc

    data = response.json()
    choices = data.get("choices") or []
    if not choices:
        raise ModelProviderError(
            f"Model provider '{credentials.provider_id}' returned no choices",
            spend=SPEND_UNKNOWN,
        )
    message = choices[0].get("message") or {}
    content = message.get("content")
    if not isinstance(content, str):
        raise ModelProviderError(
            f"Model provider '{credentials.provider_id}' returned no text content",
            spend=SPEND_UNKNOWN,
        )
    usage = data.get("usage") or {}
    return {
        "output": content,
        "model": data.get("model", model),
        "usage": usage,
        "provider": credentials.provider_id,
        "protocol": credentials.protocol,
    }


async def _openai_stream(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    credentials: ProviderCredentials | None = None,
    on_usage: Callable[[dict[str, Any]], None] | None = None,
) -> AsyncIterator[str]:
    credentials = credentials or _default_credentials()
    if not credentials.api_key:
        raise ProviderRefusal(
            f"No API token for provider '{credentials.provider_id}': set the provider-level "
            "token, the Agent token, or OPENAI_API_KEY for the platform provider"
        )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt or "You are a helpful assistant."}
        ]
        + list(context or [])
        + [{"role": "user", "content": prompt}],
        "stream": True,
        **reserved_parameters(parameters, {"model", "messages", "stream", "stream_options"}),
    }
    if on_usage is not None and settings.model_stream_include_usage:
        # An OpenAI-compatible stream carries no counters unless the request asks for the
        # final usage frame, so a booked streamed call would always read back as zero tokens.
        payload["stream_options"] = {"include_usage": True}
    dial_url, dial_headers, dial_extensions = _dial_target(
        f"{credentials.api_base.rstrip('/')}/chat/completions",
        {
            "Authorization": f"Bearer {credentials.api_key}",
            "Content-Type": "application/json",
        },
        credentials,
    )
    try:
        async with httpx.AsyncClient(timeout=settings.model_request_timeout_seconds) as client:
            async with client.stream(
                "POST",
                dial_url,
                headers=dial_headers,
                json=payload,
                extensions=dial_extensions,
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise _provider_refusal(credentials, response.status_code, body)
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if on_usage is not None:
                        # The usage frame is the one frame with no choices, so it has to be read
                        # before the empty-choices guard below skips a frame.
                        reported = chunk.get("usage")
                        if isinstance(reported, dict) and reported:
                            on_usage(reported)
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if content:
                        yield content
                else:
                    raise ModelProviderError(
                        "Model provider stream closed before the [DONE] sentinel; "
                        "the response was truncated",
                        spend=SPEND_UNKNOWN,
                    )
    except httpx.RequestError as exc:
        raise _transport_failure(credentials, exc) from exc


def _openai_embedding(
    text: str,
    credentials: ProviderCredentials | None = None,
    model: str | None = None,
) -> list[float]:
    credentials = credentials or embedding_credentials()
    if not credentials.api_key:
        raise ProviderRefusal(
            "No API token for embeddings: neither EMBEDDING_API_KEY nor OPENAI_API_KEY is "
            f"configured (embedding endpoint: {credentials.api_base})"
        )
    try:
        response = _vendor_post(
            f"{credentials.api_base.rstrip('/')}/embeddings",
            {
                "Authorization": f"Bearer {credentials.api_key}",
                "Content-Type": "application/json",
            },
            {
                "model": model or settings.embedding_model,
                "input": text,
                # The pgvector column width is the contract, so pin it on the request
                # instead of trusting the vendor's default output length.
                "dimensions": settings.embedding_dimensions,
            },
            credentials,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise _provider_refusal(credentials, exc.response.status_code, exc.response.text) from exc
    except httpx.RequestError as exc:
        raise _transport_failure(credentials, exc) from exc

    data = response.json().get("data") or []
    embedding = data[0].get("embedding") if data else None
    expected = settings.embedding_dimensions
    if (
        not isinstance(embedding, list)
        or len(embedding) != expected
        or any(not isinstance(value, (int, float)) for value in embedding)
    ):
        actual = len(embedding) if isinstance(embedding, list) else "none"
        raise ModelProviderError(
            f"Embedding provider '{credentials.provider_id}' returned {actual} value(s), "
            f"expected {expected} (EMBEDDING_DIMENSIONS must equal the pgvector width of "
            "memory_entries.embedding; a different width needs a column migration and a "
            "one-off re-embed run)",
            spend=SPEND_UNKNOWN,
        )
    return [float(value) for value in embedding]


register_adapter(WireAdapter(DEFAULT_PROTOCOL, _openai_chat, _openai_stream, _openai_embedding))


# --------------------------------------------------------------------------- #
# Second wire protocol: the Messages shape. System prompt is a top-level field,
# max_tokens is mandatory, the token is an ``x-api-key`` header, and there is no
# embeddings endpoint at all. Nothing outside this adapter knows the protocol.
# --------------------------------------------------------------------------- #


def _anthropic_headers(credentials: ProviderCredentials) -> dict[str, str]:
    return {
        "x-api-key": credentials.api_key,
        "anthropic-version": ANTHROPIC_API_VERSION,
        "Content-Type": "application/json",
    }


def _anthropic_payload(
    model: str,
    prompt: str,
    system_prompt: str,
    parameters: dict[str, Any] | None,
    context: list[dict[str, str]] | None,
    stream: bool,
) -> dict[str, Any]:
    """Split an OpenAI-shaped conversation into the Messages request body.

    The system prompt is the substantive difference between the two protocols: it is a
    top-level string here, so any system turn the caller packed into ``context`` is folded
    into it rather than sent as a message the endpoint would reject.
    """
    system_blocks = [block for block in [(system_prompt or "").strip()] if block]
    messages: list[dict[str, str]] = []
    for entry in context or []:
        role = str(entry.get("role") or "").strip().lower()
        content = str(entry.get("content") or "")
        if role == "system":
            if content.strip():
                system_blocks.append(content.strip())
        else:
            messages.append(
                {"role": "assistant" if role == "assistant" else "user", "content": content}
            )
    messages.append({"role": "user", "content": prompt})
    reserved = {"model", "messages", "system"} | ({"stream"} if stream else set())
    payload: dict[str, Any] = {
        # max_tokens has no server-side default on this protocol, so a caller that never
        # configured one still gets a bounded answer instead of a 400.
        "max_tokens": settings.model_default_max_tokens,
        **reserved_parameters(parameters, reserved),
        "model": model,
        "messages": messages,
    }
    payload["system"] = "\n\n".join(system_blocks) or "You are a helpful assistant."
    if stream:
        payload["stream"] = True
    return payload


def _anthropic_text(content: Any) -> str | None:
    """Concatenate the ``text`` blocks of a response; other block types are not answer body."""
    if not isinstance(content, list):
        return None
    blocks = [
        block.get("text")
        for block in content
        if isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    ]
    return "".join(blocks) if blocks else None


def _token_count(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _anthropic_usage(usage: Any) -> dict[str, int]:
    """Map the vendor's token counters onto the names the platform already books.

    ``app/execution.py`` sums whatever keys the result carries into ``tasks.result.usage``, so
    the Messages names would have created a second, unmatched shape in the task ledger.
    """
    if not isinstance(usage, dict):
        return {}
    prompt_tokens = _token_count(usage.get("input_tokens"))
    completion_tokens = _token_count(usage.get("output_tokens"))
    if not prompt_tokens and not completion_tokens:
        return {}
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }


def _anthropic_messages_url(api_base: str) -> str:
    """Join the Messages endpoint once, whichever base-url convention the row follows.

    The vendor's canonical form is a bare host with the version segment appended here, while
    consoles commonly publish the versioned prefix ending in ``/v1``; blindly appending to such a
    base dials ``/v1/v1/messages``, and the resulting 404 is absorbed by the fallback chain instead
    of surfacing the wiring mistake.
    """
    base = api_base.rstrip("/")
    return f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"


def _anthropic_chat(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    credentials: ProviderCredentials | None = None,
) -> dict[str, Any]:
    credentials = credentials or _default_credentials()
    if not credentials.api_key:
        raise ProviderRefusal(
            f"No API token for provider '{credentials.provider_id}': set the provider-level "
            "token or the Agent token for this Messages-protocol vendor"
        )
    payload = _anthropic_payload(model, prompt, system_prompt, parameters, context, stream=False)
    url = _anthropic_messages_url(credentials.api_base)
    try:
        response = _vendor_post(url, _anthropic_headers(credentials), payload, credentials)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise _provider_refusal(credentials, exc.response.status_code, exc.response.text) from exc
    except httpx.RequestError as exc:
        raise _transport_failure(credentials, exc) from exc

    data = response.json()
    content = _anthropic_text(data.get("content"))
    if content is None:
        raise ModelProviderError(
            f"Model provider '{credentials.provider_id}' returned no text content blocks over "
            f"protocol '{credentials.protocol}'"
        )
    return {
        "output": content,
        "model": data.get("model", model),
        "usage": _anthropic_usage(data.get("usage")),
        "provider": credentials.provider_id,
        "protocol": credentials.protocol,
    }


async def _anthropic_stream(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    credentials: ProviderCredentials | None = None,
    on_usage: Callable[[dict[str, Any]], None] | None = None,
) -> AsyncIterator[str]:
    credentials = credentials or _default_credentials()
    if not credentials.api_key:
        raise ProviderRefusal(
            f"No API token for provider '{credentials.provider_id}': set the provider-level "
            "token or the Agent token for this Messages-protocol vendor"
        )
    payload = _anthropic_payload(model, prompt, system_prompt, parameters, context, stream=True)
    url = _anthropic_messages_url(credentials.api_base)
    dial_url, dial_headers, dial_extensions = _dial_target(
        url, _anthropic_headers(credentials), credentials
    )
    completed = False
    try:
        async with httpx.AsyncClient(timeout=settings.model_request_timeout_seconds) as client:
            async with client.stream(
                "POST",
                dial_url,
                headers=dial_headers,
                json=payload,
                extensions=dial_extensions,
            ) as response:
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise _provider_refusal(credentials, response.status_code, body)
                event = ""
                async for line in response.aiter_lines():
                    line = line.strip()
                    if line.startswith("event:"):
                        event = line[6:].strip()
                        continue
                    if not line.startswith("data:"):
                        continue
                    try:
                        chunk = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        event = ""
                        continue
                    kind = event or str(chunk.get("type") or "")
                    event = ""
                    if on_usage is not None:
                        # This protocol reports the input counters inside message_start and the
                        # output counters on message_delta, so both frames feed one accumulator.
                        reported = chunk.get("usage")
                        if kind == "message_start":
                            message = chunk.get("message") or {}
                            reported = message.get("usage")
                        if isinstance(reported, dict) and reported:
                            on_usage(reported)
                    if kind == "content_block_delta":
                        delta = chunk.get("delta") or {}
                        # Only text_delta is answer body: reasoning deltas belong to the
                        # vendor's scratchpad and must never reach the client stream.
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            yield delta["text"]
                    elif kind == "message_stop":
                        completed = True
                        break
                    elif kind == "error":
                        error = chunk.get("error") or {}
                        raise ModelProviderError(
                            f"Model provider '{credentials.provider_id}' streamed an error over "
                            f"protocol '{credentials.protocol}': "
                            f"{error.get('type') or 'unknown'} {error.get('message') or ''}".strip()
                        )
                if not completed:
                    raise ModelProviderError(
                        f"Model provider '{credentials.provider_id}' stream over protocol "
                        f"'{credentials.protocol}' closed before the message_stop event; "
                        "the response was truncated"
                    )
    except httpx.RequestError as exc:
        raise _transport_failure(credentials, exc) from exc


def _anthropic_embedding(
    text: str,
    credentials: ProviderCredentials | None = None,
    model: str | None = None,
) -> list[float]:
    """The Messages protocol has no embeddings endpoint, and this platform does not improvise one.

    Falling back to another vendor here would silently re-point a caller's memory vectors at
    whichever deployment happens to serve chat, which is the opposite of the independent
    ``EMBEDDING_*`` deployment the vector layer is built on.
    """
    credentials = credentials or _default_credentials()
    raise ProviderRefusal(
        f"Model provider '{credentials.provider_id}' speaks protocol "
        f"'{credentials.protocol}', which exposes no embeddings endpoint, so it cannot serve "
        "memory vectors. Embeddings answer to their own deployment keys: set EMBEDDING_API_BASE, "
        "EMBEDDING_API_KEY and EMBEDDING_MODEL, or point this call at a provider row whose "
        "protocol supports /embeddings"
    )


register_adapter(WireAdapter(ANTHROPIC_PROTOCOL, _anthropic_chat, _anthropic_stream, _anthropic_embedding))


def _default_credentials() -> ProviderCredentials:
    base = settings.openai_api_base
    label = _platform_wire_label(base)
    return ProviderCredentials(
        api_base=base,
        api_key=settings.openai_api_key or "",
        provider=label,
        provider_id=PLATFORM_PROVIDER_ID,
        reasoning_pattern=_platform_reasoning_pattern(label),
    )


def embedding_credentials() -> ProviderCredentials:
    """Memory vectors answer to their own deployment keys, so the embedding vendor can be
    a different one from the vendor serving chat without touching the Agent's credentials."""
    base = (settings.embedding_api_base or "").strip() or settings.openai_api_base
    api_key = (settings.embedding_api_key or "").strip() or (settings.openai_api_key or "")
    label = _platform_wire_label(base)
    return ProviderCredentials(
        api_base=base,
        api_key=api_key,
        provider=label,
        provider_id=PLATFORM_PROVIDER_ID,
        reasoning_pattern=_platform_reasoning_pattern(label),
    )


# --------------------------------------------------------------------------- #
# Registry access: the model_providers table holds what an operator configured,
# and ``_BUILTIN_PROVIDERS`` supplies the rest as a read-only view.
# --------------------------------------------------------------------------- #


def builtin_ids() -> tuple[str, ...]:
    return tuple(_BUILTIN_PROVIDERS)


def _builtin_view(provider_id: str) -> ModelProvider | None:
    """Transient view of a built-in vendor that has no registry row yet.

    Never added to a session: reading the registry must not write to it (N-6).
    """
    definition = _BUILTIN_PROVIDERS.get(provider_id)
    if definition is None:
        return None
    return ModelProvider(
        id=provider_id,
        name=definition["name"],
        base_url=definition["base_url"],
        protocol=definition["protocol"],
        models=list(definition["models"]),
        capabilities=list(definition["capabilities"]),
        reasoning_model_pattern=definition["reasoning_model_pattern"],
        enabled=True,
    )


def effective_models(row: ModelProvider) -> list[str]:
    """The models a vendor answers for: its own declaration, or the built-in default."""
    declared = [str(model).strip() for model in (row.models or []) if str(model).strip()]
    if declared:
        return declared
    definition = _BUILTIN_PROVIDERS.get(row.id)
    if definition is None:
        return []
    return [str(model) for model in definition["models"]]


def resolve_provider(db: Session, provider_id: str) -> ModelProvider:
    requested = (provider_id or "").strip()
    if not requested:
        raise ProviderRefusal(
            f"Provider identifier is empty: built-in providers are "
            f"{', '.join(builtin_ids())} plus any row in model_providers"
        )
    row = db.get(ModelProvider, requested)
    if row is None:
        row = _builtin_view(requested)
    if row is None:
        raise ProviderRefusal(
            f"Unsupported model provider: '{requested}' is not a row in model_providers "
            f"and is not built in ({', '.join(builtin_ids())})"
        )
    return row


def resolve_provider_for_write(db: Session, provider_id: str) -> ModelProvider:
    """Resolve for an admin write: a built-in without a row joins the session so the write
    lands on a real row, keeping the insert on the write path instead of a read."""
    row = resolve_provider(db, provider_id)
    if object_session(row) is None:
        db.add(row)
    return row


def list_providers(db: Session) -> list[ModelProvider]:
    rows = db.query(ModelProvider).order_by(ModelProvider.id.asc()).all()
    present = {row.id for row in rows}
    missing = [
        view
        for view in (_builtin_view(provider_id) for provider_id in _BUILTIN_PROVIDERS)
        if view is not None and view.id not in present
    ]
    return sorted([*rows, *missing], key=lambda row: row.id)


def known_provider_labels(db: Session) -> set[str]:
    """Every Hermes Provider id the model reference parser may recognise, built-ins included.

    ``list_providers`` already merges the registry rows with the read-only built-in views, so a
    caller that rejects an unknown segment and a caller that splits a reference cannot disagree.
    """
    return {row.id for row in list_providers(db)}


def model_catalog_refs(db: Session) -> list[ModelRef]:
    """The model catalog, derived from the vendor rows so the list has exactly one source.

    Every enabled row contributes ``<row.id>/<model>`` for each declared model plus its
    default. Nothing else in the platform keeps a copy of this list.
    """
    refs: list[ModelRef] = []
    seen: set[str] = set()
    for row in list_providers(db):
        if not row.enabled:
            continue
        names = effective_models(row)
        default = str(row.default_model or "").strip()
        if default and default not in names:
            names.append(default)
        for name in names:
            ref = ModelRef(row.id, name)
            if ref.text not in seen:
                seen.add(ref.text)
                refs.append(ref)
    return refs


def provider_options(db: Session) -> list[dict[str, Any]]:
    """The vendors a tenant may choose, and nothing about how the platform reaches them.

    The route serving this is key-gated like every other ``/v1`` surface, and the payload still
    stops at the choice itself: the endpoint, protocol, credential state and fallback chain belong
    to ``ModelProviderOut`` on the administrator surface, where every route is admin-gated.
    """
    return [
        {
            "id": row.id,
            "name": row.name or row.id,
            "models": effective_models(row),
            "capabilities": list(row.capabilities or []),
            "enabled": bool(row.enabled),
        }
        for row in list_providers(db)
    ]


def provider_snapshot(agent: Agent) -> dict[str, str | None]:
    return {
        "model_provider": agent.model_provider,
        "model_api_key_encrypted": agent.model_api_key_encrypted,
        "model_api_key_version": agent.model_api_key_version,
    }


def credentials_for_row(
    db: Session,
    row: ModelProvider,
    agent_key_encrypted: str | None = None,
    agent_key_version: str | None = None,
) -> ProviderCredentials:
    if not row.enabled:
        raise ProviderRefusal(f"Model provider '{row.id}' is disabled")
    protocol = (row.protocol or DEFAULT_PROTOCOL).strip()
    if protocol not in _ADAPTERS:
        raise ProviderRefusal(
            f"Model provider '{row.id}' declares protocol '{protocol}', which has no "
            f"registered adapter (registered: {', '.join(supported_protocols()) or 'none'})"
        )
    fallback_ids = tuple(str(value).strip() for value in (row.fallback_providers or []) if str(value).strip())
    if row.id == PLATFORM_PROVIDER_ID:
        credentials = _default_credentials()
        base = row.base_url or credentials.api_base
        # The platform provider takes its token from OPENAI_API_KEY; an Agent-typed token is
        # always a blob bound to a vendor row, so it is deliberately not consulted here.
        return ProviderCredentials(
            api_base=base,
            api_key=credentials.api_key,
            provider=_platform_wire_label(base),
            protocol=protocol,
            provider_id=row.id,
            reasoning_pattern=(
                row.reasoning_model_pattern
                if row.reasoning_model_pattern is not None
                else credentials.reasoning_pattern
            ),
            runtime_provider_ref=row.runtime_provider_ref,
            fallback_ids=fallback_ids,
            capabilities=row_capabilities(row),
        )
    base = (row.base_url or "").strip()
    if not base:
        raise ProviderRefusal(
            f"Model provider '{row.id}' has no base_url; an administrator must set the "
            "vendor endpoint before this provider can be selected"
        )
    encrypted = agent_key_encrypted or row.api_key_encrypted
    # The version is a property of the blob, not of the row it is stored on: an Agent token that
    # predates a rotation decrypts under the key it was written with.
    key_version = agent_key_version if agent_key_encrypted else row.api_key_version
    if not encrypted:
        raise ProviderRefusal(
            f"No API token for provider '{row.id}': neither the Agent token "
            "(agents.model_api_key_encrypted) nor the provider token "
            "(model_providers.api_key_encrypted) is configured"
        )
    return ProviderCredentials(
        api_base=base,
        api_key=decrypt_credential(encrypted, key_version),
        provider=row.id,
        protocol=protocol,
        provider_id=row.id,
        reasoning_pattern=row.reasoning_model_pattern,
        runtime_provider_ref=row.runtime_provider_ref,
        fallback_ids=fallback_ids,
        capabilities=row_capabilities(row),
    )


def provider_credentials(
    db: Session,
    agent: Agent,
    snapshot: dict[str, Any] | None = None,
    provider_id: str | None = None,
) -> ProviderCredentials:
    # An explicit provider comes from a routing rule and outranks the Agent's own choice, but
    # it never unlocks the Agent token: that stays bound to the provider it was typed for.
    requested = provider_id or (snapshot or {}).get("model_provider", agent.model_provider)
    row = resolve_provider(db, requested or PLATFORM_PROVIDER_ID)
    agent_provider_id = agent.model_provider or PLATFORM_PROVIDER_ID
    # The blob travels with the credentials even when this row is not its owner, because a
    # fallback chain can route back to the Agent's own provider; attempt_chain is the step that
    # spends it, and only for the provider the token was typed for.
    stored = (snapshot or {}).get("model_api_key_encrypted", agent.model_api_key_encrypted)
    stored_version = (snapshot or {}).get("model_api_key_version", agent.model_api_key_version)
    owns = row.id != PLATFORM_PROVIDER_ID and agent_provider_id == row.id
    agent_key = stored if owns else None
    agent_key_version = stored_version if owns else None
    return replace(
        credentials_for_row(db, row, agent_key, agent_key_version),
        agent_provider_id=agent_provider_id,
        agent_key_encrypted=stored,
        agent_key_version=stored_version,
    )


# --------------------------------------------------------------------------- #
# Failover: the primary attempt plus the provider row's ordered fallback list.
# --------------------------------------------------------------------------- #


@dataclass
class ProviderAttempt:
    provider_id: str
    model: str
    credentials: ProviderCredentials | None = None
    outcome: str = "pending"
    detail: str | None = None


def attempt_chain(db: Session, primary: ProviderCredentials, model: str) -> list[ProviderAttempt]:
    chain = [ProviderAttempt(primary.provider_id, model, primary)]
    for provider_id in primary.fallback_ids:
        if provider_id == primary.provider_id:
            continue
        try:
            row = resolve_provider(db, provider_id)
            if not row.enabled:
                chain.append(ProviderAttempt(provider_id, model, detail=f"provider '{provider_id}' is disabled", outcome="skipped"))
                continue
            declared = row_capabilities(row)
            if declared and CAPABILITY_CHAT not in declared:
                chain.append(
                    ProviderAttempt(
                        provider_id,
                        model,
                        detail=(
                            f"provider '{provider_id}' declares capabilities {', '.join(declared)}, "
                            f"which does not include '{CAPABILITY_CHAT}', so a switch here would "
                            "be refused before dialling"
                        ),
                        outcome="skipped",
                    )
                )
                continue
            candidate = _fallback_model(row, model)
            if candidate is None:
                chain.append(
                    ProviderAttempt(
                        provider_id,
                        model,
                        detail=(
                            f"provider '{provider_id}' lists neither model '{model}' nor a "
                            "default_model, so no model mapping exists for the switch"
                        ),
                        outcome="skipped",
                    )
                )
                continue
            # Only the Agent's own provider may reuse the Agent token, and it is reused as the
            # stored blob (never as the decrypted primary key) so it stays bound to that vendor.
            owns = provider_id == primary.agent_provider_id
            agent_key = primary.agent_key_encrypted if owns else None
            agent_key_version = primary.agent_key_version if owns else None
            chain.append(
                ProviderAttempt(
                    provider_id,
                    candidate,
                    credentials_for_row(db, row, agent_key, agent_key_version),
                )
            )
        except ModelProviderError as exc:
            chain.append(ProviderAttempt(provider_id, model, detail=str(exc), outcome="skipped"))
    return chain


def _fallback_model(row: ModelProvider, model: str) -> str | None:
    listed = [str(value) for value in (row.models or [])]
    if model in listed:
        return model
    return (row.default_model or "").strip() or None


@dataclass
class AttemptLedger:
    """Per-attempt attribution kept alongside the result so usage stays billed to the
    provider that actually answered, and skipped fallbacks stay visible."""

    attempts: list[ProviderAttempt] = field(default_factory=list)

    def as_dict(self) -> list[dict[str, Any]]:
        return [
            {
                "provider": attempt.provider_id,
                "model": attempt.model,
                "outcome": attempt.outcome,
                **({"detail": attempt.detail} if attempt.detail else {}),
            }
            for attempt in self.attempts
        ]


def _summarise(ledger: AttemptLedger) -> str:
    return "; ".join(
        f"{attempt.provider_id}/{attempt.model}={attempt.outcome}"
        + (f" ({attempt.detail})" if attempt.detail else "")
        for attempt in ledger.attempts
    )


def chat_completion(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    credentials: ProviderCredentials | None = None,
) -> dict[str, Any]:
    credentials = credentials or _default_credentials()
    require_capability(credentials, CAPABILITY_CHAT)
    adapter = adapter_for(credentials.protocol)
    return adapter.chat(
        model=model,
        prompt=prompt,
        system_prompt=system_prompt,
        parameters=parameters,
        context=context,
        credentials=credentials,
    )


async def chat_completion_stream(
    model: str,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    credentials: ProviderCredentials | None = None,
    on_usage: Callable[[dict[str, Any]], None] | None = None,
) -> AsyncIterator[str]:
    credentials = credentials or _default_credentials()
    require_capability(credentials, CAPABILITY_CHAT)
    adapter = adapter_for(credentials.protocol)
    async for chunk in adapter.stream(
        model=model,
        prompt=prompt,
        system_prompt=system_prompt,
        parameters=parameters,
        context=context,
        credentials=credentials,
        on_usage=on_usage,
    ):
        yield chunk


def create_embedding(
    text: str,
    credentials: ProviderCredentials | None = None,
    model: str | None = None,
) -> list[float]:
    # Memory vectors are a separate deployment: an unqualified call must not inherit the
    # chat vendor's endpoint and token.
    credentials = credentials or embedding_credentials()
    require_capability(credentials, CAPABILITY_EMBEDDING)
    adapter = adapter_for(credentials.protocol)
    return adapter.embedding(text=text, credentials=credentials, model=model)


def model_attempts(
    db: Session,
    agent: Agent,
    snapshot: dict[str, Any] | None,
    model: str,
    provider_id: str | None = None,
) -> tuple[ProviderCredentials, list[ProviderAttempt]]:
    credentials = provider_credentials(db, agent, snapshot, provider_id)
    return credentials, attempt_chain(db, credentials, model)


def _skip_remaining(pending: list[ProviderAttempt], start: int) -> None:
    """Mark the un-dialled tail of a chain so the ledger shows why nothing after it ran."""
    for attempt in pending[start:]:
        attempt.outcome = "skipped"
        attempt.detail = "not dialled because the task was cancelled before this point"


def chat_completion_with_failover(
    db: Session,
    chain: list[ProviderAttempt],
    *,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    cancelled_check: Callable[[], bool] | None = None,
) -> tuple[dict[str, Any], AttemptLedger]:
    ledger = AttemptLedger(list(chain))
    pending = [attempt for attempt in ledger.attempts if attempt.credentials is not None]
    for index, attempt in enumerate(pending):
        if index and cancelled_check is not None and cancelled_check():
            _skip_remaining(pending, index)
            raise ModelProviderError(
                f"The task was cancelled, so provider {index + 1}/{len(pending)} "
                f"({attempt.provider_id}/{attempt.model}) and the rest of the chain were not "
                f"dialled: {_summarise(ledger)}",
                spend=SPEND_NONE,
                attempts=ledger.as_dict(),
            )
        try:
            result = chat_completion(
                model=attempt.model,
                prompt=prompt,
                system_prompt=system_prompt,
                parameters=parameters_for_attempt(attempt, parameters),
                context=context,
                credentials=attempt.credentials,
            )
        except ModelProviderError as exc:
            attempt.outcome = "failed" if exc.spend == SPEND_NONE else "unknown"
            attempt.detail = str(exc)
            if exc.spend == SPEND_UNKNOWN and index + 1 < len(pending):
                # The vendor may have served this call before it failed, so the next provider in
                # the chain would be paid a second time for one prompt. Stopping here keeps the
                # ledger honest at the cost of one unavailable answer, which is the trade the
                # marketplace booking rule asks for.
                audit(
                    "model_provider_failover_stopped",
                    provider=attempt.provider_id,
                    withheld=pending[index + 1].provider_id,
                    detail=public_error_text(exc),
                )
                raise ModelProviderError(
                    f"Provider attempt {index + 1}/{len(pending)} "
                    f"({attempt.provider_id}/{attempt.model}) ended with an unknown outcome, so "
                    f"no further provider was dialled; the call may need reconciling against "
                    f"'{attempt.provider_id}': {_summarise(ledger)}",
                    spend=SPEND_UNKNOWN,
                    attempts=ledger.as_dict(),
                ) from exc
            if index + 1 >= len(pending):
                raise ModelProviderError(
                    f"All {len(pending)} provider attempt(s) failed: {_summarise(ledger)}",
                    spend=exc.spend,
                    attempts=ledger.as_dict(),
                ) from exc
            audit(
                "model_provider_failover",
                from_provider=attempt.provider_id,
                to_provider=pending[index + 1].provider_id,
                detail=public_error_text(exc),
            )
            continue
        attempt.outcome = "succeeded"
        result["provider_attempts"] = ledger.as_dict()
        return result, ledger
    raise ModelProviderError(f"No usable provider attempt: {_summarise(ledger)}")


async def chat_completion_stream_with_failover(
    db: Session,
    chain: list[ProviderAttempt],
    *,
    prompt: str,
    system_prompt: str = "",
    parameters: dict[str, Any] | None = None,
    context: list[dict[str, str]] | None = None,
    on_attempt: Callable[[AttemptLedger], None] | None = None,
    on_usage: Callable[[dict[str, Any]], None] | None = None,
    cancelled_check: Callable[[], bool] | None = None,
) -> AsyncIterator[str]:
    ledger = AttemptLedger(list(chain))
    pending = [attempt for attempt in ledger.attempts if attempt.credentials is not None]
    for index, attempt in enumerate(pending):
        if index and cancelled_check is not None and cancelled_check():
            _skip_remaining(pending, index)
            if on_attempt:
                on_attempt(ledger)
            raise ModelProviderError(
                f"The task was cancelled, so provider {index + 1}/{len(pending)} "
                f"({attempt.provider_id}/{attempt.model}) and the rest of the chain were not "
                f"dialled: {_summarise(ledger)}",
                spend=SPEND_NONE,
                attempts=ledger.as_dict(),
            )
        emitted = False
        try:
            async for chunk in chat_completion_stream(
                model=attempt.model,
                prompt=prompt,
                system_prompt=system_prompt,
                parameters=parameters_for_attempt(attempt, parameters),
                context=context,
                credentials=attempt.credentials,
                on_usage=on_usage,
            ):
                emitted = True
                yield chunk
        except ModelProviderError as exc:
            attempt.outcome = "failed" if exc.spend == SPEND_NONE else "unknown"
            attempt.detail = str(exc)
            # A switch after the first chunk would interleave two vendors' partial answers
            # in one client-visible stream, so only a clean start may move on. An unknown spend
            # stops the chain for the same reason the non-stream path does: the next provider
            # would be dialled for a prompt the current one may already have served.
            stop_reason = (
                ", output was already streamed so no switch is possible" if emitted
                else ", the call ended with an unknown outcome so no further provider was dialled"
                if exc.spend == SPEND_UNKNOWN
                else ", no further attempt is configured"
                if index + 1 >= len(pending)
                else ""
            )
            if emitted or exc.spend == SPEND_UNKNOWN or index + 1 >= len(pending):
                if exc.spend == SPEND_UNKNOWN and not emitted and index + 1 < len(pending):
                    audit(
                        "model_provider_failover_stopped",
                        provider=attempt.provider_id,
                        withheld=pending[index + 1].provider_id,
                        detail=public_error_text(exc),
                    )
                raise ModelProviderError(
                    f"Provider attempt {index + 1}/{len(pending)} "
                    f"({attempt.provider_id}/{attempt.model}) failed"
                    + stop_reason
                    + f": {_summarise(ledger)}",
                    spend=exc.spend,
                    attempts=ledger.as_dict(),
                ) from exc
            audit(
                "model_provider_failover",
                from_provider=attempt.provider_id,
                to_provider=pending[index + 1].provider_id,
                detail=public_error_text(exc),
            )
            if on_attempt:
                on_attempt(ledger)
            continue
        attempt.outcome = "succeeded"
        if on_attempt:
            on_attempt(ledger)
        return


def validate_base_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https"):
        raise ProviderRefusal(f"Provider base_url scheme '{parts.scheme or 'none'}' is not http or https")
    if not parts.hostname:
        raise ProviderRefusal("Provider base_url has no host")
    if parts.username or parts.password:
        raise ProviderRefusal("Provider base_url must not embed credentials")
    # The platform dials this URL with an administrator's vendor token attached, so an address
    # that points back inside the deployment is both a request-smuggling surface and a way to
    # make the API present an internal service to a caller. Same screen the webhook path uses.
    if not settings.model_provider_allow_private_networks and not url_is_publicly_routable(value):
        raise ProviderRefusal(
            f"Provider base_url '{parts.hostname}' resolves inside this network: address literals "
            "in private, loopback, link-local or reserved ranges are refused, as is any "
            "localhost name. Set MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS=true only for a deployment "
            "whose vendor endpoint is deliberately internal."
        )
    return value.strip().rstrip("/")


def validate_provider_id(value: str) -> str:
    provider_id = (value or "").strip()
    if not PROVIDER_ID_PATTERN.fullmatch(provider_id):
        raise ModelProviderError(
            f"Provider id '{provider_id}' is invalid: use 1-60 characters of lowercase "
            "letters, digits, '_' or '-', starting with a letter or digit"
        )
    return provider_id
