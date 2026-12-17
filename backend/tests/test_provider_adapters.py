import json

import httpx
import pytest

from app.ai_platform.provider_adapters import (
    OpenAICompatibleAdapter,
    ProviderAdapterRegistry,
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
        parameters={
            "temperature": 0.2,
            "max_tokens": 8000,
            "model": "must-not-override",
            "stream": True,
            "thinking": {"type": "disabled"},
        },
    )


def test_openai_compatible_adapter_accepts_independent_http_timeouts() -> None:
    """验证 HTTPX 的连接、读取、写入及连接池超时分别传入适配器。"""
    timeout = httpx.Timeout(connect=5, read=120, write=30, pool=8)
    adapter = ProviderAdapterRegistry(timeout=timeout).get("openai_compatible")
    assert isinstance(adapter, OpenAICompatibleAdapter)

    assert adapter.timeout.connect == 5
    assert adapter.timeout.read == 120
    assert adapter.timeout.write == 30
    assert adapter.timeout.pool == 8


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
    assert payload["max_tokens"] == 8000
    assert payload["thinking"] == {"type": "disabled"}
    assert result.content == "Analysis complete"
    assert result.usage == {
        "prompt_tokens": 12,
        "completion_tokens": 8,
        "total_tokens": 20,
    }
    assert result.request_id == "chatcmpl-test"
    assert result.finish_reason == "stop"


