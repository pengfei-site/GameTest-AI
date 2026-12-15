from __future__ import annotations

from scripts.run_requirement_analysis_v1_g4_sample import (
    _apply_g4_experimental_overrides,
    _safe_model_parameters,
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
