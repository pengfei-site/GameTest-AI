from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.ai_platform.provider_adapters import ProviderExecutionError
from scripts.run_requirement_analysis_v1_g4_sample import (
    _apply_g4_experimental_overrides,
    _arguments,
    _prompt_sha256,
    _run,
    _safe_finish_reason,
    _safe_model_parameters,
    _safe_provider_diagnostics,
    _safe_provider_error_code,
    _safe_provider_request_id,
    _safe_provider_usage,
    _safe_response_format,
    _safe_validation_error,
    _write_result,
    main,
)


def test_g4_experimental_overrides_are_opt_in_and_preserve_model_defaults() -> None:
    configured = {
        "max_tokens": 1800,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }

    unchanged = _apply_g4_experimental_overrides(
        configured,
        max_tokens=None,
        disable_thinking=False,
    )
    assert unchanged == configured
    assert configured["max_tokens"] == 1800

    experimental = _apply_g4_experimental_overrides(
        configured,
        max_tokens=8000,
        disable_thinking=True,
    )
    assert experimental == {
        "max_tokens": 8000,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"},
    }
    assert configured == {
        "max_tokens": 1800,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }


def test_g4_audit_records_effective_parameters_without_unrelated_values() -> None:
    effective = _apply_g4_experimental_overrides(
        {"max_tokens": 1800, "temperature": 0.1, "api_key": "never-audit"},
        max_tokens=8000,
        disable_thinking=True,
    )

    assert _safe_model_parameters(effective) == {
        "max_tokens": 8000,
        "temperature": 0.1,
        "thinking": {"type": "disabled"},
    }


@pytest.mark.parametrize(
    ("parameters", "expected"),
    [
        (
            {"temperature": 0.1, "top_p": 1, "max_tokens": 1800, "seed": 42},
            {"temperature": 0.1, "top_p": 1, "max_tokens": 1800, "seed": 42},
        ),
        (
            {
                "temperature": "SIMULATED_SECRET",
                "top_p": float("nan"),
                "max_tokens": "unexpected-sensitive-value",
                "seed": True,
                "api_key": "SIMULATED_SECRET",
                "metadata": {"token": "SIMULATED_SECRET"},
            },
            {},
        ),
        (
            {"temperature": -0.1, "top_p": 1.1, "max_tokens": 0, "seed": -1},
            {},
        ),
        (
            {
                "temperature": 2.1,
                "top_p": float("inf"),
                "max_tokens": 384001,
                "seed": 2_147_483_648,
            },
            {},
        ),
    ],
)
def test_g4_audit_model_parameters_validate_value_types_and_ranges(
    parameters: dict[str, object], expected: dict[str, object]
) -> None:
    safe = _safe_model_parameters(parameters)

    assert safe == expected
    assert "SIMULATED_SECRET" not in json.dumps(safe)


def test_g4_real_provider_run_requires_explicit_send_confirmation(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_requirement_analysis_v1_g4_sample",
            "--organization-id",
            "87eafd46-cf05-4c55-a369-542419f5d1fd",
            "--model-config-id",
            "18fb7271-9fa7-4c84-85f2-192f72f8d4f2",
            "--input-file",
            str(tmp_path / "sample.docx"),
            "--output-file",
            str(tmp_path / "result.json"),
        ],
    )

    with pytest.raises(SystemExit) as exc:
        _arguments()

    assert exc.value.code == 2


def test_g4_runner_rejects_unconfirmed_direct_invocation_before_initialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scripts.run_requirement_analysis_v1_g4_sample as runner

    initialization_calls: list[str] = []

    def unexpected_settings():
        initialization_calls.append("get_settings")
        pytest.fail("Settings must not be loaded before send confirmation.")

    def unexpected_engine(settings):
        initialization_calls.append("create_engine")
        pytest.fail("Database engine must not be created before send confirmation.")

    monkeypatch.setattr(runner, "get_settings", unexpected_settings)
    monkeypatch.setattr(runner, "create_engine", unexpected_engine)

    args = Namespace(
        organization_id=UUID("87eafd46-cf05-4c55-a369-542419f5d1fd"),
        model_config_id=UUID("18fb7271-9fa7-4c84-85f2-192f72f8d4f2"),
        input_file=Path("sample.docx"),
        output_file=Path("result.json"),
        list_models=False,
        experimental_max_tokens=None,
        disable_thinking=False,
        confirm_send=False,
    )

    with pytest.raises(ValueError, match="pass --confirm-send"):
        asyncio.run(_run(args))

    assert initialization_calls == []


