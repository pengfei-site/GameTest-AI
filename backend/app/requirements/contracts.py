"""Requirement Analysis 1.0 is the only supported business contract."""

from __future__ import annotations

REQUIREMENT_ANALYSIS_CONTRACT_VERSION = "requirement-analysis-1.0"
REQUIREMENT_ANALYSIS_CONTRACT_ENABLED = False


def validate_requirement_analysis_identity(
    analysis_contract_version: str | None,
    analysis_schema_version: str,
) -> None:
    """Reject V2 identities; recognize only the frozen 1.0 contract for new work.

    The formal 1.0 contract remains gated until sample regression and explicit
    activation approval. Historical records are read without re-validating
    their stored contract identity.
    """
    if analysis_schema_version == "1.0" and analysis_contract_version in (
        None,
        REQUIREMENT_ANALYSIS_CONTRACT_VERSION,
    ):
        return

    raise ValueError(
        "Only the formal Requirement Analysis 1.0 contract is supported for new work"
    )


def ensure_requirement_analysis_contract_enabled(
    analysis_contract_version: str | None,
) -> None:
    """Keep the formal contract gated until sample validation and user approval."""
    if analysis_contract_version not in (None, REQUIREMENT_ANALYSIS_CONTRACT_VERSION):
        raise ValueError("Only Requirement Analysis 1.0 can be executed")
    if (
        analysis_contract_version == REQUIREMENT_ANALYSIS_CONTRACT_VERSION
        and not REQUIREMENT_ANALYSIS_CONTRACT_ENABLED
    ):
        raise ValueError(
            "Requirement Analysis 1.0 is implemented but not enabled; "
            "complete sample validation and obtain explicit activation approval"
        )
