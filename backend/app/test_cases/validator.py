from __future__ import annotations

import hashlib
import json
from typing import TypeGuard

from app.test_points.service import _sha256
from app.test_points.validator import TestPointContentValidator


class TestCaseContentValidator:
    """Pure deterministic validator for ADR-021 D08 TestCase content."""

    __test__ = False

    NAME = "test_case_content"
    VERSION = "1.1.0"
    PRIORITIES = frozenset({"P0", "P1", "P2", "P3"})
    CASE_FIELDS = frozenset(
        {"title", "objective", "preconditions", "steps", "postconditions", "priority", "test_data"}
    )

    @staticmethod
    def _issue(code: str, message: str, **details: object) -> dict[str, object]:
        return {"code": code, "message": message, **details}

    @staticmethod
    def _non_empty_string(value: object, *, maximum: int) -> TypeGuard[str]:
        return isinstance(value, str) and 0 < len(value.strip()) <= maximum

    @staticmethod
    def _canonical_json(value: object) -> str:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    def _validate_source(
        self,
        source_snapshot: object,
        requirement_context: object,
        errors: list[dict[str, object]],
    ) -> None:
        if not isinstance(source_snapshot, dict):
            errors.append(self._issue("SOURCE_SNAPSHOT_INVALID", "source Snapshot is missing"))
            return

        required_identity = (
            "snapshot_id",
            "source_test_point_id",
            "source_test_point_version_id",
            "point_key",
            "content_sha256",
        )
        for field in required_identity:
            value = source_snapshot.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(
                    self._issue(
                        "SOURCE_SNAPSHOT_INVALID",
                        f"source Snapshot {field} is missing",
                        field=field,
                    )
                )

        content = source_snapshot.get("content_snapshot")
        if not isinstance(content, dict):
            errors.append(
                self._issue("SOURCE_SNAPSHOT_INVALID", "source Snapshot content is not an object")
            )
            return

        expected_hash = source_snapshot.get("content_sha256")
        try:
            actual_hash = _sha256(content)
        except (TypeError, ValueError):
            actual_hash = ""
        if not isinstance(expected_hash, str) or actual_hash != expected_hash:
            errors.append(
                self._issue(
                    "SOURCE_SNAPSHOT_HASH_MISMATCH",
                    "source Snapshot content does not match its frozen SHA-256",
                )
            )

        source_point = {key: value for key, value in content.items() if key != "module"}
        source_report = TestPointContentValidator().validate(
            {"module": content.get("module"), "points": [source_point]},
            requirement_context,
        )
        if source_report.get("passed") is not True:
            errors.append(
                self._issue(
                    "SOURCE_TEST_POINT_INVALID",
                    "source Snapshot no longer satisfies the frozen G6 business rules",
                    source_errors=source_report.get("errors", []),
                )
            )

    def _normalize_case(
        self,
        raw_case: object,
        *,
        index: int,
        errors: list[dict[str, object]],
    ) -> dict[str, object] | None:
        if not isinstance(raw_case, dict):
            errors.append(
                self._issue(
                    "CASE_NOT_OBJECT",
                    f"candidates[{index}] must be an object",
                    index=index,
                )
            )
            return None

        unknown = sorted(set(raw_case) - self.CASE_FIELDS)
        if unknown:
            errors.append(
                self._issue(
                    "CASE_UNKNOWN_FIELDS",
                    f"candidates[{index}] contains unsupported fields",
                    index=index,
                    fields=unknown,
                )
            )

        title = raw_case.get("title")
        if not self._non_empty_string(title, maximum=200):
            errors.append(
                self._issue(
                    "CASE_TITLE_INVALID",
                    f"candidates[{index}].title must contain 1 to 200 characters",
                    index=index,
                )
            )
        objective = raw_case.get("objective")
        if not self._non_empty_string(objective, maximum=2000):
            errors.append(
                self._issue(
                    "CASE_OBJECTIVE_INVALID",
                    f"candidates[{index}].objective must contain 1 to 2000 characters",
                    index=index,
                )
            )

        preconditions = raw_case.get("preconditions", [])
        normalized_preconditions: list[str] = []
        if not isinstance(preconditions, list):
            errors.append(
                self._issue(
                    "CASE_PRECONDITIONS_INVALID",
                    f"candidates[{index}].preconditions must be an array",
                    index=index,
                )
            )
        else:
            for item_index, value in enumerate(preconditions):
                if not self._non_empty_string(value, maximum=1000):
                    errors.append(
                        self._issue(
                            "CASE_PRECONDITION_INVALID",
                            f"candidates[{index}].preconditions[{item_index}] is invalid",
                            index=index,
                            item_index=item_index,
                        )
                    )
                else:
                    normalized_preconditions.append(value.strip())

        raw_steps = raw_case.get("steps")
        normalized_steps: list[dict[str, object]] = []
        if not isinstance(raw_steps, list) or not raw_steps:
            errors.append(
                self._issue(
                    "CASE_STEPS_REQUIRED",
                    f"candidates[{index}].steps must contain at least one step",
                    index=index,
                )
            )
        else:
            for step_index, raw_step in enumerate(raw_steps, start=1):
                if not isinstance(raw_step, dict):
                    errors.append(
                        self._issue(
                            "CASE_STEP_INVALID",
                            f"candidates[{index}].steps[{step_index - 1}] must be an object",
                            index=index,
                            step_index=step_index,
                        )
                    )
                    continue
                unknown_step_fields = sorted(
                    set(raw_step) - {"step_no", "action", "expected_result"}
                )
                if unknown_step_fields:
                    errors.append(
                        self._issue(
                            "CASE_STEP_UNKNOWN_FIELDS",
                            (
                                f"candidates[{index}].steps[{step_index - 1}] "
                                "contains unsupported fields"
                            ),
                            index=index,
                            step_index=step_index,
                            fields=unknown_step_fields,
                        )
                    )
                step_no = raw_step.get("step_no")
                action = raw_step.get("action")
                expected_result = raw_step.get("expected_result")
                if (
                    not isinstance(step_no, int)
                    or isinstance(step_no, bool)
                    or step_no != step_index
                ):
                    errors.append(
                        self._issue(
                            "CASE_STEP_SEQUENCE_INVALID",
                            f"candidates[{index}] step_no values must be continuous from 1",
                            index=index,
                            step_index=step_index,
                            actual_step_no=step_no,
                        )
                    )
                if not self._non_empty_string(action, maximum=2000):
                    errors.append(
                        self._issue(
                            "CASE_STEP_ACTION_INVALID",
                            f"candidates[{index}].steps[{step_index - 1}].action is invalid",
                            index=index,
                            step_index=step_index,
                        )
                    )
                if not self._non_empty_string(expected_result, maximum=2000):
                    errors.append(
                        self._issue(
                            "CASE_STEP_EXPECTED_RESULT_INVALID",
                            (
                                f"candidates[{index}].steps[{step_index - 1}]"
                                ".expected_result is invalid"
                            ),
                            index=index,
                            step_index=step_index,
                        )
                    )
                if (
                    isinstance(step_no, int)
                    and not isinstance(step_no, bool)
                    and step_no == step_index
                    and isinstance(action, str)
                    and self._non_empty_string(action, maximum=2000)
                    and self._non_empty_string(expected_result, maximum=2000)
                    and not unknown_step_fields
                ):
                    normalized_steps.append(
                        {
                            "step_no": step_no,
                            "action": action.strip(),
                            "expected_result": expected_result.strip(),
                        }
                    )

        postconditions = raw_case.get("postconditions", [])
        normalized_postconditions: list[str] = []
        if not isinstance(postconditions, list):
            errors.append(
                self._issue(
                    "CASE_POSTCONDITIONS_INVALID",
                    f"candidates[{index}].postconditions must be an array",
                    index=index,
                )
            )
        else:
            for item_index, value in enumerate(postconditions):
                if not self._non_empty_string(value, maximum=1000):
                    errors.append(
                        self._issue(
                            "CASE_POSTCONDITION_INVALID",
                            f"candidates[{index}].postconditions[{item_index}] is invalid",
                            index=index,
                            item_index=item_index,
                        )
                    )
                else:
                    normalized_postconditions.append(value.strip())

        priority = raw_case.get("priority")
        if not isinstance(priority, str) or priority not in self.PRIORITIES:
            errors.append(
                self._issue(
                    "CASE_PRIORITY_INVALID",
                    f"candidates[{index}].priority must be one of P0, P1, P2, P3",
                    index=index,
                )
            )

        test_data = raw_case.get("test_data", {})
        if not isinstance(test_data, dict):
            errors.append(
                self._issue(
                    "CASE_TEST_DATA_INVALID",
                    f"candidates[{index}].test_data must be an object",
                    index=index,
                )
            )
            test_data = {}
        try:
            self._canonical_json(test_data)
        except (TypeError, ValueError):
            errors.append(
                self._issue(
                    "CASE_TEST_DATA_NOT_JSON",
                    f"candidates[{index}].test_data must contain JSON-compatible values",
                    index=index,
                )
            )
            test_data = {}

        if (
            not isinstance(title, str)
            or not self._non_empty_string(title, maximum=200)
            or not isinstance(objective, str)
            or not self._non_empty_string(objective, maximum=2000)
            or not isinstance(raw_steps, list)
            or not raw_steps
            or len(normalized_steps) != len(raw_steps)
            or not isinstance(priority, str)
            or priority not in self.PRIORITIES
            or not isinstance(postconditions, list)
            or len(normalized_postconditions) != len(postconditions)
            or unknown
        ):
            return None

        return {
            "title": title.strip(),
            "objective": objective.strip(),
            "preconditions": normalized_preconditions,
            "steps": normalized_steps,
            "postconditions": normalized_postconditions,
            "priority": priority,
            "test_data": test_data,
        }

    def validate(
        self,
        raw_output: object,
        *,
        source_snapshot: object,
        requirement_context: object,
    ) -> dict[str, object]:
        """Validate one Snapshot result and return normalized candidates or errors.

        The caller supplies the immutable Snapshot row projection and the
        source G6 Batch context_snapshot. No current TestPoint or Analysis
        state is consulted by this pure component.
        """
        errors: list[dict[str, object]] = []
        warnings: list[dict[str, object]] = []
        self._validate_source(source_snapshot, requirement_context, errors)

        if not isinstance(raw_output, dict):
            errors.append(self._issue("OUTPUT_NOT_OBJECT", "model output must be a JSON object"))
            raw_cases: object = None
        else:
            unknown_output_fields = sorted(set(raw_output) - {"candidates"})
            if unknown_output_fields:
                errors.append(
                    self._issue(
                        "OUTPUT_UNKNOWN_FIELDS",
                        "model output contains unsupported fields",
                        fields=unknown_output_fields,
                    )
                )
            raw_cases = raw_output.get("candidates")

        if not isinstance(raw_cases, list):
            errors.append(
                self._issue(
                    "TEST_CASES_INVALID",
                    "model output candidates must be an array",
                )
            )
            raw_cases = []
        elif not raw_cases:
            warnings.append(
                self._issue(
                    "TEST_CASES_EMPTY",
                    "No candidate TestCase was generated for this TestPoint",
                )
            )

        normalized_cases: list[dict[str, object]] = []
        seen_hashes: set[str] = set()
        for index, raw_case in enumerate(raw_cases, start=1):
            normalized = self._normalize_case(raw_case, index=index, errors=errors)
            if normalized is None:
                continue
            try:
                digest = hashlib.sha256(
                    self._canonical_json(normalized).encode("utf-8")
                ).hexdigest()
            except (TypeError, ValueError):
                errors.append(
                    self._issue(
                        "CASE_NOT_JSON_SERIALIZABLE",
                        f"candidates[{index}] cannot be represented as JSON",
                        index=index,
                    )
                )
                continue
            if digest in seen_hashes:
                errors.append(
                    self._issue(
                        "DUPLICATE_CASE",
                        f"candidates[{index}] duplicates another case in this Item",
                        index=index,
                    )
                )
                continue
            seen_hashes.add(digest)
            normalized_cases.append(
                {"case_key": f"TC-{len(normalized_cases) + 1:04d}", "content": normalized}
            )

        passed = not errors
        if not passed:
            normalized_cases = []
        return {
            "validator_name": self.NAME,
            "validator_version": self.VERSION,
            "result": "failed" if errors else ("passed_with_warnings" if warnings else "passed"),
            "passed": passed,
            "total": len(raw_cases),
            "generated_count": len(normalized_cases),
            "error_count": len(errors),
            "warning_count": len(warnings),
            "errors": errors,
            "warnings": warnings,
            "validated_cases": normalized_cases,
        }
