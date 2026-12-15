"""Input-aware evidence provenance checks for Requirement Analysis 1.0."""

from __future__ import annotations

from typing import Any

from app.requirements.analysis_schema_v1 import RequirementAnalysisV1Payload


class RequirementAnalysisV1EvidenceSourceError(ValueError):
    """Raised when model evidence cannot be traced to the frozen task context."""


def validate_requirement_analysis_v1_evidence_sources(
    payload: RequirementAnalysisV1Payload,
    context: dict[str, Any],
) -> None:
    """Verify source identities and quoted excerpts against the exact frozen inputs.

    This check complements (and does not replace or modify) the frozen
    RequirementAnalysisV1BusinessValidator contract.
    """
    raw_sources: list[tuple[str, dict[str, Any]]] = []
    requirement_source = context.get("requirement_source")
    if isinstance(requirement_source, dict):
        raw_sources.append(("requirement_text", requirement_source))
    for collection_name in ("project_context_sources", "confirmed_clarifications"):
        collection = context.get(collection_name, [])
        if not isinstance(collection, list):
            raise RequirementAnalysisV1EvidenceSourceError(
                f"{collection_name} must be an array in the frozen context"
            )
        for source in collection:
            if isinstance(source, dict):
                raw_sources.append(("project_context", source))

    source_index: dict[tuple[str, str, str, str], tuple[str, str]] = {}
    for expected_type, source in raw_sources:
        source_ref = source.get("source_ref")
        content = source.get("content")
        if not isinstance(source_ref, dict) or not isinstance(content, str):
            raise RequirementAnalysisV1EvidenceSourceError(
                "Frozen context contains a source without source_ref or string content"
            )
        ref_values = [
            source_ref.get(field)
            for field in ("source_id", "source_name", "source_version", "location")
        ]
        if not all(isinstance(value, str) and value.strip() for value in ref_values):
            raise RequirementAnalysisV1EvidenceSourceError(
                "Frozen context contains an incomplete source identity"
            )
        key = (
            str(ref_values[0]),
            str(ref_values[1]),
            str(ref_values[2]),
            str(ref_values[3]),
        )
        if key in source_index:
            raise RequirementAnalysisV1EvidenceSourceError(
                f"Frozen context contains a duplicate source identity: {key[0]}"
            )
        source_index[key] = (expected_type, content)

    evidence_items: list[dict[str, Any]] = []
    analysis_result = payload.analysis_result.model_dump(mode="python")
    for collection_name in (
        "business_rules",
        "preconditions",
        "states",
        "state_transitions",
        "numeric_constraints",
        "exception_cases",
        "non_functional_requirements",
        "design_risks",
    ):
        collection = analysis_result.get(collection_name, [])
        if isinstance(collection, list):
            for item in collection:
                if isinstance(item, dict) and isinstance(item.get("evidence"), list):
                    evidence_items.extend(
                        evidence for evidence in item["evidence"] if isinstance(evidence, dict)
                    )
    for question in payload.questions:
        evidence_items.extend(
            item.model_dump(mode="python") for item in question.evidence
        )

    for evidence in evidence_items:
        source_type = evidence.get("source_type")
        if source_type == "missing_evidence":
            continue
        source_ref = evidence.get("source_ref")
        if not isinstance(source_ref, dict):
            raise RequirementAnalysisV1EvidenceSourceError(
                f"Evidence {evidence.get('evidence_id')} has no source_ref"
            )
        ref_values = [
            source_ref.get(field)
            for field in ("source_id", "source_name", "source_version", "location")
        ]
        key = (
            str(ref_values[0]),
            str(ref_values[1]),
            str(ref_values[2]),
            str(ref_values[3]),
        )
        source = source_index.get(key)
        if source is None:
            raise RequirementAnalysisV1EvidenceSourceError(
                f"Evidence {evidence.get('evidence_id')} references a source outside "
                "the frozen context"
            )
        actual_type, source_content = source
        if source_type in {"requirement_text", "project_context"} and source_type != actual_type:
            raise RequirementAnalysisV1EvidenceSourceError(
                f"Evidence {evidence.get('evidence_id')} uses the wrong source_type"
            )
        excerpt = evidence.get("excerpt")
        if not isinstance(excerpt, str):
            raise RequirementAnalysisV1EvidenceSourceError(
                f"Evidence {evidence.get('evidence_id')} excerpt must be a string"
            )
        if source_type in {"requirement_text", "project_context"} and not excerpt:
            raise RequirementAnalysisV1EvidenceSourceError(
                f"Evidence {evidence.get('evidence_id')} requires a non-empty source excerpt"
            )
        if excerpt and excerpt not in source_content:
            raise RequirementAnalysisV1EvidenceSourceError(
                f"Evidence {evidence.get('evidence_id')} excerpt is not present in its source"
            )