def test_g4_list_models_is_available_without_provider_send_confirmation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_requirement_analysis_v1_g4_sample",
            "--organization-id",
            "87eafd46-cf05-4c55-a369-542419f5d1fd",
            "--list-models",
        ],
    )

    args = _arguments()

    assert args.list_models is True
    assert args.confirm_send is False


def test_g4_prompt_hashes_cover_exact_role_content() -> None:
    messages = [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "rendered user prompt"},
    ]

    assert _prompt_sha256(messages, "system") == hashlib.sha256(b"system prompt").hexdigest()
    assert _prompt_sha256(messages, "user") == hashlib.sha256(b"rendered user prompt").hexdigest()


def test_g4_prompt_hash_rejects_missing_or_ambiguous_role_content() -> None:
    messages = [
        {"role": "user", "content": "one"},
        {"role": "user", "content": "two"},
    ]
    with pytest.raises(ValueError, match="exactly one text prompt"):
        _prompt_sha256(messages, "user")


def test_g4_audit_records_effective_response_format_without_nested_secrets() -> None:
    assert _safe_response_format(
        {"response_format": {"type": "json_object", "api_key": "never-audit"}},
        {},
    ) == {"type": "json_object"}
    assert _safe_response_format(
        {},
        {"json_mode": True},
    ) == {"type": "json_object"}
    assert (
        _safe_response_format(
            {"response_format": {"type": "unknown", "secret": "never-audit"}},
            {},
        )
        is None
    )


@pytest.mark.parametrize(
    ("provider_error", "expected_code", "expected_message"),
    [
        (
            ProviderExecutionError(
                "PROVIDER_UNAVAILABLE",
                "sensitive provider diagnostic",
                retryable=True,
            ),
            "PROVIDER_UNAVAILABLE",
            "Provider execution failed; details omitted for safety.",
        ),
        (
            RuntimeError("sensitive unexpected diagnostic"),
            "PROVIDER_EXECUTION_FAILED",
            "Provider execution failed unexpectedly; details omitted for safety.",
        ),
    ],
)
def test_g4_provider_call_failure_writes_safe_audit_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    provider_error: Exception,
    expected_code: str,
    expected_message: str,
) -> None:
    import scripts.run_requirement_analysis_v1_g4_sample as runner

    organization_id = UUID("87eafd46-cf05-4c55-a369-542419f5d1fd")
    model_config_id = UUID("054c4838-aaba-4d10-81e2-e770d49e0482")
    output_file = tmp_path / "failure-audit.json"
    input_file = tmp_path / "frozen-sample.docx"

    model = SimpleNamespace(
        id=model_config_id,
        model_code="test-model",
        parameters={"temperature": 0.1, "response_format": {"type": "json_object"}},
        capabilities={"json_mode": True},
    )
    provider = SimpleNamespace(
        id=UUID("11111111-1111-1111-1111-111111111111"),
        display_name="Test Provider",
        base_url="https://provider.example/v1",
    )
    catalog = SimpleNamespace(code="test_catalog", adapter_key="openai_compatible")

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def execute(self, statement):
            return None

        async def rollback(self):
            return None

    class FakeEngine:
        async def dispose(self):
            return None

    class FakeExecutionService:
        def __init__(self, session, secret_store):
            pass

        async def complete_snapshot(self, **kwargs):
            raise provider_error

    monkeypatch.setattr(runner, "get_settings", lambda: object())
    monkeypatch.setattr(runner, "create_engine", lambda settings: FakeEngine())
    monkeypatch.setattr(runner, "create_session_factory", lambda engine: FakeSession)
    monkeypatch.setattr(
        runner,
        "_load_model_rows",
        lambda session, org_id: asyncio.sleep(0, result=[(model, provider, catalog)]),
    )
    monkeypatch.setattr(
        runner,
        "_load_frozen_sample",
        lambda path: (
            b"frozen-docx",
            "frozen requirement text",
            {
                "context": {"requirement_source": {"content": "frozen requirement text"}},
                "source_sha256": "source-hash",
                "extracted_text_sha256": "text-hash",
            },
        ),
    )
    monkeypatch.setattr(
        runner,
        "serialize_requirement_context_v1",
        lambda context: "serialized frozen context",
    )
    monkeypatch.setattr(runner, "create_secret_store", lambda settings: object())
    monkeypatch.setattr(runner, "AIModelExecutionService", FakeExecutionService)

    args = Namespace(
        organization_id=organization_id,
        model_config_id=model_config_id,
        input_file=input_file,
        output_file=output_file,
        list_models=False,
        experimental_max_tokens=None,
        disable_thinking=False,
        confirm_send=True,
    )

    exit_code = asyncio.run(_run(args))

    assert exit_code == 2
    result = json.loads(output_file.read_text(encoding="utf-8"))
    audit = result["audit"]
    assert audit["attempt_status"] == "provider_call_failed"
    assert audit["validation_status"] == "not_run"
    assert audit["error_code"] == expected_code
    assert audit["error_message"] == expected_message
    assert audit["response_format"] == {"type": "json_object"}
    assert len(audit["system_prompt_sha256"]) == 64
    assert len(audit["user_prompt_sha256"]) == 64
    assert audit["database_access"] == "read_only"
    assert audit["database_writes"] is False
    assert audit["aitask_created"] is False
    assert audit["requirement_analysis_created"] is False
    assert result["provider_response_raw"] is None
    assert result["validated_result"] is None
    serialized = output_file.read_text(encoding="utf-8")
    assert "sensitive provider diagnostic" not in serialized
    assert "sensitive unexpected diagnostic" not in serialized


