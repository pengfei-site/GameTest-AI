"""Business-level validation for the frozen Requirement Analysis 1.0 contract.

This validator runs after Pydantic/JSON Schema structural validation. It checks
cross-object references, IDs, evidence identity/consistency, and deterministic
numeric/transition duplication only. It does not infer source truth or semantics
that are not represented explicitly in the payload.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.requirements.analysis_schema_v1 import RequirementAnalysisV1Payload

OBJECT_ID_FIELDS: dict[str, tuple[str, re.Pattern[str]]] = {
    "business_rules": ("business_rule_id", re.compile(r"^BR[0-9]{3,}$")),
    "preconditions": ("precondition_id", re.compile(r"^PRE[0-9]{3,}$")),
    "states": ("state_id", re.compile(r"^ST[0-9]{3,}$")),
    "state_transitions": ("transition_id", re.compile(r"^TR[0-9]{3,}$")),
    "numeric_constraints": ("numeric_constraint_id", re.compile(r"^NUM[0-9]{3,}$")),
    "exception_cases": ("exception_case_id", re.compile(r"^EX[0-9]{3,}$")),
    "non_functional_requirements": ("nfr_id", re.compile(r"^NFR[0-9]{3,}$")),
    "design_risks": ("design_risk_id", re.compile(r"^RSK[0-9]{3,}$")),
}

# Explicit, dimension-safe conversions for the units named in the frozen contract.
# Unknown units are compared only with the exact same unit string.
UNIT_FACTORS: dict[str, tuple[str, Decimal]] = {
    "ratio": ("ratio", Decimal("1")),
    "percent": ("ratio", Decimal("0.01")),
    "s": ("time", Decimal("1")),
    "ms": ("time", Decimal("0.001")),
    "min": ("time", Decimal("60")),
    "h": ("time", Decimal("3600")),
    "m": ("length", Decimal("1")),
    "km": ("length", Decimal("1000")),
    "kg": ("mass", Decimal("1")),
    "g": ("mass", Decimal("0.001")),
    "count": ("count", Decimal("1")),
    "times": ("times", Decimal("1")),
    "frame": ("frame", Decimal("1")),
}


class RequirementAnalysisV1BusinessValidator:
    """Validate cross-object business invariants without rewriting the payload."""

    NAME = "requirement_analysis_business_v1"
    VERSION = "1.0.0"

    def validate(self, payload: RequirementAnalysisV1Payload) -> list[dict[str, object]]:
        errors: list[dict[str, object]] = []
        result = payload.analysis_result
        collections = {name: getattr(result, name) for name in OBJECT_ID_FIELDS}
        object_map: dict[tuple[str, str], Any] = {}

        for collection_name, items in collections.items():
            id_field, _ = OBJECT_ID_FIELDS[collection_name]
            seen: set[str] = set()
            for index, item in enumerate(items):
                object_id = getattr(item, id_field)
                if object_id in seen:
                    errors.append(
                        self._issue(
                            "DUPLICATE_OBJECT_ID",
                            f"{collection_name} contains duplicate ID {object_id}",
                            [collection_name, index, id_field],
                        )
                    )
                    continue
                seen.add(object_id)
                object_map[(collection_name, object_id)] = item

        question_ids: set[str] = set()
        for index, question in enumerate(payload.questions):
            if question.question_id in question_ids:
                errors.append(
                    self._issue(
                        "DUPLICATE_QUESTION_ID",
                        f"questions contains duplicate ID {question.question_id}",
                        ["questions", index, "question_id"],
                    )
                )
            question_ids.add(question.question_id)

        warning_ids: set[str] = set()
        for index, warning in enumerate(result.analysis_warnings):
            if warning.warning_id in warning_ids:
                errors.append(
                    self._issue(
                        "DUPLICATE_WARNING_ID",
                        f"analysis_warnings contains duplicate ID {warning.warning_id}",
                        ["analysis_result", "analysis_warnings", index, "warning_id"],
                    )
                )
            warning_ids.add(warning.warning_id)

        self._validate_references(collections, object_map, payload, errors)
        self._validate_state_transitions(result.state_transitions, object_map, errors)
        self._validate_confirmation_links(collections, payload, errors)
        self._validate_evidence(collections, payload, errors)
        self._validate_numeric_constraints(result.numeric_constraints, errors)
        self._validate_duplicate_transitions(result.state_transitions, errors)
        self._validate_duplicate_warnings(result.analysis_warnings, errors)
        return errors

    def validate_or_raise(self, payload: RequirementAnalysisV1Payload) -> None:
        errors = self.validate(payload)
        if errors:
            summary = "; ".join(str(item["message"]) for item in errors)
            raise RequirementAnalysisV1BusinessValidationError(errors, summary)

    def _validate_references(
        self,
        collections: dict[str, list[Any]],
        object_map: dict[tuple[str, str], Any],
        payload: RequirementAnalysisV1Payload,
        errors: list[dict[str, object]],
    ) -> None:
        owners: list[tuple[str, str, Any, list[object]]] = []
        for collection_name, items in collections.items():
            id_field, _ = OBJECT_ID_FIELDS[collection_name]
            for index, item in enumerate(items):
                owners.append(
                    (
                        collection_name,
                        getattr(item, id_field),
                        item.related_refs,
                        ["analysis_result", collection_name, index, "related_refs"],
                    )
                )
        for index, question in enumerate(payload.questions):
            owners.append(
                (
                    "questions",
                    question.question_id,
                    question.related_refs,
                    ["questions", index, "related_refs"],
                )
            )
        for index, warning in enumerate(payload.analysis_result.analysis_warnings):
            owners.append(
                (
                    "analysis_warnings",
                    warning.warning_id,
                    warning.related_refs,
                    ["analysis_result", "analysis_warnings", index, "related_refs"],
                )
            )

        for owner_type, owner_id, refs, path in owners:
            seen_refs: set[tuple[str, str]] = set()
            for ref_index, reference in enumerate(refs):
                key = (reference.object_type, reference.object_id)
                ref_path = [*path, ref_index]
                if key in seen_refs:
                    errors.append(
                        self._issue(
                            "DUPLICATE_RELATED_REF",
                            f"duplicate related reference {key[0]}:{key[1]}",
                            ref_path,
                        )
                    )
                    continue
                seen_refs.add(key)
                target_pattern = OBJECT_ID_FIELDS[key[0]][1]
                if not target_pattern.fullmatch(reference.object_id):
                    errors.append(
                        self._issue(
                            "RELATED_REF_ID_FORMAT_INVALID",
                            f"invalid ID format for {key[0]}:{key[1]}",
                            [*ref_path, "object_id"],
                        )
                    )
                    continue
                if key not in object_map:
                    errors.append(
                        self._issue(
                            "RELATED_REF_TARGET_NOT_FOUND",
                            f"related reference target does not exist: {key[0]}:{key[1]}",
                            ref_path,
                        )
                    )
                if owner_type in OBJECT_ID_FIELDS and key == (owner_type, owner_id):
                    errors.append(
                        self._issue(
                            "RELATED_REF_SELF_REFERENCE",
                            f"{owner_type}:{owner_id} must not reference itself",
                            ref_path,
                        )
                    )

    def _validate_state_transitions(
        self,
        transitions: list[Any],
        object_map: dict[tuple[str, str], Any],
        errors: list[dict[str, object]],
    ) -> None:
        state_pattern = OBJECT_ID_FIELDS["states"][1]
        for index, transition in enumerate(transitions):
            for field_name in ("from_state_ref", "to_state_ref"):
                state_id = getattr(transition, field_name)
                path = ["analysis_result", "state_transitions", index, field_name]
                if not state_pattern.fullmatch(state_id):
                    errors.append(
                        self._issue(
                            "STATE_REF_ID_FORMAT_INVALID",
                            f"{field_name} must use the ST ID format",
                            path,
                        )
                    )
                elif ("states", state_id) not in object_map:
                    errors.append(
                        self._issue(
                            "STATE_REF_TARGET_NOT_FOUND",
                            f"{field_name} references unknown state {state_id}",
                            path,
                        )
                    )
            if transition.from_state_ref == transition.to_state_ref:
                errors.append(
                    self._issue(
                        "STATE_TRANSITION_SELF_LOOP",
                        "from_state_ref and to_state_ref must be different",
                        ["analysis_result", "state_transitions", index],
                    )
                )

    def _validate_confirmation_links(
        self,
        collections: dict[str, list[Any]],
        payload: RequirementAnalysisV1Payload,
        errors: list[dict[str, object]],
    ) -> None:
        question_refs = {
            (ref.object_type, ref.object_id)
            for question in payload.questions
            for ref in question.related_refs
        }
        for collection_name, items in collections.items():
            id_field, _ = OBJECT_ID_FIELDS[collection_name]
            for index, item in enumerate(items):
                object_key = (collection_name, getattr(item, id_field))
                if item.status == "needs_confirmation" and object_key not in question_refs:
                    errors.append(
                        self._issue(
                            "NEEDS_CONFIRMATION_WITHOUT_QUESTION",
                            (
                                f"{collection_name}:{object_key[1]} must be referenced "
                                "by at least one Question"
                            ),
                            ["analysis_result", collection_name, index, "status"],
                        )
                    )
                if item.status == "confirmed" and not any(
                    evidence.source_type in {"requirement_text", "project_context"}
                    for evidence in item.evidence
                ):
                    errors.append(
                        self._issue(
                            "CONFIRMED_WITHOUT_DIRECT_EVIDENCE",
                            f"{collection_name}:{object_key[1]} requires direct evidence",
                            ["analysis_result", collection_name, index, "evidence"],
                        )
                    )

    def _validate_evidence(
        self,
        collections: dict[str, list[Any]],
        payload: RequirementAnalysisV1Payload,
        errors: list[dict[str, object]],
    ) -> None:
        evidence_by_id: dict[str, str] = {}
        evidence_id_by_content: dict[str, str] = {}
        source_identity: dict[str, tuple[str, str]] = {}

        evidence_owners: list[tuple[list[object], list[Any]]] = []
        for collection_name, items in collections.items():
            for index, item in enumerate(items):
                evidence_owners.append(
                    (["analysis_result", collection_name, index, "evidence"], item.evidence)
                )
        for index, question in enumerate(payload.questions):
            evidence_owners.append((["questions", index, "evidence"], question.evidence))

        for owner_path, evidence_items in evidence_owners:
            for evidence_index, evidence in enumerate(evidence_items):
                path = [*owner_path, evidence_index]
                evidence_data = evidence.model_dump(mode="json")
                content = json.dumps(
                    evidence_data,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                evidence_identity = dict(evidence_data)
                evidence_identity.pop("evidence_id", None)
                content_identity = json.dumps(
                    evidence_identity,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                prior_content = evidence_by_id.get(evidence.evidence_id)
                if prior_content is not None and prior_content != content:
                    errors.append(
                        self._issue(
                            "EVIDENCE_ID_CONTENT_MISMATCH",
                            f"evidence_id {evidence.evidence_id} is reused with different content",
                            path,
                        )
                    )
                else:
                    evidence_by_id[evidence.evidence_id] = content

                prior_id = evidence_id_by_content.get(content_identity)
                if prior_id is not None and prior_id != evidence.evidence_id:
                    errors.append(
                        self._issue(
                            "DUPLICATE_EVIDENCE_DIFFERENT_ID",
                            (
                                f"identical Evidence content uses both {prior_id} "
                                f"and {evidence.evidence_id}"
                            ),
                            path,
                        )
                    )
                else:
                    evidence_id_by_content[content_identity] = evidence.evidence_id

                if evidence.source_ref is not None:
                    source = evidence.source_ref
                    identity = (source.source_name, source.source_version)
                    prior_identity = source_identity.get(source.source_id)
                    if prior_identity is not None and prior_identity != identity:
                        errors.append(
                            self._issue(
                                "SOURCE_REF_IDENTITY_MISMATCH",
                                (
                                    f"source_id {source.source_id} has inconsistent "
                                    "name/version metadata"
                                ),
                                path,
                            )
                        )
                    else:
                        source_identity[source.source_id] = identity

    def _validate_numeric_constraints(
        self,
        constraints: list[Any],
        errors: list[dict[str, object]],
    ) -> None:
        seen: dict[tuple[object, ...], int] = {}
        for index, item in enumerate(constraints):
            path = ["analysis_result", "numeric_constraints", index]
            unit = self._unit_identity(item.unit)
            factor = unit[1]
            expression = self._numeric_expression(item, factor)
            if item.operator is not None and item.range is not None:
                if item.operator != "eq":
                    errors.append(
                        self._issue(
                            "NUMERIC_EXPRESSION_CONFLICT",
                            "operator/value and range do not describe the same numeric set",
                            path,
                        )
                    )
                else:
                    value = self._decimal(item.value) * factor
                    minimum = self._decimal(item.range.min) * factor
                    maximum = self._decimal(item.range.max) * factor
                    if not (
                        minimum == maximum == value
                        and item.range.min_inclusive
                        and item.range.max_inclusive
                    ):
                        errors.append(
                            self._issue(
                                "NUMERIC_EXPRESSION_CONFLICT",
                                "operator/value and range do not describe the same numeric set",
                                path,
                            )
                        )
            key = (
                item.subject,
                item.attribute,
                item.scope,
                unit[0],
                expression,
            )
            if key in seen:
                errors.append(
                    self._issue(
                        "DUPLICATE_NUMERIC_CONSTRAINT",
                        (
                            "numeric constraint duplicates "
                            f"analysis_result.numeric_constraints[{seen[key]}] "
                            "after supported unit conversion"
                        ),
                        path,
                    )
                )
            else:
                seen[key] = index

    def _validate_duplicate_transitions(
        self,
        transitions: list[Any],
        errors: list[dict[str, object]],
    ) -> None:
        seen: dict[tuple[object, ...], int] = {}
        for index, transition in enumerate(transitions):
            trigger = self._canonical_conditions(transition.trigger_conditions)
            key = (
                transition.from_state_ref,
                transition.to_state_ref,
                trigger,
                self._normalize_text(transition.expected_behavior),
            )
            if key in seen:
                errors.append(
                    self._issue(
                        "DUPLICATE_STATE_TRANSITION",
                        (
                            "state transition duplicates "
                            f"analysis_result.state_transitions[{seen[key]}] "
                            "on states, trigger conditions, and expected behavior"
                        ),
                        ["analysis_result", "state_transitions", index],
                    )
                )
            else:
                seen[key] = index

    def _validate_duplicate_warnings(
        self,
        warnings: list[Any],
        errors: list[dict[str, object]],
    ) -> None:
        seen: dict[str, int] = {}
        for index, warning in enumerate(warnings):
            signature = {
                "category": warning.category,
                "description": warning.description,
                "related_refs": sorted(
                    (ref.object_type, ref.object_id) for ref in warning.related_refs
                ),
                "severity": warning.severity,
            }
            fingerprint = json.dumps(signature, ensure_ascii=False, sort_keys=True)
            if fingerprint in seen:
                errors.append(
                    self._issue(
                        "DUPLICATE_WARNING",
                        (
                            "warning duplicates analysis_result.analysis_warnings"
                            f"[{seen[fingerprint]}]"
                        ),
                        ["analysis_result", "analysis_warnings", index],
                    )
                )
            else:
                seen[fingerprint] = index

    @staticmethod
    def _canonical_conditions(conditions: Any) -> str:
        items = [
            json.dumps(item.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
            for item in conditions.items
        ]
        return json.dumps(
            {"logic": conditions.logic, "items": sorted(items)},
            ensure_ascii=False,
            sort_keys=True,
        )

    @staticmethod
    def _normalize_text(value: str) -> str:
        return " ".join(value.casefold().split())

    @staticmethod
    def _decimal(value: int | float) -> Decimal:
        try:
            return Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError("numeric constraint contains an invalid decimal value") from exc

    @staticmethod
    def _unit_identity(unit: str) -> tuple[str, Decimal]:
        return UNIT_FACTORS.get(unit, (f"unit:{unit}", Decimal("1")))

    @classmethod
    def _numeric_expression(cls, item: Any, factor: Decimal) -> tuple[object, ...]:
        if item.range is not None:
            minimum = cls._decimal(item.range.min) * factor
            maximum = cls._decimal(item.range.max) * factor
            return (
                "range",
                minimum,
                maximum,
                item.range.min_inclusive,
                item.range.max_inclusive,
            )
        value = cls._decimal(item.value) * factor
        if item.operator == "eq":
            return ("range", value, value, True, True)
        return ("operator", item.operator, value)

    @staticmethod
    def _issue(code: str, message: str, location: list[object]) -> dict[str, object]:
        return {"code": code, "message": message, "location": location}


class RequirementAnalysisV1BusinessValidationError(ValueError):
    def __init__(self, errors: list[dict[str, object]], message: str) -> None:
        super().__init__(message)
        self.errors = errors
