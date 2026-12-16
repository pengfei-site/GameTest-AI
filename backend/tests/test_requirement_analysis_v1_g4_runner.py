from __future__ import annotations

import hashlib
import sys

import pytest

from scripts.run_requirement_analysis_v1_g4_sample import (
    _apply_g4_experimental_overrides,
    _arguments,
    _prompt_sha256,
    _safe_model_parameters,
    _safe_response_format,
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
