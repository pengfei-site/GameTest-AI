from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import TypeGuard

from pydantic import ValidationError

from app.test_points.models_v2 import TestPointV2Payload


class TestPointV2ContentValidator:
    """Validate TestPoint V2 payloads against the frozen Requirement Analysis V2 snapshot."""

    NAME = "test_point_content_v2"
    VERSION = "2.0.0"
    DUPLICATE_WARNING_THRESHOLD = 0.85
    PARAMETERIZED_CANDIDATE_THRESHOLD = 0.60

    SOURCE_FIELDS = {
        "business_rule": ("business_rules", "rule_id", re.compile(r"^R[0-9]{3,}$")),
        "design_intent": ("design_intents", "intent_id", re.compile(r"^DI[0-9]{3,}$")),
        "design_risk": ("design_risks", "risk_id", re.compile(r"^DR[0-9]{3,}$")),
    }

    def validate(self, content: object, requirement_context: object) -> dict[str, object]:
        errors: list[dict[str, object]] = []
        warnings: list[dict[str, object]] = []
        candidates: list[dict[str, object]] = []

        if not isinstance(content, dict):
            errors.append(self._issue("CONTENT_NOT_OBJECT", "content must be an object"))
            return self._report(0, errors, warnings, candidates)

        try:
            payload = TestPointV2Payload.model_validate(content)
        except ValidationError as exc:
            for item in exc.errors():
                errors.append(
                    self._issue(
                        "SCHEMA_VALIDATION_FAILED",
                        item["msg"],
                        location=list(item["loc"]),
                        error_type=item["type"],
                    )
                )
            return self._report(self._count_points(content), errors, warnings, candidates)

        source_map = self._source_map(requirement_context, errors)
        if source_map is None:
            return self._report(len(payload.test_points), errors, warnings, candidates)

        point_map = {point.point_id: point for point in payload.test_points}
        referenced_sources: dict[tuple[str, str], set[str]] = {}
        for point in payload.test_points:
            for reference in point.source_references:
                source_reference_key = (reference.source_type, reference.source_id)
                if source_reference_key not in source_map:
                    errors.append(
                        self._issue(
                            "UNKNOWN_SOURCE_REFERENCE",
                            (
                                f"{point.point_id} references unknown source "
                                f"{source_reference_key[0]}:{source_reference_key[1]}"
                            ),
                            point_id=point.point_id,
                            source_type=source_reference_key[0],
                            source_id=source_reference_key[1],
                        )
                    )
                referenced_sources.setdefault(source_reference_key, set()).add(point.point_id)

        coverage_map = {
            (item.source_type, item.source_id): item
            for item in payload.coverage_summary.source_coverage
        }
        for source_key in sorted(source_map):
            if source_key not in coverage_map:
                errors.append(
                    self._issue(
                        "SOURCE_COVERAGE_MISSING",
                        f"missing coverage record for {source_key[0]}:{source_key[1]}",
                        source_type=source_key[0],
                        source_id=source_key[1],
                    )
                )

        for coverage_key, coverage in coverage_map.items():
            if coverage_key not in source_map:
                errors.append(
                    self._issue(
                        "UNKNOWN_COVERAGE_SOURCE",
                        (
                            f"coverage references unknown source "
                            f"{coverage_key[0]}:{coverage_key[1]}"
                        ),
                        source_type=coverage_key[0],
                        source_id=coverage_key[1],
                    )
                )
                continue

            expected_point_ids = referenced_sources.get(coverage_key, set())
            declared_point_ids = set(coverage.test_point_ids)
            unknown_points = declared_point_ids - set(point_map)
            if unknown_points:
                errors.append(
                    self._issue(
                        "UNKNOWN_COVERAGE_TEST_POINT",
                        (
                            f"coverage for {coverage_key[0]}:{coverage_key[1]} "
                            "references unknown test points"
                        ),
                        source_type=coverage_key[0],
                        source_id=coverage_key[1],
                        point_ids=sorted(unknown_points),
                    )
                )

            not_referencing = declared_point_ids - expected_point_ids
            if not_referencing:
                errors.append(
                    self._issue(
                        "COVERAGE_REFERENCE_MISMATCH",
                        (
                            f"coverage for {coverage_key[0]}:{coverage_key[1]} "
                            "lists test points that do not reference it"
                        ),
                        source_type=coverage_key[0],
                        source_id=coverage_key[1],
                        point_ids=sorted(not_referencing),
                    )
                )

            omitted_points = expected_point_ids - declared_point_ids
            if omitted_points:
                errors.append(
                    self._issue(
                        "COVERAGE_OMITS_REFERENCING_TEST_POINT",
                        (
                            f"coverage for {coverage_key[0]}:{coverage_key[1]} "
                            "omits referencing test points"
                        ),
                        source_type=coverage_key[0],
                        source_id=coverage_key[1],
                        point_ids=sorted(omitted_points),
                    )
                )

        valid_points = [
            {
                "point_id": point.point_id,
                "title": point.title,
                "objective": point.objective,
                "test_dimensions": " ".join(point.test_dimensions),
                "input_conditions": " ".join(point.input_conditions),
            }
            for point in payload.test_points
        ]
        self._check_similarity(valid_points, warnings, candidates)
        return self._report(len(payload.test_points), errors, warnings, candidates)

    def _source_map(
        self,
        requirement_context: object,
        errors: list[dict[str, object]],
    ) -> set[tuple[str, str]] | None:
        source: object = requirement_context
        if isinstance(source, dict) and "analysis_result" in source:
            source = source.get("analysis_result")
        if not isinstance(source, dict):
            errors.append(
                self._issue(
                    "REQUIREMENT_CONTEXT_INVALID",
                    "requirement context must be a frozen analysis_result object or wrapper",
                )
            )
            return None

        result: set[tuple[str, str]] = set()
        for source_type, (field_name, id_field, pattern) in self.SOURCE_FIELDS.items():
            raw_items = source.get(field_name)
            if not isinstance(raw_items, list):
                errors.append(
                    self._issue(
                        "REQUIREMENT_CONTEXT_INVALID",
                        f"analysis_result.{field_name} must be an array",
                        field=field_name,
                    )
                )
                continue

            seen_ids: set[str] = set()
            for index, raw_item in enumerate(raw_items):
                if not isinstance(raw_item, dict):
                    errors.append(
                        self._issue(
                            "REQUIREMENT_CONTEXT_INVALID",
                            f"analysis_result.{field_name}[{index}] must be an object",
                            field=field_name,
                            index=index,
                        )
                    )
                    continue
                source_id = raw_item.get(id_field)
                if not self._non_empty_string(source_id) or not pattern.fullmatch(
                    source_id.strip()
                ):
                    errors.append(
                        self._issue(
                            "REQUIREMENT_CONTEXT_INVALID",
                            (
                                f"analysis_result.{field_name}[{index}].{id_field} "
                                "has an invalid value"
                            ),
                            field=field_name,
                            index=index,
                        )
                    )
                    continue
                normalized_id = source_id.strip()
                if normalized_id in seen_ids:
                    errors.append(
                        self._issue(
                            "DUPLICATE_CONTEXT_SOURCE_ID",
                            f"duplicate {source_type} source ID: {normalized_id}",
                            source_type=source_type,
                            source_id=normalized_id,
                        )
                    )
                    continue
                seen_ids.add(normalized_id)
                result.add((source_type, normalized_id))

        if any(item["code"] == "REQUIREMENT_CONTEXT_INVALID" for item in errors):
            return None
        return result

    def _check_similarity(
        self,
        points: list[dict[str, str]],
        warnings: list[dict[str, object]],
        candidates: list[dict[str, object]],
    ) -> None:
        for index, point_a in enumerate(points):
            for point_b in points[index + 1 :]:
                scores = {
                    field: self._similarity(point_a[field], point_b[field])
                    for field in ("title", "objective", "test_dimensions", "input_conditions")
                }
                score = (
                    scores["title"] * 0.25
                    + scores["objective"] * 0.35
                    + scores["test_dimensions"] * 0.20
                    + scores["input_conditions"] * 0.20
                )
                raw_scores = {
                    field: self._similarity(point_a[field], point_b[field], remove_numbers=False)
                    for field in ("title", "objective", "test_dimensions", "input_conditions")
                }
                raw_score = (
                    raw_scores["title"] * 0.25
                    + raw_scores["objective"] * 0.35
                    + raw_scores["test_dimensions"] * 0.20
                    + raw_scores["input_conditions"] * 0.20
                )
                point_ids = [point_a["point_id"], point_b["point_id"]]
                if score >= self.DUPLICATE_WARNING_THRESHOLD and raw_score >= 0.98:
                    warnings.append(
                        self._issue(
                            "POSSIBLE_DUPLICATE",
                            (
                                f"{point_ids[0]} and {point_ids[1]} may be duplicates "
                                f"(similarity {score:.2f})"
                            ),
                            point_ids=point_ids,
                            similarity=round(score, 2),
                        )
                    )
                elif score >= self.PARAMETERIZED_CANDIDATE_THRESHOLD:
                    candidates.append(
                        {
                            "point_ids": point_ids,
                            "similarity": round(score, 2),
                            "reason": (
                                "Similar objective and dimensions with potentially different "
                                "input conditions; evaluate parameterization"
                            ),
                        }
                    )

    @staticmethod
    def _normalize_text(value: str, *, remove_numbers: bool = True) -> str:
        normalized = value.casefold()
        if remove_numbers:
            normalized = re.sub(r"\d+(?:\.\d+)?", "", normalized)
        return re.sub(r"[\W_]+", "", normalized)

    @classmethod
    def _similarity(cls, text_a: str, text_b: str, *, remove_numbers: bool = True) -> float:
        normalized_a = cls._normalize_text(text_a, remove_numbers=remove_numbers)
        normalized_b = cls._normalize_text(text_b, remove_numbers=remove_numbers)
        if not normalized_a or not normalized_b:
            return 0.0
        return SequenceMatcher(None, normalized_a, normalized_b).ratio()

    @staticmethod
    def _non_empty_string(value: object) -> TypeGuard[str]:
        return isinstance(value, str) and bool(value.strip())

    @staticmethod
    def _count_points(content: dict[str, object]) -> int:
        points = content.get("test_points")
        return len(points) if isinstance(points, list) else 0

    @staticmethod
    def _issue(code: str, message: str, **details: object) -> dict[str, object]:
        return {"code": code, "message": message, **details}

    @staticmethod
    def _report(
        total: int,
        errors: list[dict[str, object]],
        warnings: list[dict[str, object]],
        candidates: list[dict[str, object]],
    ) -> dict[str, object]:
        result = "failed" if errors else "passed_with_warnings" if warnings else "passed"
        return {
            "validator_name": TestPointV2ContentValidator.NAME,
            "validator_version": TestPointV2ContentValidator.VERSION,
            "result": result,
            "passed": not errors,
            "total": total,
            "error_count": len(errors),
            "warning_count": len(warnings),
            "errors": errors,
            "warnings": warnings,
            "parameterized_candidates": candidates,
            "metrics": {"total_points": total},
        }        valid_points = [
            {
                "point_id": point.point_id,
                "title": point.title,
                "objective": point.objective,
                "test_dimensions": " ".join(point.test_dimensions),
                "input_conditions": " ".join(point.input_conditions),
            }
            for point in payload.test_points
        ]
        self._check_similarity(valid_points, warnings, candidates)
        return self._report(len(payload.test_points), errors, warnings, candidates)

    def _source_map(
        self,
        requirement_context: object,
        errors: list[dict[str, object]],
    ) -> set[tuple[str, str]] | None:
        source: object = requirement_context
        if isinstance(source, dict) and "analysis_result" in source:
            source = source.get("analysis_result")
        if not isinstance(source, dict):
            errors.append(
                self._issue(
                    "REQUIREMENT_CONTEXT_INVALID",
                    "requirement context must be a frozen analysis_result object or wrapper",
                )
            )
            return None

        result: set[tuple[str, str]] = set()
        for source_type, (field_name, id_field, pattern) in self.SOURCE_FIELDS.items():
            raw_items = source.get(field_name)
            if not isinstance(raw_items, list):
                errors.append(
                    self._issue(
                        "REQUIREMENT_CONTEXT_INVALID",
                        f"analysis_result.{field_name} must be an array",
                        field=field_name,
                    )
                )
                continue

            seen_ids: set[str] = set()
            for index, raw_item in enumerate(raw_items):
                if not isinstance(raw_item, dict):
                    errors.append(
                        self._issue(
                            "REQUIREMENT_CONTEXT_INVALID",
                            f"analysis_result.{field_name}[{index}] must be an object",
                            field=field_name,
                            index=index,
                        )
                    )
                    continue
                source_id = raw_item.get(id_field)
                if not self._non_empty_string(source_id) or not pattern.fullmatch(
                    source_id.strip()
                ):
                    errors.append(
                        self._issue(
                            "REQUIREMENT_CONTEXT_INVALID",
                            (
                                f"analysis_result.{field_name}[{index}].{id_field} "
                                "has an invalid value"
                            ),
                            field=field_name,
                            index=index,
                        )
                    )
                    continue
                normalized_id = source_id.strip()
                if normalized_id in seen_ids:
                    errors.append(
                        self._issue(
                            "DUPLICATE_CONTEXT_SOURCE_ID",
                            f"duplicate {source_type} source ID: {normalized_id}",
                            source_type=source_type,
                            source_id=normalized_id,
                        )
                    )
                    continue
                seen_ids.add(normalized_id)
                result.add((source_type, normalized_id))

        if any(item["code"] == "REQUIREMENT_CONTEXT_INVALID" for item in errors):
            return None
        return result

    def _check_similarity(
        self,
        points: list[dict[str, str]],
        warnings: list[dict[str, object]],
        candidates: list[dict[str, object]],
    ) -> None:
        for index, point_a in enumerate(points):
            for point_b in points[index + 1 :]:
                scores = {
                    field: self._similarity(point_a[field], point_b[field])
                    for field in ("title", "objective", "test_dimensions", "input_conditions")
                }
                score = (
                    scores["title"] * 0.25
                    + scores["objective"] * 0.35
                    + scores["test_dimensions"] * 0.20
                    + scores["input_conditions"] * 0.20
                )
                raw_scores = {
                    field: self._similarity(point_a[field], point_b[field], remove_numbers=False)
                    for field in ("title", "objective", "test_dimensions", "input_conditions")
                }
                raw_score = (
                    raw_scores["title"] * 0.25
                    + raw_scores["objective"] * 0.35
                    + raw_scores["test_dimensions"] * 0.20
                    + raw_scores["input_conditions"] * 0.20
                )
                point_ids = [point_a["point_id"], point_b["point_id"]]
                if score >= self.DUPLICATE_WARNING_THRESHOLD and raw_score >= 0.98:
                    warnings.append(
                        self._issue(
                            "POSSIBLE_DUPLICATE",
                            (
                                f"{point_ids[0]} and {point_ids[1]} may be duplicates "
                                f"(similarity {score:.2f})"
                            ),
                            point_ids=point_ids,
                            similarity=round(score, 2),
                        )
                    )
                elif score >= self.PARAMETERIZED_CANDIDATE_THRESHOLD:
                    candidates.append(
                        {
                            "point_ids": point_ids,
                            "similarity": round(score, 2),
                            "reason": (
                                "Similar objective and dimensions with potentially different "
                                "input conditions; evaluate parameterization"
                            ),
                        }
                    )

    @staticmethod
    def _normalize_text(value: str, *, remove_numbers: bool = True) -> str:
        normalized = value.casefold()
        if remove_numbers:
            normalized = re.sub(r"\d+(?:\.\d+)?", "", normalized)
        return re.sub(r"[\W_]+", "", normalized)

    @classmethod
    def _similarity(cls, text_a: str, text_b: str, *, remove_numbers: bool = True) -> float:
        normalized_a = cls._normalize_text(text_a, remove_numbers=remove_numbers)
        normalized_b = cls._normalize_text(text_b, remove_numbers=remove_numbers)
        if not normalized_a or not normalized_b:
            return 0.0
        return SequenceMatcher(None, normalized_a, normalized_b).ratio()

    @staticmethod
    def _non_empty_string(value: object) -> TypeGuard[str]:
        return isinstance(value, str) and bool(value.strip())

    @staticmethod
    def _count_points(content: dict[str, object]) -> int:
        points = content.get("test_points")
        return len(points) if isinstance(points, list) else 0

    @staticmethod
    def _issue(code: str, message: str, **details: object) -> dict[str, object]:
        return {"code": code, "message": message, **details}

    @staticmethod
    def _report(
        total: int,
        errors: list[dict[str, object]],
        warnings: list[dict[str, object]],
        candidates: list[dict[str, object]],
    ) -> dict[str, object]:
        result = "failed" if errors else "passed_with_warnings" if warnings else "passed"
        return {
            "validator_name": TestPointV2ContentValidator.NAME,
            "validator_version": TestPointV2ContentValidator.VERSION,
            "result": result,
            "passed": not errors,
            "total": total,
            "error_count": len(errors),
            "warning_count": len(warnings),
            "errors": errors,
            "warnings": warnings,
            "parameterized_candidates": candidates,
            "metrics": {"total_points": total},
        }
