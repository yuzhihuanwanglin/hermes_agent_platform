from unittest.mock import patch

import httpx

from app.providers import chat_completion, create_embedding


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
            parameters={"temperature": 0.2, "model": "override", "messages": []},
            context=[{"role": "assistant", "content": "Remember this"}],
        )

    assert result["output"] == "Hello from model"
    assert result["usage"]["total_tokens"] == 7
    payload = post.call_args.kwargs["json"]
    assert payload["model"] == "test-model"
    assert payload["messages"][-1]["content"] == "Say hello"
    assert payload["temperature"] == 0.2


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
