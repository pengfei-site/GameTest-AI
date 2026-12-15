"""Requirement-analysis business contract identity and compatibility rules."""

from __future__ import annotations

REQUIREMENT_ANALYSIS_CONTRACT_VERSION = "requirement-analysis-1.0"
REQUIREMENT_ANALYSIS_CONTRACT_ENABLED = False
LEGACY_REQUIREMENT_ANALYSIS_SCHEMA_VERSIONS = frozenset({"1.0", "2.0"})


def validate_requirement_analysis_identity(
    analysis_contract_version: str | None,
    analysis_schema_version: str,
) -> None:
    """Validate the only recognized contract/schema identity combinations.

    The formal 1.0 contract is recognized as an identity. Its dedicated
    schema, validator, prompt, and execution adapters are implemented, but
    creation and execution remain gated pending sample regression and explicit
    activation approval.
    """
    if analysis_contract_version is None:
        if analysis_schema_version in LEGACY_REQUIREMENT_ANALYSIS_SCHEMA_VERSIONS:
            return
        raise ValueError("Unsupported requirement analysis schema version for legacy contract")

    if (
        analysis_contract_version == REQUIREMENT_ANALYSIS_CONTRACT_VERSION
        and analysis_schema_version == "1.0"
    ):
        return

    raise ValueError("Unsupported requirement analysis contract/schema combination")


def ensure_requirement_analysis_contract_enabled(
    analysis_contract_version: str | None,
) -> None:
    """Keep the formal contract gated until sample validation and user activation."""
    if analysis_contract_version is not None and not REQUIREMENT_ANALYSIS_CONTRACT_ENABLED:
        raise ValueError(
            "Requirement Analysis 1.0 is implemented but not enabled; "
            "register and activate its Prompt Version only after validation and approval"
        )