@pytest.mark.parametrize(
    ("thinking", "expected"),
    [
        (
            {
                "type": "enabled",
                "api_key": "never-audit",
                "secret": "never-audit",
                "budget_tokens": 8192,
                "metadata": {"credential": "never-audit"},
            },
            {"type": "enabled"},
        ),
        ({"type": "disabled", "secret": "never-audit"}, {"type": "disabled"}),
        ({"type": "unknown", "secret": "never-audit"}, None),
        ({"type": ["enabled"], "secret": "never-audit"}, None),
        ("enabled", None),
        (None, None),
    ],
)
def test_g4_audit_thinking_parameter_uses_nested_allowlist(
    thinking: object, expected: dict[str, str] | None
) -> None:
    safe = _safe_model_parameters(
        {
            "temperature": 0.1,
            "api_key": "never-audit",
            "thinking": thinking,
        }
    )

    assert safe.get("temperature") == 0.1
    assert "api_key" not in safe
    if expected is None:
        assert "thinking" not in safe
    else:
        assert safe["thinking"] == expected


@pytest.mark.parametrize(
    ("runner_error", "expected_code", "expected_message"),
    [
        (
            ProviderExecutionError(
                "https://provider.example/?api_key=SIMULATED_SECRET",
                "request body contains SIMULATED_SECRET",
                retryable=False,
            ),
            "PROVIDER_EXECUTION_FAILED",
            "Provider execution failed; details omitted for safety.",
        ),
        (
            ValueError(
                "https://provider.example/?token=SIMULATED_SECRET "
                "request body contains SIMULATED_SECRET"
            ),
            "RUNNER_EXECUTION_FAILED",
            "Runner execution failed; details omitted for safety.",
        ),
        (
            OSError("local path contains SIMULATED_SECRET"),
            "RUNNER_EXECUTION_FAILED",
            "Runner execution failed; details omitted for safety.",
        ),
        (
            RuntimeError("unexpected failure contains SIMULATED_SECRET"),
            "RUNNER_EXECUTION_FAILED",
            "Runner execution failed; details omitted for safety.",
        ),
    ],
)
def test_g4_main_redacts_exception_details(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    runner_error: Exception,
    expected_code: str,
    expected_message: str,
) -> None:
    import scripts.run_requirement_analysis_v1_g4_sample as runner

    async def fail_run(args):
        raise runner_error

    original_asyncio_run = asyncio.run
    monkeypatch.setattr(runner, "_arguments", lambda: Namespace())
    monkeypatch.setattr(runner, "_run", fail_run)
    monkeypatch.setattr(
        runner.asyncio,
        "run",
        lambda coroutine: original_asyncio_run(coroutine),
    )

    assert main() == 2
    output = capsys.readouterr().err
    payload = json.loads(output)
    assert payload == {
        "status": "failed",
        "error_code": expected_code,
        "message": expected_message,
    }
    assert "SIMULATED_SECRET" not in output
    assert "provider.example" not in output


