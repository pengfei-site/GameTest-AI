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