@pytest.mark.asyncio
async def test_openai_compatible_adapter_records_safe_reasoning_and_blank_content_diagnostics() -> (
    None
):
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-diagnostics",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "   ",
                            "reasoning_content": "private reasoning text",
                        },
                        "finish_reason": "length",
                    }
                ],
                "usage": {
                    "prompt_tokens": 20,
                    "completion_tokens": 100,
                    "total_tokens": 120,
                    "completion_tokens_details": {"reasoning_tokens": 92},
                },
            },
        )

    result = await OpenAICompatibleAdapter(transport=httpx.MockTransport(handler)).complete(
        _request()
    )

    assert result.content == "   "
    assert result.finish_reason == "length"
    assert result.diagnostics["content_length"] == 3
    assert result.diagnostics["content_blank"] is True
    assert result.diagnostics["reasoning_content_present"] is True
    assert result.diagnostics["reasoning_content_length"] == len("private reasoning text")
    assert result.diagnostics["reasoning_tokens"] == 92
    assert result.diagnostics["message_keys"] == ["content", "reasoning_content", "role"]
    assert result.diagnostics["response_headers_received"] is True
    assert result.diagnostics["response_status_code"] == 200
    assert result.diagnostics["response_body_bytes_received"] > 0
    assert "private reasoning text" not in repr(result.diagnostics)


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
    assert "diagnostic_stage=provider_response_envelope_invalid" in str(invalid_response.value)
    assert "AI provider response envelope is invalid" in str(invalid_response.value)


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
    assert exc_info.value.diagnostics["diagnostic_stage"] == (
        "provider_http_response_headers_network_error"
    )
    assert exc_info.value.diagnostics["exception_type"] == "ConnectError"
    assert exc_info.value.diagnostics["response_headers_received"] is False
    assert exc_info.value.diagnostics["response_body_bytes_received"] == 0
    assert "network details" not in str(exc_info.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exception_type", "diagnostic_stage"),
    [
        ("ConnectTimeout", "provider_http_connect_timeout"),
        ("PoolTimeout", "provider_http_connection_pool_timeout"),
        ("WriteTimeout", "provider_http_request_write_timeout"),
    ],
)
async def test_openai_compatible_adapter_identifies_pre_response_timeout_phase(
    exception_type: str,
    diagnostic_stage: str,
) -> None:
    """连接、连接池和请求体写入超时必须与等待响应头超时区分。"""

    def handler(_: httpx.Request) -> httpx.Response:
        timeout_error = getattr(httpx, exception_type)
        raise timeout_error("private timeout details")

    adapter = OpenAICompatibleAdapter(transport=httpx.MockTransport(handler))

    with pytest.raises(ProviderUnavailableError) as exc_info:
        await adapter.complete(_request())

    assert exc_info.value.diagnostics["diagnostic_stage"] == diagnostic_stage
    assert exc_info.value.diagnostics["exception_type"] == exception_type
    assert exc_info.value.diagnostics["response_headers_received"] is False
    assert "private timeout details" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_distinguishes_timeout_before_response_headers() -> None:
    """响应头尚未到达时，诊断应定位在等待响应头阶段。"""

    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private header timeout")

    adapter = OpenAICompatibleAdapter(transport=httpx.MockTransport(handler))

    with pytest.raises(ProviderUnavailableError) as exc_info:
        await adapter.complete(_request())

    diagnostics = exc_info.value.diagnostics
    assert diagnostics["diagnostic_stage"] == "provider_http_response_headers_timeout"
    assert diagnostics["exception_type"] == "ReadTimeout"
    assert diagnostics["response_headers_received"] is False
    assert diagnostics["response_body_bytes_received"] == 0
    assert "private header timeout" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_distinguishes_body_timeout_before_first_byte() -> None:
    """HTTP 响应头已到达但响应体尚无字节时，单独标记该阶段。"""

    class TimeoutStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            raise httpx.ReadTimeout("private empty body timeout")
            yield b""

        async def aclose(self) -> None:
            return None

    adapter = OpenAICompatibleAdapter(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"x-request-id": "provider-request-empty"},
                stream=TimeoutStream(),
            )
        )
    )

    with pytest.raises(ProviderUnavailableError) as exc_info:
        await adapter.complete(_request())

    diagnostics = exc_info.value.diagnostics
    assert diagnostics["diagnostic_stage"] == "provider_http_response_body_timeout_no_bytes"
    assert diagnostics["response_headers_received"] is True
    assert diagnostics["response_status_code"] == 200
    assert diagnostics["response_body_bytes_received"] == 0
    assert diagnostics["provider_request_id"] == "provider-request-empty"
    assert "private empty body timeout" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_reports_partial_body_timeout_safely() -> None:
    """HTTP 200 后已收到部分响应体再超时时，记录字节数和阶段。"""

    class TimeoutStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"choices":'
            raise httpx.ReadTimeout("private partial body timeout")

        async def aclose(self) -> None:
            return None

    adapter = OpenAICompatibleAdapter(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"x-request-id": "provider-request-partial"},
                stream=TimeoutStream(),
            )
        )
    )

    with pytest.raises(ProviderUnavailableError) as exc_info:
        await adapter.complete(_request())

    diagnostics = exc_info.value.diagnostics
    assert diagnostics["diagnostic_stage"] == "provider_http_response_body_timeout_partial"
    assert diagnostics["exception_type"] == "ReadTimeout"
    assert diagnostics["response_headers_received"] is True
    assert diagnostics["response_status_code"] == 200
    assert diagnostics["response_body_bytes_received"] == len(b'{"choices":')
    assert diagnostics["response_body_complete"] is False
    assert diagnostics["first_response_byte_ms"] is not None
    assert diagnostics["last_response_chunk_ms"] is not None
    assert diagnostics["provider_request_id"] == "provider-request-partial"
    assert "private partial body timeout" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_records_complete_truncated_json_response() -> None:
    """完整收到但 JSON 内容截断时，保留响应完整性元数据而不回显正文。"""
    response_body = b'{"choices":'

    adapter = OpenAICompatibleAdapter(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"x-request-id": "provider-request-truncated"},
                content=response_body,
            )
        )
    )

    with pytest.raises(ProviderResponseError) as exc_info:
        await adapter.complete(_request())

    diagnostics = exc_info.value.diagnostics
    assert diagnostics["diagnostic_stage"] == "provider_response_envelope_invalid"
    assert diagnostics["response_headers_received"] is True
    assert diagnostics["response_status_code"] == 200
    assert diagnostics["response_body_bytes_received"] == len(response_body)
    assert diagnostics["response_body_complete"] is True
    assert diagnostics["provider_request_id"] == "provider-request-truncated"
    assert response_body.decode() not in str(exc_info.value)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_success_records_response_phase_metrics() -> None:
    """完整响应成功时，保留响应头、首字节、末块和请求 ID 等安全指标。"""
    adapter = OpenAICompatibleAdapter(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={"x-request-id": "provider-request-success"},
                json={
                    "id": "chatcmpl-success",
                    "choices": [
                        {
                            "message": {"role": "assistant", "content": '{"ok":true}'},
                            "finish_reason": "stop",
                        }
                    ],
                },
            )
        )
    )

    result = await adapter.complete(_request())

    assert result.request_id == "chatcmpl-success"
    assert result.finish_reason == "stop"
    assert result.diagnostics["response_headers_received"] is True
    assert result.diagnostics["response_status_code"] == 200
    assert result.diagnostics["response_body_bytes_received"] > 0
    assert result.diagnostics["response_body_complete"] is True
    assert result.diagnostics["first_response_byte_ms"] is not None
    assert result.diagnostics["last_response_chunk_ms"] is not None
    assert result.diagnostics["provider_request_id"] == "provider-request-success"


