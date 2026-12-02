from __future__ import annotations

import json

import httpx
import pytest

from app.ai_platform.provider_adapters import (
    OpenAICompatibleAdapter,
    ProviderAuthenticationError,
    ProviderCompletionRequest,
    ProviderExecutionError,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderUnavailableError,
)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_sends_chat_completion_and_parses_usage() -> None:
    observed: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        observed["url"] = str(request.url)
        observed["authorization"] = request.headers.get("Authorization")
        observed["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test-123",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "{\"ok\":true}"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 8,
                    "total_tokens": 20,
                },
            },
        )

    adapter = OpenAICompatibleAdapter(transport=httpx.MockTransport(handler))
    request = ProviderCompletionRequest(
        base_url="https://provider.example/v1/",
        api_key="sk-test-secret",
        model_code="compatible-model",
        messages=[{"role": "user", "content": "hello"}],
        parameters={"temperature": 0.2, "stream": True, "model": "must-be-overridden"},
    )

    completion = await adapter.complete(request)

    assert observed["url"] == "https://provider.example/v1/chat/completions"
    assert observed["authorization"] == "Bearer sk-test-secret"
    assert observed["body"] == {
        "temperature": 0.2,
        "model": "compatible-model",
        "messages": [{"role": "user", "content": "hello"}],
    }
    assert completion.content == "{\"ok\":true}"
    assert completion.usage == {
        "prompt_tokens": 12,
        "completion_tokens": 8,
        "total_tokens": 20,
    }
    assert completion.request_id == "chatcmpl-test-123"
    assert completion.finish_reason == "stop"
    assert "sk-test-secret" not in repr(request)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "error_type", "error_code", "retryable"),
    [
        (401, ProviderAuthenticationError, "PROVIDER_AUTHENTICATION_FAILED", False),
        (403, ProviderAuthenticationError, "PROVIDER_AUTHENTICATION_FAILED", False),
        (429, ProviderRateLimitError, "PROVIDER_RATE_LIMITED", True),
        (503, ProviderUnavailableError, "PROVIDER_UNAVAILABLE", True),
        (400, ProviderExecutionError, "PROVIDER_REQUEST_REJECTED", False),
    ],
)
async def test_openai_compatible_adapter_maps_http_failures_without_body_leaks(
    status_code: int,
    error_type: type[ProviderExecutionError],
    error_code: str,
    retryable: bool,
) -> None:
    async def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text="provider-secret-error-body")

    adapter = OpenAICompatibleAdapter(transport=httpx.MockTransport(handler))
    request = ProviderCompletionRequest(
        base_url="https://provider.example/v1",
        api_key="sk-test-secret",
        model_code="compatible-model",
        messages=[],
        parameters={},
    )

    with pytest.raises(error_type) as exc_info:
        await adapter.complete(request)

    assert exc_info.value.code == error_code
    assert exc_info.value.retryable is retryable
    assert "provider-secret-error-body" not in str(exc_info.value)
    assert "sk-test-secret" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_rejects_malformed_provider_payload() -> None:
    async def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    adapter = OpenAICompatibleAdapter(transport=httpx.MockTransport(handler))
    request = ProviderCompletionRequest(
        base_url="https://provider.example/v1",
        api_key="sk-test-secret",
        model_code="compatible-model",
        messages=[],
        parameters={},
    )

    with pytest.raises(ProviderResponseError) as exc_info:
        await adapter.complete(request)

    assert exc_info.value.code == "PROVIDER_INVALID_RESPONSE"
    assert exc_info.value.retryable is False
    assert "sk-test-secret" not in str(exc_info.value)
