"""Requirement-analysis business contract identity and compatibility rules."""

from __future__ import annotations

REQUIREMENT_ANALYSIS_CONTRACT_VERSION = "requirement-analysis-1.0"
LEGACY_REQUIREMENT_ANALYSIS_SCHEMA_VERSIONS = frozenset({"1.0", "2.0"})


def validate_requirement_analysis_identity(
    analysis_contract_version: str | None,
    analysis_schema_version: str,
) -> None:
    """Validate the only recognized contract/schema identity combinations.

    The formal 1.0 contract is recognized as an identity, but remains gated
    until its dedicated schema, validator, and prompt are implemented.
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
    """Fail closed for the formal contract until its complete runtime exists."""
    if analysis_contract_version is not None:
        raise ValueError(
            "Requirement Analysis 1.0 is not enabled: its dedicated schema, "
            "validator, and prompt are not yet implemented"
        )
