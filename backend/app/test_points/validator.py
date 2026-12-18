from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import TypeGuard


class TestPointContentValidator:
    """Pure-Python structural and requirement-traceability validator for G6."""

    NAME = "test_point_content"
    VERSION = "1.2.1"

    CATEGORIES = frozenset({"positive", "negative", "boundary", "exception", "state", "data"})
    PRIORITIES = frozenset({"P0", "P1", "P2", "P3"})
    REQUIRED_POINT_FIELDS = (
        "point_id",
        "requirement_id",
        "category",
        "title",
        "test_objective",
        "coverage_description",
        "priority",
        "source_rule",
    )

    DUPLICATE_WARNING_THRESHOLD = 0.85
    PARAMETERIZED_CANDIDATE_THRESHOLD = 0.60

    def validate(
        self,
        content: object,
        requirement_context: object,
    ) -> dict[str, object]:
        """Validate a TestPointCollection-shaped payload against frozen source rules.

        requirement_context accepts the Effective Requirement Context snapshot
        (business_rules) or an analysis result containing that field.
        """
        errors: list[dict[str, object]] = []
        warnings: list[dict[str, object]] = []
        parameterized_candidates: list[dict[str, object]] = []

        if not isinstance(content, dict):
            errors.append(self._issue("CONTENT_NOT_OBJECT", "content must be an object"))
            return self._report(0, errors, warnings, parameterized_candidates)

        unknown_collection_fields = sorted(set(content) - {"module", "points"})
        if unknown_collection_fields:
            errors.append(
                self._issue(
                    "COLLECTION_UNKNOWN_FIELDS",
                    "TestPointCollection contains unsupported fields",
                    fields=unknown_collection_fields,
                )
            )
        if "module" in content and not self._non_empty_string(content.get("module")):
            errors.append(
                self._issue(
                    "MODULE_INVALID", "server-owned module metadata must be a non-empty string"
                )
            )

        raw_points = content.get("points")
        if not isinstance(raw_points, list):
            errors.append(self._issue("POINTS_NOT_ARRAY", "points must be an array"))
            return self._report(0, errors, warnings, parameterized_candidates)
        if not raw_points:
            errors.append(self._issue("POINTS_EMPTY", "at least one TestPoint is required"))

        rule_map = self._rule_map(requirement_context, errors)
        seen_point_ids: set[str] = set()
        valid_points: list[dict[str, str]] = []

        for index, raw_point in enumerate(raw_points):
            if not isinstance(raw_point, dict):
                errors.append(
                    self._issue(
                        "POINT_NOT_OBJECT",
                        f"points[{index}] must be an object",
                        index=index,
                    )
                )
                continue

            point_valid = True
            unknown_point_fields = sorted(set(raw_point) - set(self.REQUIRED_POINT_FIELDS))
            if unknown_point_fields:
                errors.append(
                    self._issue(
                        "POINT_UNKNOWN_FIELDS",
                        f"points[{index}] contains unsupported fields",
                        index=index,
                        fields=unknown_point_fields,
                    )
                )
                point_valid = False
            values: dict[str, str] = {}
            for field in self.REQUIRED_POINT_FIELDS:
                value = raw_point.get(field)
                if not self._non_empty_string(value):
                    errors.append(
                        self._issue(
                            "POINT_FIELD_REQUIRED",
                            f"points[{index}].{field} must be a non-empty string",
                            index=index,
                            field=field,
                        )
                    )
                    point_valid = False
                else:
                    values[field] = value.strip()

            if not point_valid:
                continue

            point_id = values["point_id"]
            if point_id in seen_point_ids:
                errors.append(
                    self._issue(
                        "DUPLICATE_POINT_ID",
                        f"duplicate point_id: {point_id}",
                        point_id=point_id,
                    )
                )
                point_valid = False
            seen_point_ids.add(point_id)

            if values["category"] not in self.CATEGORIES:
                errors.append(
                    self._issue(
                        "INVALID_CATEGORY",
                        f"{point_id}: unsupported category {values['category']!r}",
                        point_id=point_id,
                        allowed=sorted(self.CATEGORIES),
                    )
                )
                point_valid = False

            if values["priority"] not in self.PRIORITIES:
                errors.append(
                    self._issue(
                        "INVALID_PRIORITY",
                        f"{point_id}: unsupported priority {values['priority']!r}",
                        point_id=point_id,
                        allowed=sorted(self.PRIORITIES),
                    )
                )
                point_valid = False

            requirement_id = values["requirement_id"]
            expected_source = rule_map.get(requirement_id)
            if expected_source is None:
                errors.append(
                    self._issue(
                        "UNKNOWN_REQUIREMENT",
                        f"{point_id}: unknown requirement_id {requirement_id!r}",
                        point_id=point_id,
                        requirement_id=requirement_id,
                    )
                )
                point_valid = False
            elif values["source_rule"] != expected_source:
                errors.append(
                    self._issue(
                        "SOURCE_RULE_MISMATCH",
                        f"{point_id}: source_rule does not match its source requirement",
                        point_id=point_id,
                        requirement_id=requirement_id,
                    )
                )
                point_valid = False

            if point_valid:
                valid_points.append(values)

        self._check_similarity(valid_points, warnings, parameterized_candidates)
        return self._report(
            len(raw_points),
            errors,
            warnings,
            parameterized_candidates,
        )

    @staticmethod
    def _non_empty_string(value: object) -> TypeGuard[str]:
        return isinstance(value, str) and bool(value.strip())

    @staticmethod
    def _issue(code: str, message: str, **details: object) -> dict[str, object]:
        return {"code": code, "message": message, **details}

    def _rule_map(
        self,
        requirement_context: object,
        errors: list[dict[str, object]],
    ) -> dict[str, str]:
        source: object = requirement_context
        if isinstance(source, dict) and "business_rules" not in source:
            analysis_result = source.get("analysis_result")
            if isinstance(analysis_result, dict):
                source = analysis_result

        raw_rules = source.get("business_rules") if isinstance(source, dict) else None
        if not isinstance(raw_rules, list):
            errors.append(
                self._issue(
                    "REQUIREMENT_CONTEXT_INVALID",
                    "requirement context must contain a business_rules array",
                )
            )
            return {}

        rules: dict[str, str] = {}
        for index, raw_rule in enumerate(raw_rules):
            if not isinstance(raw_rule, dict):
                errors.append(
                    self._issue(
                        "REQUIREMENT_CONTEXT_INVALID",
                        f"business_rules[{index}] must be an object",
                    )
                )
                continue
            rule_id = raw_rule.get("rule_id")
            rule_text = raw_rule.get("rule_text")
            if not self._non_empty_string(rule_id) or not self._non_empty_string(rule_text):
                errors.append(
                    self._issue(
                        "REQUIREMENT_CONTEXT_INVALID",
                        f"business_rules[{index}] requires rule_id and rule_text",
                    )
                )
                continue
            status = raw_rule.get("status", "confirmed")
            if status not in {"confirmed", "needs_confirmation"}:
                errors.append(
                    self._issue(
                        "REQUIREMENT_CONTEXT_INVALID",
                        f"business_rules[{index}].status is invalid",
                    )
                )
                continue
            if status == "needs_confirmation":
                continue

            normalized_id = rule_id.strip()
            if normalized_id in rules:
                errors.append(
                    self._issue(
                        "DUPLICATE_REQUIREMENT_ID",
                        f"duplicate source requirement_id: {normalized_id}",
                        requirement_id=normalized_id,
                    )
                )
                continue
            rules[normalized_id] = rule_text.strip()
        return rules

    def _check_similarity(
        self,
        points: list[dict[str, str]],
        warnings: list[dict[str, object]],
        candidates: list[dict[str, object]],
    ) -> None:
        for index, point_a in enumerate(points):
            for point_b in points[index + 1 :]:
                title_score = self._similarity(point_a["title"], point_b["title"])
                objective_score = self._similarity(
                    point_a["test_objective"], point_b["test_objective"]
                )
                coverage_score = self._similarity(
                    point_a["coverage_description"],
                    point_b["coverage_description"],
                )
                score = title_score * 0.3 + objective_score * 0.4 + coverage_score * 0.3
                raw_title_score = self._similarity(
                    point_a["title"], point_b["title"], remove_numbers=False
                )
                raw_objective_score = self._similarity(
                    point_a["test_objective"],
                    point_b["test_objective"],
                    remove_numbers=False,
                )
                raw_coverage_score = self._similarity(
                    point_a["coverage_description"],
                    point_b["coverage_description"],
                    remove_numbers=False,
                )
                raw_score = (
                    raw_title_score * 0.3 + raw_objective_score * 0.4 + raw_coverage_score * 0.3
                )
                if score >= self.DUPLICATE_WARNING_THRESHOLD and raw_score >= 0.98:
                    warnings.append(
                        self._issue(
                            "POSSIBLE_DUPLICATE",
                            (
                                f"{point_a['point_id']} and {point_b['point_id']} "
                                f"may be duplicates (similarity {score:.2f})"
                            ),
                            point_ids=[point_a["point_id"], point_b["point_id"]],
                            similarity=round(score, 2),
                        )
                    )
                elif score >= self.PARAMETERIZED_CANDIDATE_THRESHOLD:
                    candidates.append(
                        {
                            "point_ids": [point_a["point_id"], point_b["point_id"]],
                            "similarity": round(score, 2),
                            "reason": (
                                "Similar objective with potentially different input "
                                "conditions; evaluate parameterization"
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
    def _similarity(
        cls,
        text_a: str,
        text_b: str,
        *,
        remove_numbers: bool = True,
    ) -> float:
        normalized_a = cls._normalize_text(text_a, remove_numbers=remove_numbers)
        normalized_b = cls._normalize_text(text_b, remove_numbers=remove_numbers)
        if not normalized_a or not normalized_b:
            return 0.0
        return SequenceMatcher(None, normalized_a, normalized_b).ratio()

    @staticmethod
    def _report(
        total: int,
        errors: list[dict[str, object]],
        warnings: list[dict[str, object]],
        candidates: list[dict[str, object]],
    ) -> dict[str, object]:
        if errors:
            result = "failed"
        elif warnings:
            result = "passed_with_warnings"
        else:
            result = "passed"
        return {
            "validator_name": TestPointContentValidator.NAME,
            "validator_version": TestPointContentValidator.VERSION,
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
