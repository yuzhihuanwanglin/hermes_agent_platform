from unittest.mock import patch

import httpx

from app.webhooks import deliver_webhook, validate_webhook_url


def test_webhook_signature_and_delivery():
    response = httpx.Response(
        200,
        request=httpx.Request("POST", "https://example.com/task"),
    )
    with patch("app.webhooks.httpx.post", return_value=response) as post:
        delivered = deliver_webhook(
            "https://example.com/task",
            {"task_id": "task-1", "status": "succeeded"},
            secret="secret",
        )

    assert delivered is True
    assert post.call_args.kwargs["headers"]["X-Hermes-Signature"].startswith("sha256=")


def test_webhook_rejects_private_targets():
    assert validate_webhook_url("https://example.com/callback") is True
    assert validate_webhook_url("http://127.0.0.1/callback") is False
    assert validate_webhook_url("http://10.0.0.1/callback") is False
    assert validate_webhook_url("ftp://example.com/callback") is False