@pytest.mark.asyncio
async def test_openai_compatible_adapter_records_safe_http_transport_metadata() -> None:
    """响应成功时记录协议版本和白名单响应头，不暴露其他响应头。"""
    response_headers = {
        "content-type": "application/json; charset=utf-8",
        "transfer-encoding": "chunked",
        "content-encoding": "identity",
        "server": "deepseek-edge",
        "date": "Wed, 17 Dec 2026 02:00:00 GMT",
        "set-cookie": "session=private-cookie",
        "x-internal-token": "private-header-token",
    }
    adapter = OpenAICompatibleAdapter(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers=response_headers,
                json={
                    "id": "chatcmpl-transport-metadata",
                    "choices": [
                        {
                            "message": {"role": "assistant", "content": '{"ok":true}'},
                            "finish_reason": "stop",
                        }
                    ],
                },
            )
        )
    )

    result = await adapter.complete(_request())

    assert result.diagnostics["response_http_version"] == "HTTP/1.1"
    assert result.diagnostics["response_header_diagnostics"] == {
        "content-type": "application/json; charset=utf-8",
        "transfer-encoding": "chunked",
        "content-encoding": "identity",
        "server": "deepseek-edge",
        "date": "Wed, 17 Dec 2026 02:00:00 GMT",
    }
    assert "private-cookie" not in repr(result.diagnostics)
    assert "private-header-token" not in repr(result.diagnostics)


