from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_MODULE_KEY_PATTERN = re.compile(r"^[A-Z][A-Z0-9_-]{0,99}$")


def _normalize_module_key(value: str) -> str:
    normalized = value.strip().upper()
    if not _MODULE_KEY_PATTERN.fullmatch(normalized):
        raise ValueError("module_key must use uppercase letters, digits, '_' or '-'")
    return normalized


class StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RequirementModulePayload(StrictPayload):
    module_key: str = Field(min_length=1, max_length=100)
    module_name: str = Field(min_length=1, max_length=200)

    @field_validator("module_key")
    @classmethod
    def normalize_module_key(cls, value: str) -> str:
        return _normalize_module_key(value)

    @field_validator("module_name")
    @classmethod
    def require_module_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("module_name must not be blank")
        return normalized


class BusinessRulePayload(StrictPayload):
    rule_id: str = Field(min_length=1, max_length=100)
    module_key: str = Field(min_length=1, max_length=100)
    rule_text: str = Field(min_length=1, max_length=4000)
    source_text: str = Field(min_length=1, max_length=4000)
    status: Literal["confirmed", "needs_confirmation"]

    @field_validator("module_key")
    @classmethod
    def normalize_module_key(cls, value: str) -> str:
        return _normalize_module_key(value)

    @field_validator("rule_id", "rule_text", "source_text", "status")
    @classmethod
    def require_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("field must not be blank")
        return value.strip()


class NumericConstraintPayload(StrictPayload):
    name: str = Field(min_length=1, max_length=200)
    value: str | int | float
    unit: str = ""
    description: str = ""

    @field_validator("name")
    @classmethod
    def require_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must not be blank")
        return value.strip()


class RequirementAnalysisPayload(StrictPayload):
    modules: list[RequirementModulePayload] = Field(min_length=1)
    summary: str = Field(min_length=1, max_length=8000)
    business_rules: list[BusinessRulePayload] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    states: list[str] = Field(default_factory=list)
    numeric_constraints: list[NumericConstraintPayload] = Field(default_factory=list)
    exception_cases: list[str] = Field(default_factory=list)

    @field_validator("summary")
    @classmethod
    def require_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("summary must not be blank")
        return value.strip()

    @field_validator("preconditions", "states", "exception_cases")
    @classmethod
    def validate_text_lists(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("list entries must not be blank")
        return normalized

    @model_validator(mode="after")
    def validate_modules_and_business_rules(self) -> RequirementAnalysisPayload:
        module_keys: set[str] = set()
        for module in self.modules:
            if module.module_key in module_keys:
                raise ValueError("module_key values must be unique within an analysis")
            module_keys.add(module.module_key)
            if module.module_key == "OTHER":
                module.module_name = "其他模块"
            elif module.module_name == "其他模块":
                raise ValueError("其他模块 is reserved for module_key OTHER")

        if "OTHER" not in module_keys:
            self.modules.append(
                RequirementModulePayload(module_key="OTHER", module_name="其他模块")
            )
            module_keys.add("OTHER")

        rule_ids: set[str] = set()
        for rule in self.business_rules:
            if rule.rule_id in rule_ids:
                raise ValueError("rule_id values must be unique within an analysis")
            rule_ids.add(rule.rule_id)
            if rule.module_key not in module_keys:
                raise ValueError(f"business rule references unknown module_key: {rule.module_key}")
        return self


class ClarificationQuestionPayload(StrictPayload):
    question_text: str = Field(min_length=1, max_length=2000)
    module_key: str = Field(min_length=1, max_length=100)
    question_key: str | None = Field(default=None, min_length=1, max_length=100)
    source_text: str | None = Field(default=None, max_length=4000)

    @field_validator("module_key")
    @classmethod
    def normalize_module_key(cls, value: str) -> str:
        return _normalize_module_key(value)

    @field_validator("question_text", "question_key", "source_text")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("question fields must not be blank")
        return normalized


class RequirementAnalysisCompletionPayload(StrictPayload):
    analysis_result: RequirementAnalysisPayload
    questions: list[ClarificationQuestionPayload] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_question_modules(self) -> RequirementAnalysisCompletionPayload:
        module_keys = {module.module_key for module in self.analysis_result.modules}
        question_keys: set[str] = set()
        for question in self.questions:
            if question.module_key not in module_keys:
                raise ValueError(
                    f"clarification question references unknown module_key: {question.module_key}"
                )
            if question.question_key is not None:
                if question.question_key in question_keys:
                    raise ValueError("question_key values must be unique within an analysis")
                question_keys.add(question.question_key)
        return self