def test_g4_validation_failure_error_is_redacted() -> None:
    errors = [
        ProviderExecutionError(
            "VALIDATION_FAILED",
            "response included SIMULATED_SECRET and https://private.example/request",
            retryable=False,
        ),
        RuntimeError("parser traceback contains SIMULATED_SECRET and private path"),
    ]

    for error in errors:
        safe_message = _safe_validation_error(error)
        assert safe_message == "Provider response validation failed; details omitted for safety."
        assert "SIMULATED_SECRET" not in safe_message
        assert "private.example" not in safe_message
        assert "private path" not in safe_message


def test_g4_result_writer_publishes_complete_json_without_temp_artifacts(
    tmp_path: Path,
) -> None:
    output_file = tmp_path / "nested" / "result.json"

    _write_result(output_file, {"status": "complete", "value": "测试"})

    assert json.loads(output_file.read_text(encoding="utf-8")) == {
        "status": "complete",
        "value": "测试",
    }
    assert list(output_file.parent.iterdir()) == [output_file]


def test_g4_result_writer_never_overwrites_existing_output(
    tmp_path: Path,
) -> None:
    output_file = tmp_path / "result.json"
    original = '{"original": true}\n'
    output_file.write_text(original, encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        _write_result(output_file, {"replacement": True})

    assert output_file.read_text(encoding="utf-8") == original
    assert list(tmp_path.iterdir()) == [output_file]


def test_g4_result_writer_cleans_temporary_file_when_publish_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import scripts.run_requirement_analysis_v1_g4_sample as runner

    output_file = tmp_path / "result.json"

    def fail_publish(source, destination):
        assert Path(source).exists()
        raise OSError("simulated publish interruption")

    monkeypatch.setattr(runner.os, "link", fail_publish)

    with pytest.raises(OSError, match="simulated publish interruption"):
        _write_result(output_file, {"status": "complete"})

    assert not output_file.exists()
    assert list(tmp_path.iterdir()) == []


def test_g4_provider_metadata_is_bounded_and_allowlisted() -> None:
    diagnostics = _safe_provider_diagnostics(
        {
            "content_length": 123,
            "content_blank": False,
            "reasoning_content_present": True,
            "reasoning_content_length": 456,
            "reasoning_tokens": 78,
            "message_keys": [
                "role",
                "content",
                "reasoning_content",
                "api_key",
                "SIMULATED_SECRET",
            ],
            "provider_error": "https://private.example/?token=SIMULATED_SECRET",
            "nested": {"secret": "SIMULATED_SECRET"},
        }
    )

    assert diagnostics == {
        "content_length": 123,
        "reasoning_content_length": 456,
        "reasoning_tokens": 78,
        "content_blank": False,
        "reasoning_content_present": True,
        "message_keys": ["content", "reasoning_content", "role"],
    }
    assert "SIMULATED_SECRET" not in json.dumps(diagnostics)
    assert "provider_error" not in diagnostics
    assert "nested" not in diagnostics


@pytest.mark.parametrize(
    "value",
    [
        {"content_length": True, "reasoning_tokens": -1, "reasoning_content_length": 10**12},
        {"content_length": "123", "reasoning_tokens": 1.5, "reasoning_content_length": None},
        ["provider supplied diagnostic"],
        "provider supplied diagnostic",
        None,
    ],
)
def test_g4_provider_diagnostics_reject_invalid_shapes_and_values(value: object) -> None:
    safe = _safe_provider_diagnostics(value)
    assert isinstance(safe, dict)
    assert "provider supplied diagnostic" not in json.dumps(safe)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (
            {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46},
            {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46},
        ),
        (
            {
                "prompt_tokens": True,
                "completion_tokens": -1,
                "total_tokens": 10**12,
                "unknown": 999,
                "nested": {"secret": "SIMULATED_SECRET"},
            },
            {},
        ),
        (
            {
                "prompt_tokens": 7,
                "completion_tokens": 1.5,
                "total_tokens": "8",
                "unknown": "SIMULATED_SECRET",
            },
            {"prompt_tokens": 7},
        ),
        (["provider supplied usage"], {}),
        ("SIMULATED_SECRET", {}),
        (None, {}),
    ],
)
def test_g4_provider_usage_is_bounded_and_allowlisted(
    value: object, expected: dict[str, int]
) -> None:
    safe = _safe_provider_usage(value)
    assert safe == expected
    assert "SIMULATED_SECRET" not in json.dumps(safe)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("chatcmpl-123._:-", "chatcmpl-123._:-"),
        ("", None),
        ("x" * 257, None),
        ("request id with spaces", None),
        ("https://provider.example/?token=SIMULATED_SECRET", None),
        (123, None),
        (None, None),
    ],
)
def test_g4_provider_request_id_is_constrained(value: object, expected: str | None) -> None:
    assert _safe_provider_request_id(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("stop", "stop"),
        ("length", "length"),
        ("tool_calls", "tool_calls"),
        ("content_filter", "content_filter"),
        ("function_call", "function_call"),
        ("https://private.example/?token=SIMULATED_SECRET", None),
        ("unknown-provider-state", None),
        (["stop"], None),
        (None, None),
    ],
)
def test_g4_finish_reason_uses_known_values_only(value: object, expected: str | None) -> None:
    assert _safe_finish_reason(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("PROVIDER_UNAVAILABLE", "PROVIDER_UNAVAILABLE"),
        ("PROVIDER_AUTHENTICATION_FAILED", "PROVIDER_AUTHENTICATION_FAILED"),
        ("https://provider.example/?token=SIMULATED_SECRET", "PROVIDER_EXECUTION_FAILED"),
        ("CUSTOM_SECRET_LEAK", "PROVIDER_EXECUTION_FAILED"),
        (None, "PROVIDER_EXECUTION_FAILED"),
    ],
)
def test_g4_provider_error_code_uses_fixed_allowlist(value: object, expected: str) -> None:
    assert _safe_provider_error_code(value) == expected


