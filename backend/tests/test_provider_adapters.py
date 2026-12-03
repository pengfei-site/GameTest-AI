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


def _request() -> ProviderCompletionRequest:
    return ProviderCompletionRequest(
        base_url="https://provider.example/v1",
        api_key="test-secret-key",
        model_code="compatible-model",
        messages=[{"role": "user", "content": "Summarize this requirement"}],
        parameters={"temperature": 0.2, "model": "must-not-override", "stream": True},
    )


@pytest.mark.asyncio
async def test_openai_compatible_adapter_sends_chat_completion_and_parses_usage() -> None:
    """验证 OpenAI 兼容适配器发送正确的 Chat Completions 请求，
    并解析回复、Token 用量及请求元数据。"""
    observed: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed["url"] = str(request.url)
        observed["authorization"] = request.headers.get("Authorization")
        observed["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Analysis complete"},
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
    result = await adapter.complete(_request())

    assert observed["url"] == "https://provider.example/v1/chat/completions"
    assert observed["authorization"] == "Bearer test-secret-key"
    assert "test-secret-key" not in repr(_request())
    payload = observed["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "compatible-model"
    assert "stream" not in payload
    assert payload["temperature"] == 0.2
    assert result.content == "Analysis complete"
    assert result.usage == {
        "prompt_tokens": 12,
        "completion_tokens": 8,
        "total_tokens": 20,
    }
    assert result.request_id == "chatcmpl-test"
    assert result.finish_reason == "stop"


@pytest.mark.asyncio
async def test_openai_compatible_adapter_maps_auth_rate_limit_and_server_errors() -> None:
    """验证 Provider 认证失败、限流和服务端错误被映射为正确的异常及重试策略。"""

    async def run_status(status_code: int) -> None:
        adapter = OpenAICompatibleAdapter(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(status_code, json={"error": "redacted"})
            )
        )
        await adapter.complete(_request())

    with pytest.raises(ProviderAuthenticationError):
        await run_status(401)
    with pytest.raises(ProviderRateLimitError):
        await run_status(429)
    with pytest.raises(ProviderUnavailableError):
        await run_status(503)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_rejects_invalid_endpoint_and_response() -> None:
    """验证 Provider endpoint 非法或响应结构无效时，适配器拒绝执行结果。"""
    adapter = OpenAICompatibleAdapter(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"choices": []}))
    )
    invalid = ProviderCompletionRequest(
        base_url="https://user:password@provider.example/v1",
        api_key="test-secret-key",
        model_code="compatible-model",
        messages=[],
        parameters={},
    )
    with pytest.raises(ProviderResponseError) as invalid_config:
        await adapter.complete(invalid)
    assert "test-secret-key" not in str(invalid_config.value)

    with pytest.raises(ProviderResponseError) as invalid_response:
        await adapter.complete(_request())
    assert "test-secret-key" not in str(invalid_response.value)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_rejects_client_errors_without_echoing_body() -> None:
    """验证 Provider 客户端错误被安全映射，异常信息不会回显上游响应正文。"""
    adapter = OpenAICompatibleAdapter(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(400, text="private-provider-error")
        )
    )

    with pytest.raises(ProviderExecutionError) as exc_info:
        await adapter.complete(_request())

    assert exc_info.value.code == "PROVIDER_REQUEST_REJECTED"
    assert exc_info.value.retryable is False
    assert "private-provider-error" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_maps_network_errors_to_retryable_failure() -> None:
    """验证网络异常被映射为可重试的 Provider 不可用错误。"""

    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network details must not be surfaced")

    adapter = OpenAICompatibleAdapter(transport=httpx.MockTransport(handler))

    with pytest.raises(ProviderUnavailableError) as exc_info:
        await adapter.complete(_request())

    assert exc_info.value.code == "PROVIDER_UNAVAILABLE"
    assert exc_info.value.retryable is True
    assert "network details" not in str(exc_info.value)