@pytest.mark.asyncio
async def test_openai_compatible_adapter_includes_transport_metadata_on_body_timeout() -> None:
    """响应体首字节超时时也保留已收到的协议和白名单响应头。"""

    class TimeoutStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            raise httpx.ReadTimeout("private body timeout")
            yield b""

        async def aclose(self) -> None:
            return None

    adapter = OpenAICompatibleAdapter(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                headers={
                    "content-type": "application/json",
                    "server": "deepseek-edge",
                    "set-cookie": "private-cookie",
                },
                stream=TimeoutStream(),
            )
        )
    )

    with pytest.raises(ProviderUnavailableError) as exc_info:
        await adapter.complete(_request())

    diagnostics = exc_info.value.diagnostics
    assert diagnostics["diagnostic_stage"] == "provider_http_response_body_timeout_no_bytes"
    assert diagnostics["response_http_version"] == "HTTP/1.1"
    assert diagnostics["response_header_diagnostics"] == {
        "content-type": "application/json",
        "server": "deepseek-edge",
    }
    assert "private-cookie" not in repr(diagnostics)
    assert "private body timeout" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_complete_snapshot_rejects_revoked_credentials_before_decrypt_or_provider_call() -> (
    None
):
    """运行时凭据撤销必须在 SecretStore 解密和外部 Provider 请求前阻断。"""
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from uuid import uuid4

    from app.ai_platform.provider_adapters import AIModelExecutionService

    organization_id, provider_id = uuid4(), uuid4()
    provider = SimpleNamespace(
        id=provider_id,
        credential_revoked_at=datetime.now(UTC),
        credential_secret_ref="encrypted-envelope",
        provider_catalog_id=uuid4(),
        status="active",
    )
    catalog = SimpleNamespace(is_enabled=True)

    class Result:
        def one_or_none(self) -> tuple[object, object]:
            return provider, catalog

    class Session:
        async def execute(self, _statement: object) -> Result:
            return Result()

        async def rollback(self) -> None:
            raise AssertionError("revoked credentials must not reach the provider transaction")

    class SecretStore:
        decrypt_calls = 0

        def decrypt(self, _envelope: str, *, associated_data: bytes) -> str:
            self.decrypt_calls += 1
            raise AssertionError("revoked credentials must not be decrypted")

    class Adapter:
        calls = 0

        async def complete(self, _request: object) -> object:
            self.calls += 1
            raise AssertionError("revoked credentials must not reach the provider")

    class Registry:
        def __init__(self, adapter: Adapter) -> None:
            self.adapter = adapter

        def get(self, _adapter_key: str) -> Adapter:
            return self.adapter

    secret_store = SecretStore()
    adapter = Adapter()
    service = AIModelExecutionService(
        Session(),  # type: ignore[arg-type]
        secret_store,  # type: ignore[arg-type]
        Registry(adapter),  # type: ignore[arg-type]
    )

    with pytest.raises(ProviderExecutionError) as exc_info:
        await service.complete_snapshot(
            organization_id=organization_id,
            execution_snapshot={
                "provider_config_id": str(provider_id),
                "provider_adapter_key": "openai_compatible",
                "provider_base_url": "https://frozen-provider.example/v1",
                "model_code": "frozen-model",
            },
            messages=[{"role": "user", "content": "generate"}],
        )

    assert exc_info.value.code == "PROVIDER_CREDENTIALS_REVOKED"
    assert exc_info.value.retryable is False
    assert "encrypted-envelope" not in str(exc_info.value)
    assert secret_store.decrypt_calls == 0
    assert adapter.calls == 0