def test_g4_success_path_filters_provider_metadata_in_audit_and_console(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    import scripts.run_requirement_analysis_v1_g4_sample as runner

    organization_id = UUID("87eafd46-cf05-4c55-a369-542419f5d1fd")
    model_config_id = UUID("054c4838-aaba-4d10-81e2-e770d49e0482")
    output_file = tmp_path / "success-audit.json"

    model = SimpleNamespace(
        id=model_config_id,
        model_code="test-model",
        parameters={"temperature": 0.1, "response_format": {"type": "json_object"}},
        capabilities={"json_mode": True},
    )
    provider = SimpleNamespace(
        id=UUID("11111111-1111-1111-1111-111111111111"),
        display_name="Test Provider",
        base_url="https://provider.example/v1",
    )
    catalog = SimpleNamespace(code="test_catalog", adapter_key="openai_compatible")

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def execute(self, statement):
            return None

        async def rollback(self):
            return None

    class FakeEngine:
        async def dispose(self):
            return None

    completion = SimpleNamespace(
        content='{"validated": true}',
        request_id="https://provider.example/?token=SIMULATED_SECRET",
        finish_reason="provider-state-SIMULATED_SECRET",
        usage={
            "prompt_tokens": 12,
            "completion_tokens": 34,
            "total_tokens": 46,
            "unknown": "SIMULATED_SECRET",
            "nested": {"secret": "SIMULATED_SECRET"},
        },
        diagnostics={
            "content_length": 23,
            "content_blank": False,
            "reasoning_content_present": True,
            "reasoning_content_length": 7,
            "reasoning_tokens": 3,
            "message_keys": ["role", "content", "api_key"],
            "provider_error": "SIMULATED_SECRET",
            "nested": {"secret": "SIMULATED_SECRET"},
        },
    )

    captured_execution_snapshot: dict[str, object] = {}

    class FakeExecutionService:
        def __init__(self, session, secret_store):
            pass

        async def complete_snapshot(self, **kwargs):
            captured_execution_snapshot.update(kwargs["execution_snapshot"])
            return completion

    monkeypatch.setattr(runner, "get_settings", lambda: object())
    monkeypatch.setattr(runner, "create_engine", lambda settings: FakeEngine())
    monkeypatch.setattr(runner, "create_session_factory", lambda engine: FakeSession)
    monkeypatch.setattr(
        runner,
        "_load_model_rows",
        lambda session, org_id: asyncio.sleep(0, result=[(model, provider, catalog)]),
    )
    monkeypatch.setattr(
        runner,
        "_load_frozen_sample",
        lambda path: (
            b"frozen-docx",
            "frozen requirement text",
            {
                "manifest": {"extraction": {"method": "fixture"}},
                "context": {"requirement_source": {"content": "frozen requirement text"}},
                "source_sha256": "source-hash",
                "extracted_text_sha256": "text-hash",
            },
        ),
    )
    monkeypatch.setattr(
        runner,
        "serialize_requirement_context_v1",
        lambda context: "serialized frozen context",
    )
    monkeypatch.setattr(runner, "create_secret_store", lambda settings: object())
    monkeypatch.setattr(runner, "AIModelExecutionService", FakeExecutionService)
    monkeypatch.setattr(
        runner.RequirementAnalysisTaskExecutor,
        "_parse_completion",
        staticmethod(lambda completion, **kwargs: {"validated": True}),
    )

    args = Namespace(
        organization_id=organization_id,
        model_config_id=model_config_id,
        input_file=tmp_path / "frozen-sample.docx",
        output_file=output_file,
        list_models=False,
        experimental_max_tokens=8000,
        disable_thinking=True,
        confirm_send=True,
    )

    assert asyncio.run(runner._run(args)) == 0

    assert captured_execution_snapshot["model_parameters"]["max_tokens"] == 8000
    assert captured_execution_snapshot["model_parameters"]["thinking"] == {"type": "disabled"}

    result = json.loads(output_file.read_text(encoding="utf-8"))
    audit = result["audit"]
    assert audit["model_parameters"] == {
        "max_tokens": 8000,
        "temperature": 0.1,
        "thinking": {"type": "disabled"},
    }
    assert audit["provider_request_id"] is None
    assert audit["finish_reason"] is None
    assert audit["usage"] == {
        "prompt_tokens": 12,
        "completion_tokens": 34,
        "total_tokens": 46,
    }
    assert audit["provider_diagnostics"] == {
        "content_length": 23,
        "reasoning_content_length": 7,
        "reasoning_tokens": 3,
        "content_blank": False,
        "reasoning_content_present": True,
        "message_keys": ["content", "role"],
    }
    assert result["provider_response_raw"] == completion.content
    assert result["validated_result"] == {"validated": True}

    console = json.loads(capsys.readouterr().out)
    assert console["provider_request_id"] is None
    assert console["finish_reason"] is None
    assert console["usage"] == {
        "prompt_tokens": 12,
        "completion_tokens": 34,
        "total_tokens": 46,
    }
    assert console["usage"] == audit["usage"]
    assert console["provider_diagnostics"] == audit["provider_diagnostics"]
    assert "SIMULATED_SECRET" not in json.dumps(audit)
    assert "SIMULATED_SECRET" not in json.dumps(console)


def test_g4_validation_unexpected_exception_is_redacted(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    import scripts.run_requirement_analysis_v1_g4_sample as runner

    organization_id = UUID("87eafd46-cf05-4c55-a369-542419f5d1fd")
    model_config_id = UUID("054c4838-aaba-4d10-81e2-e770d49e0482")
    output_file = tmp_path / "validation-failure-audit.json"

    model = SimpleNamespace(
        id=model_config_id,
        model_code="test-model",
        parameters={"temperature": 0.1, "response_format": {"type": "json_object"}},
        capabilities={"json_mode": True},
    )
    provider = SimpleNamespace(
        id=UUID("11111111-1111-1111-1111-111111111111"),
        display_name="Test Provider",
        base_url="https://provider.example/v1",
    )
    catalog = SimpleNamespace(code="test_catalog", adapter_key="openai_compatible")

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def execute(self, statement):
            return None

        async def rollback(self):
            return None

    class FakeEngine:
        async def dispose(self):
            return None

    completion = SimpleNamespace(
        content='{"validated": true}',
        request_id="https://provider.example/?token=SIMULATED_SECRET",
        finish_reason="provider-state-SIMULATED_SECRET",
        usage={
            "prompt_tokens": 12,
            "completion_tokens": 34,
            "total_tokens": 46,
            "unknown": "SIMULATED_SECRET",
            "nested": {"secret": "SIMULATED_SECRET"},
        },
        diagnostics={
            "content_length": 23,
            "content_blank": False,
            "reasoning_content_present": True,
            "reasoning_content_length": 7,
            "reasoning_tokens": 3,
            "message_keys": ["role", "content", "api_key"],
            "provider_error": "SIMULATED_SECRET",
            "nested": {"secret": "SIMULATED_SECRET"},
        },
    )

    captured_execution_snapshot: dict[str, object] = {}

    class FakeExecutionService:
        def __init__(self, session, secret_store):
            pass

        async def complete_snapshot(self, **kwargs):
            captured_execution_snapshot.update(kwargs["execution_snapshot"])
            return completion

    monkeypatch.setattr(runner, "get_settings", lambda: object())
    monkeypatch.setattr(runner, "create_engine", lambda settings: FakeEngine())
    monkeypatch.setattr(runner, "create_session_factory", lambda engine: FakeSession)
    monkeypatch.setattr(
        runner,
        "_load_model_rows",
        lambda session, org_id: asyncio.sleep(0, result=[(model, provider, catalog)]),
    )
    monkeypatch.setattr(
        runner,
        "_load_frozen_sample",
        lambda path: (
            b"frozen-docx",
            "frozen requirement text",
            {
                "manifest": {"extraction": {"method": "fixture"}},
                "context": {"requirement_source": {"content": "frozen requirement text"}},
                "source_sha256": "source-hash",
                "extracted_text_sha256": "text-hash",
            },
        ),
    )
    monkeypatch.setattr(
        runner,
        "serialize_requirement_context_v1",
        lambda context: "serialized frozen context",
    )
    monkeypatch.setattr(runner, "create_secret_store", lambda settings: object())
    monkeypatch.setattr(runner, "AIModelExecutionService", FakeExecutionService)

    def fail_parse(completion, **kwargs):
        raise RuntimeError("parser failed with SIMULATED_SECRET and https://private.example/trace")

    monkeypatch.setattr(
        runner.RequirementAnalysisTaskExecutor,
        "_parse_completion",
        staticmethod(fail_parse),
    )

    args = Namespace(
        organization_id=organization_id,
        model_config_id=model_config_id,
        input_file=tmp_path / "frozen-sample.docx",
        output_file=output_file,
        list_models=False,
        experimental_max_tokens=8000,
        disable_thinking=True,
        confirm_send=True,
    )

    assert asyncio.run(runner._run(args)) == 3

    assert captured_execution_snapshot["model_parameters"]["max_tokens"] == 8000
    assert captured_execution_snapshot["model_parameters"]["thinking"] == {"type": "disabled"}

    result = json.loads(output_file.read_text(encoding="utf-8"))
    audit = result["audit"]
    assert audit["attempt_status"] == "provider_call_succeeded"
    assert audit["validation_status"] == "failed"
    assert (
        audit["validation_error"]
        == "Provider response validation failed; details omitted for safety."
    )
    assert audit["usage"] == {
        "prompt_tokens": 12,
        "completion_tokens": 34,
        "total_tokens": 46,
    }
    assert result["provider_response_raw"] == completion.content
    assert result["validated_result"] is None
    assert "SIMULATED_SECRET" not in json.dumps(audit)
    assert "private.example" not in json.dumps(audit)

    console = json.loads(capsys.readouterr().out)
    assert console["status"] == "validation_failed"
    assert console["validation_status"] == "failed"
    assert "SIMULATED_SECRET" not in json.dumps(console)
    assert "private.example" not in json.dumps(console)
