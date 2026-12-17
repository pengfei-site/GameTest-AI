from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_platform.config_service import provider_secret_aad
from app.ai_platform.models import AIModelConfig, AIProviderCatalog, AIProviderConfig
from app.ai_platform.secrets import SecretDecryptionError, SecretStore


class ProviderExecutionError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool,
        diagnostics: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.diagnostics = dict(diagnostics or {})


class ProviderAuthenticationError(ProviderExecutionError):
    def __init__(self) -> None:
        super().__init__(
            "PROVIDER_AUTHENTICATION_FAILED",
            "AI provider rejected the configured credentials",
            retryable=False,
        )


class ProviderRateLimitError(ProviderExecutionError):
    def __init__(self) -> None:
        super().__init__(
            "PROVIDER_RATE_LIMITED",
            "AI provider rate limit was reached",
            retryable=True,
        )


class ProviderUnavailableError(ProviderExecutionError):
    def __init__(
        self,
        *,
        diagnostic_stage: str,
        exception_type: str,
        diagnostics: dict[str, object] | None = None,
    ) -> None:
        safe_diagnostics = dict(diagnostics or {})
        safe_diagnostics.update(
            {
                "diagnostic_stage": diagnostic_stage,
                "exception_type": exception_type,
            }
        )
        super().__init__(
            "PROVIDER_UNAVAILABLE",
            (
                "AI provider is temporarily unavailable "
                f"(diagnostic_stage={diagnostic_stage}, exception_type={exception_type})"
            ),
            retryable=True,
            diagnostics=safe_diagnostics,
        )


class ProviderResponseError(ProviderExecutionError):
    def __init__(
        self,
        message: str = "AI provider returned an invalid response",
        *,
        diagnostic_stage: str | None = None,
        diagnostics: dict[str, object] | None = None,
    ) -> None:
        if diagnostic_stage is not None:
            message = f"{message} (diagnostic_stage={diagnostic_stage})"
        safe_diagnostics = dict(diagnostics or {})
        if diagnostic_stage is not None:
            safe_diagnostics.setdefault("diagnostic_stage", diagnostic_stage)
        super().__init__(
            "PROVIDER_INVALID_RESPONSE",
            message,
            retryable=False,
            diagnostics=safe_diagnostics,
        )


@dataclass(frozen=True)
class ProviderCompletionRequest:
    base_url: str
    api_key: str = field(repr=False)
    model_code: str
    messages: list[dict[str, object]]
    parameters: dict[str, object]


@dataclass(frozen=True)
class ProviderCompletion:
    content: str
    usage: dict[str, int]
    request_id: str | None
    finish_reason: str | None
    diagnostics: dict[str, object] = field(default_factory=dict)


class ProviderAdapter(Protocol):
    async def complete(self, request: ProviderCompletionRequest) -> ProviderCompletion: ...


