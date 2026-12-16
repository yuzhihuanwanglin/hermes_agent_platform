from unittest.mock import patch

import httpx

from app.providers import ProviderCredentials, chat_completion, create_embedding


def test_chat_completion_calls_openai_compatible_api(monkeypatch):
    monkeypatch.setattr("app.providers.settings.openai_api_key", "test-key")
    monkeypatch.setattr("app.providers.settings.openai_api_base", "https://models.example/v1")

    provider_response = httpx.Response(
        200,
        json={
            "model": "test-model",
            "choices": [{"message": {"content": "Hello from model"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
        },
        request=httpx.Request("POST", "https://models.example/v1/chat/completions"),
    )

    with patch("app.providers.httpx.post", return_value=provider_response) as post:
        result = chat_completion(
            model="test-model",
            prompt="Say hello",
            system_prompt="Be concise",
            parameters={
                "temperature": 0.2,
                "reasoning_effort": "max",
                "model": "override",
                "messages": [],
            },
            context=[{"role": "assistant", "content": "Remember this"}],
        )

    assert result["output"] == "Hello from model"
    assert result["usage"]["total_tokens"] == 7
    payload = post.call_args.kwargs["json"]
    assert payload["model"] == "test-model"
    assert payload["messages"][-1]["content"] == "Say hello"
    assert payload["temperature"] == 0.2
    assert payload["reasoning_effort"] == "max"


def test_chat_completion_uses_selected_agent_provider_credentials(monkeypatch):
    provider_response = httpx.Response(
        200,
        json={
            "model": "qwen-plus",
            "choices": [{"message": {"content": "Hello from Qwen"}}],
            "usage": {},
        },
        request=httpx.Request(
            "POST",
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        ),
    )
    credentials = ProviderCredentials(
        api_base="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key="agent-private-token",
    )

    with patch("app.providers.httpx.post", return_value=provider_response) as post:
        result = chat_completion(
            model="qwen-plus",
            prompt="Say hello",
            credentials=credentials,
        )

    assert result["output"] == "Hello from Qwen"
    assert post.call_args.args[0] == (
        "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    )
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer agent-private-token"


def test_create_embedding_calls_openai_compatible_api(monkeypatch):
    monkeypatch.setattr("app.providers.settings.openai_api_key", "test-key")
    monkeypatch.setattr("app.providers.settings.openai_api_base", "https://models.example/v1")
    monkeypatch.setattr("app.providers.settings.embedding_model", "embedding-model")
    vector = [0.25] * 1536
    provider_response = httpx.Response(
        200,
        json={"data": [{"embedding": vector}]},
        request=httpx.Request("POST", "https://models.example/v1/embeddings"),
    )

    with patch("app.providers.httpx.post", return_value=provider_response) as post:
        result = create_embedding("A stable user preference")

    assert result == vector
    assert post.call_args.kwargs["json"] == {
        "model": "embedding-model",
        "input": "A stable user preference",
    }