@pytest.mark.asyncio
async def test_complete_snapshot_uses_current_secret_with_frozen_provider_routing() -> None:
    """执行时读取当前凭据，但 Provider 地址、Adapter 和模型仍取冻结快照。"""
    import json
    from types import SimpleNamespace
    from uuid import uuid4

    from app.ai_platform.config_service import provider_secret_aad
    from app.ai_platform.provider_adapters import (
        AIModelExecutionService,
        ProviderCompletion,
        ProviderCompletionRequest,
    )

    organization_id, provider_id = uuid4(), uuid4()
    provider = SimpleNamespace(
        id=provider_id,
        credential_revoked_at=None,
        credential_secret_ref="current-encrypted-envelope",
        provider_catalog_id=uuid4(),
        status="active",
    )
    catalog = SimpleNamespace(is_enabled=True)

    class Result:
        def one_or_none(self) -> tuple[object, object]:
            return provider, catalog

    class Session:
        rolled_back = False

        async def execute(self, _statement: object) -> Result:
            return Result()

        async def rollback(self) -> None:
            self.rolled_back = True

    class SecretStore:
        observed_envelope: str | None = None
        observed_aad: bytes | None = None

        def decrypt(self, envelope: str, *, associated_data: bytes) -> str:
            self.observed_envelope = envelope
            self.observed_aad = associated_data
            return json.dumps({"api_key": "current-secret-value"})

    class Adapter:
        request: ProviderCompletionRequest | None = None

        async def complete(self, request: ProviderCompletionRequest) -> ProviderCompletion:
            self.request = request
            return ProviderCompletion(
                content='{"ok": true}',
                usage={},
                request_id="request-1",
                finish_reason="stop",
            )

    class Registry:
        def __init__(self, adapter: Adapter) -> None:
            self.adapter = adapter
            self.adapter_key: str | None = None

        def get(self, adapter_key: str) -> Adapter:
            self.adapter_key = adapter_key
            return self.adapter

    session = Session()
    secret_store = SecretStore()
    adapter = Adapter()
    registry = Registry(adapter)
    service = AIModelExecutionService(
        session,  # type: ignore[arg-type]
        secret_store,  # type: ignore[arg-type]
        registry,  # type: ignore[arg-type]
    )

    result = await service.complete_snapshot(
        organization_id=organization_id,
        execution_snapshot={
            "provider_config_id": str(provider_id),
            "provider_adapter_key": "openai_compatible",
            "provider_base_url": "https://frozen-provider.example/v1",
            "model_code": "frozen-model",
            "model_parameters": {
                "temperature": 0.25,
                "max_tokens": 8000,
                "thinking": {"type": "disabled"},
            },
        },
        messages=[{"role": "user", "content": "generate"}],
    )

    assert result.content == '{"ok": true}'
    assert secret_store.observed_envelope == "current-encrypted-envelope"
    assert secret_store.observed_aad == provider_secret_aad(organization_id, provider_id)
    assert registry.adapter_key == "openai_compatible"
    assert session.rolled_back is True
    request = adapter.request
    assert request is not None
    assert request.base_url == "https://frozen-provider.example/v1"
    assert request.model_code == "frozen-model"
    assert request.api_key == "current-secret-value"
    assert request.parameters == {
        "temperature": 0.25,
        "max_tokens": 8000,
        "thinking": {"type": "disabled"},
    }
    assert "current-secret-value" not in repr(request)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider_status", "catalog_enabled"),
    [("disabled", True), ("active", False)],
)
async def test_complete_snapshot_rejects_inactive_provider_or_catalog_before_decrypt(
    provider_status: str,
    catalog_enabled: bool,
) -> None:
    """快照任务执行时必须复核 Provider 与 Catalog 状态，失效配置不得解密或调用。"""
    from types import SimpleNamespace
    from uuid import uuid4

    from app.ai_platform.provider_adapters import AIModelExecutionService

    organization_id, provider_id = uuid4(), uuid4()
    provider = SimpleNamespace(
        id=provider_id,
        provider_catalog_id=uuid4(),
        status=provider_status,
        credential_revoked_at=None,
        credential_secret_ref="encrypted-envelope",
    )
    catalog = SimpleNamespace(is_enabled=catalog_enabled)

    class Result:
        def one_or_none(self) -> tuple[object, object]:
            return provider, catalog

    class Session:
        async def execute(self, _statement: object) -> Result:
            return Result()

        async def rollback(self) -> None:
            raise AssertionError("inactive provider must not reach provider transaction")

    class SecretStore:
        decrypt_calls = 0

        def decrypt(self, _envelope: str, *, associated_data: bytes) -> str:
            self.decrypt_calls += 1
            raise AssertionError("inactive provider must not be decrypted")

    class Adapter:
        calls = 0

        async def complete(self, _request: object) -> object:
            self.calls += 1
            raise AssertionError("inactive provider must not reach adapter")

    class Registry:
        def __init__(self, adapter: Adapter) -> None:
            self.adapter = adapter

        def get(self, _adapter_key: str) -> Adapter:
            return self.adapter

    secret_store = SecretStore()
    adapter = Adapter()
    service = AIModelExecutionService(
        Session(),  # type: ignore[arg-type]
        secret_store,  # type: ignore[arg-type]
        Registry(adapter),  # type: ignore[arg-type]
    )

    with pytest.raises(ProviderExecutionError) as exc_info:
        await service.complete_snapshot(
            organization_id=organization_id,
            execution_snapshot={
                "provider_config_id": str(provider_id),
                "provider_adapter_key": "openai_compatible",
                "provider_base_url": "https://frozen-provider.example/v1",
                "model_code": "frozen-model",
            },
            messages=[{"role": "user", "content": "generate"}],
        )

    assert exc_info.value.code == "PROVIDER_CONFIGURATION_UNAVAILABLE"
    assert exc_info.value.retryable is False
    assert secret_store.decrypt_calls == 0
    assert adapter.calls == 0