class OpenAICompatibleAdapter:
    """OpenAI Chat Completions compatible HTTP adapter; credentials never enter logs."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 60.0,
        timeout: httpx.Timeout | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.timeout = timeout or httpx.Timeout(timeout_seconds)
        self.transport = transport

    async def complete(self, request: ProviderCompletionRequest) -> ProviderCompletion:
        parsed = urlsplit(request.base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username is not None
            or parsed.password is not None
            or not request.api_key.strip()
            or not request.model_code.strip()
        ):
            raise ProviderResponseError("Provider execution configuration is invalid")
        payload: dict[str, object] = {
            key: value
            for key, value in request.parameters.items()
            if key not in {"model", "messages", "stream"}
        }
        payload["model"] = request.model_code
        payload["messages"] = request.messages
        url = f"{request.base_url.rstrip('/')}/chat/completions"

        started_at = time.perf_counter()
        response_headers_received = False
        response_headers_received_ms: float | None = None
        response_status_code: int | None = None
        response_content_length: int | None = None
        response_http_version: str | None = None
        response_header_diagnostics: dict[str, str] = {}
        provider_request_id: str | None = None
        response_body_bytes_received = 0
        response_body_complete = False
        first_response_byte_ms: float | None = None
        last_response_chunk_ms: float | None = None
        response_body = b""

        def response_diagnostics() -> dict[str, object]:
            elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
            return {
                "request_elapsed_ms": elapsed_ms,
                "response_headers_received": response_headers_received,
                "response_headers_received_ms": response_headers_received_ms,
                "response_status_code": response_status_code,
                "response_http_version": response_http_version,
                "response_content_length": response_content_length,
                "response_header_diagnostics": dict(response_header_diagnostics),
                "response_body_bytes_received": response_body_bytes_received,
                "response_body_complete": response_body_complete,
                "first_response_byte_ms": first_response_byte_ms,
                "last_response_chunk_ms": last_response_chunk_ms,
                "response_body_idle_ms": (
                    round(elapsed_ms - last_response_chunk_ms, 2)
                    if last_response_chunk_ms is not None
                    else None
                ),
                "provider_request_id": provider_request_id,
            }

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                transport=self.transport,
            ) as client:
                async with client.stream(
                    "POST",
                    url,
                    headers={
                        "Authorization": f"Bearer {request.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                ) as response:
                    response_headers_received = True
                    response_headers_received_ms = round(
                        (time.perf_counter() - started_at) * 1000, 2
                    )
                    response_status_code = response.status_code
                    response_http_version = response.http_version
                    for header_name in (
                        "content-type",
                        "transfer-encoding",
                        "content-encoding",
                        "server",
                        "date",
                    ):
                        header_value = response.headers.get(header_name)
                        if header_value is None:
                            continue
                        safe_value = header_value.strip()
                        if len(safe_value) <= 200 and all(
                            32 <= ord(character) <= 126 for character in safe_value
                        ):
                            response_header_diagnostics[header_name] = safe_value
                    raw_content_length = response.headers.get("content-length")
                    if raw_content_length and raw_content_length.isdigit():
                        response_content_length = int(raw_content_length)
                    for header_name in (
                        "x-request-id",
                        "x-deepseek-request-id",
                        "request-id",
                    ):
                        header_value = response.headers.get(header_name)
                        if (
                            header_value
                            and len(header_value) <= 200
                            and all(
                                character.isalnum() or character in "._:-"
                                for character in header_value
                            )
                        ):
                            provider_request_id = header_value
                            break

                    if response.status_code in {401, 403}:
                        raise ProviderAuthenticationError()
                    if response.status_code == 429:
                        raise ProviderRateLimitError()
                    if response.status_code >= 500:
                        raise ProviderUnavailableError(
                            diagnostic_stage="provider_http_server_error",
                            exception_type=f"HTTPStatus{response.status_code}",
                            diagnostics=response_diagnostics(),
                        )
                    if response.status_code >= 400:
                        raise ProviderExecutionError(
                            "PROVIDER_REQUEST_REJECTED",
                            "AI provider rejected the completion request",
                            retryable=False,
                            diagnostics=response_diagnostics(),
                        )

                    chunks: list[bytes] = []
                    async for chunk in response.aiter_bytes():
                        if not chunk:
                            continue
                        now_ms = round((time.perf_counter() - started_at) * 1000, 2)
                        if first_response_byte_ms is None:
                            first_response_byte_ms = now_ms
                        last_response_chunk_ms = now_ms
                        response_body_bytes_received += len(chunk)
                        chunks.append(chunk)
                    response_body_complete = True
                    response_body = b"".join(chunks)
        except httpx.TimeoutException as exc:
            exception_type = type(exc).__name__
            if exception_type == "ConnectTimeout":
                diagnostic_stage = "provider_http_connect_timeout"
            elif exception_type == "PoolTimeout":
                diagnostic_stage = "provider_http_connection_pool_timeout"
            elif exception_type == "WriteTimeout":
                diagnostic_stage = "provider_http_request_write_timeout"
            elif not response_headers_received:
                diagnostic_stage = "provider_http_response_headers_timeout"
            elif response_body_bytes_received == 0:
                diagnostic_stage = "provider_http_response_body_timeout_no_bytes"
            else:
                diagnostic_stage = "provider_http_response_body_timeout_partial"
            raise ProviderUnavailableError(
                diagnostic_stage=diagnostic_stage,
                exception_type=exception_type,
                diagnostics=response_diagnostics(),
            ) from None
        except httpx.NetworkError as exc:
            diagnostic_stage = (
                "provider_http_response_headers_network_error"
                if not response_headers_received
                else "provider_http_response_body_network_error"
            )
            raise ProviderUnavailableError(
                diagnostic_stage=diagnostic_stage,
                exception_type=type(exc).__name__,
                diagnostics=response_diagnostics(),
            ) from None
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                diagnostic_stage="provider_http_transport_error",
                exception_type=type(exc).__name__,
                diagnostics=response_diagnostics(),
            ) from None

        try:
            body = json.loads(response_body)
            choices = body["choices"]
            message = choices[0]["message"]
            content = message["content"]
            usage_payload = body.get("usage") or {}
            usage = {
                key: int(value)
                for key, value in usage_payload.items()
                if key in {"prompt_tokens", "completion_tokens", "total_tokens"}
                and isinstance(value, (int, float))
            }
            if not isinstance(content, str):
                raise TypeError
            request_id = body.get("id")
            finish_reason = choices[0].get("finish_reason")
            reasoning_content = message.get("reasoning_content")
            completion_details = usage_payload.get("completion_tokens_details") or {}
            reasoning_tokens = completion_details.get("reasoning_tokens")
            diagnostics = {
                **response_diagnostics(),
                "content_length": len(content),
                "content_blank": not content.strip(),
                "reasoning_content_present": isinstance(reasoning_content, str),
                "reasoning_content_length": (
                    len(reasoning_content) if isinstance(reasoning_content, str) else 0
                ),
                "reasoning_tokens": (
                    int(reasoning_tokens) if isinstance(reasoning_tokens, (int, float)) else None
                ),
                "message_keys": sorted(str(key) for key in message),
            }
            return ProviderCompletion(
                content=content,
                usage=usage,
                request_id=(request_id if isinstance(request_id, str) else provider_request_id),
                finish_reason=finish_reason if isinstance(finish_reason, str) else None,
                diagnostics=diagnostics,
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ProviderResponseError(
                "AI provider response envelope is invalid",
                diagnostic_stage="provider_response_envelope_invalid",
                diagnostics={
                    **response_diagnostics(),
                    "response_body_complete": True,
                },
            ) from None


class ProviderAdapterRegistry:
    def __init__(
        self,
        adapters: dict[str, ProviderAdapter] | None = None,
        *,
        timeout: httpx.Timeout | None = None,
    ) -> None:
        self._adapters = dict(adapters or {})
        if "openai_compatible" not in self._adapters:
            self._adapters["openai_compatible"] = OpenAICompatibleAdapter(timeout=timeout)

    def get(self, adapter_key: str) -> ProviderAdapter:
        adapter = self._adapters.get(adapter_key)
        if adapter is None:
            raise ProviderExecutionError(
                "PROVIDER_ADAPTER_UNAVAILABLE",
                "Configured AI provider adapter is not available",
                retryable=False,
            )
        return adapter


class AIModelExecutionService:
    """Resolves tenant-scoped model configuration and executes outside a DB transaction."""

    def __init__(
        self,
        session: AsyncSession,
        secret_store: SecretStore,
        registry: ProviderAdapterRegistry | None = None,
    ) -> None:
        self.session = session
        self.secret_store = secret_store
        self.registry = registry or ProviderAdapterRegistry()

    def _decrypt_api_key(self, organization_id: UUID, provider: AIProviderConfig) -> str:
        try:
            credentials = json.loads(
                self.secret_store.decrypt(
                    provider.credential_secret_ref,
                    associated_data=provider_secret_aad(organization_id, provider.id),
                )
            )
        except (SecretDecryptionError, ValueError, TypeError):
            raise ProviderExecutionError(
                "PROVIDER_CREDENTIALS_UNAVAILABLE",
                "Provider credentials could not be loaded",
                retryable=False,
            ) from None
        api_key = credentials.get("api_key") if isinstance(credentials, dict) else None
        if not isinstance(api_key, str) or not api_key.strip():
            raise ProviderExecutionError(
                "PROVIDER_API_KEY_MISSING",
                "Provider API key is not configured",
                retryable=False,
            )
        return api_key

    async def complete(
        self,
        *,
        organization_id: UUID,
        model_config_id: UUID,
        messages: list[dict[str, object]],
    ) -> ProviderCompletion:
        result = await self.session.execute(
            select(AIModelConfig, AIProviderConfig, AIProviderCatalog)
            .join(AIProviderConfig, AIProviderConfig.id == AIModelConfig.provider_config_id)
            .join(AIProviderCatalog, AIProviderCatalog.id == AIProviderConfig.provider_catalog_id)
            .where(
                AIModelConfig.id == model_config_id,
                AIModelConfig.organization_id == organization_id,
                AIModelConfig.is_enabled.is_(True),
                AIProviderConfig.organization_id == organization_id,
                AIProviderConfig.status == "active",
                AIProviderCatalog.is_enabled.is_(True),
            )
        )
        row = result.one_or_none()
        if row is None:
            raise ProviderExecutionError(
                "AI_MODEL_CONFIGURATION_UNAVAILABLE",
                "Enabled model and provider configuration were not found",
                retryable=False,
            )
        model, provider, catalog = row
        if provider.credential_revoked_at is not None:
            raise ProviderExecutionError(
                "PROVIDER_CREDENTIALS_REVOKED",
                "Provider credentials have been revoked",
                retryable=False,
            )
        if not provider.base_url:
            raise ProviderExecutionError(
                "PROVIDER_BASE_URL_MISSING",
                "Provider base URL is not configured",
                retryable=False,
            )
        api_key = self._decrypt_api_key(organization_id, provider)
        request = ProviderCompletionRequest(
            base_url=provider.base_url,
            api_key=api_key,
            model_code=model.model_code,
            messages=messages,
            parameters=dict(model.parameters or {}),
        )
        adapter = self.registry.get(catalog.adapter_key)
        await self.session.rollback()
        return await adapter.complete(request)

    async def complete_snapshot(
        self,
        *,
        organization_id: UUID,
        execution_snapshot: dict[str, object],
        messages: list[dict[str, object]],
    ) -> ProviderCompletion:
        try:
            provider_id = UUID(str(execution_snapshot["provider_config_id"]))
            adapter_key = str(execution_snapshot["provider_adapter_key"])
            base_url = str(execution_snapshot["provider_base_url"])
            model_code = str(execution_snapshot["model_code"])
            raw_parameters = execution_snapshot.get("model_parameters")
            parameters = dict(raw_parameters) if isinstance(raw_parameters, dict) else {}
            raw_capabilities = execution_snapshot.get("model_capabilities")
            capabilities = raw_capabilities if isinstance(raw_capabilities, dict) else {}
            if capabilities.get("json_mode") is True:
                parameters.setdefault("response_format", {"type": "json_object"})
        except (KeyError, TypeError, ValueError):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task execution snapshot is incomplete",
                retryable=False,
            ) from None
        provider_result = await self.session.execute(
            select(AIProviderConfig, AIProviderCatalog)
            .join(
                AIProviderCatalog,
                AIProviderCatalog.id == AIProviderConfig.provider_catalog_id,
            )
            .where(
                AIProviderConfig.id == provider_id,
                AIProviderConfig.organization_id == organization_id,
            )
        )
        provider_row = provider_result.one_or_none()
        if provider_row is None:
            raise ProviderExecutionError(
                "PROVIDER_CONFIGURATION_UNAVAILABLE",
                "Provider configuration is no longer active",
                retryable=False,
            )
        provider, catalog = provider_row
        if provider.status != "active" or not catalog.is_enabled:
            raise ProviderExecutionError(
                "PROVIDER_CONFIGURATION_UNAVAILABLE",
                "Provider configuration is no longer active",
                retryable=False,
            )
        if provider.credential_revoked_at is not None:
            raise ProviderExecutionError(
                "PROVIDER_CREDENTIALS_REVOKED",
                "Provider credentials have been revoked",
                retryable=False,
            )
        api_key = self._decrypt_api_key(organization_id, provider)
        request = ProviderCompletionRequest(
            base_url=base_url,
            api_key=api_key,
            model_code=model_code,
            messages=messages,
            parameters=parameters,
        )
        adapter = self.registry.get(adapter_key)
        await self.session.rollback()
        return await adapter.complete(request)
