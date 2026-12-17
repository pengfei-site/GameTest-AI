from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BusinessRulePayload(StrictPayload):
    rule_id: str = Field(min_length=1, max_length=100)
    rule_text: str = Field(min_length=1, max_length=4000)
    source_text: str = Field(min_length=1, max_length=4000)
    status: Literal["confirmed", "needs_confirmation"]

    @field_validator("rule_id", "rule_text", "source_text", "status")
    @classmethod
    def require_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("field must not be blank")
        return value.strip()

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in {"confirmed", "needs_confirmation"}:
            raise ValueError("status must be confirmed or needs_confirmation")
        return value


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
    module: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=8000)
    business_rules: list[BusinessRulePayload] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    states: list[str] = Field(default_factory=list)
    numeric_constraints: list[NumericConstraintPayload] = Field(default_factory=list)
    exception_cases: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)

    @field_validator("module", "summary")
    @classmethod
    def require_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("field must not be blank")
        return value.strip()

    @field_validator("preconditions", "states", "exception_cases", "open_questions")
    @classmethod
    def validate_text_lists(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("list entries must not be blank")
        return normalized


class ClarificationQuestionPayload(StrictPayload):
    question_text: str = Field(min_length=1, max_length=2000)
    question_key: str | None = Field(default=None, min_length=1, max_length=100)
    source_text: str | None = Field(default=None, max_length=4000)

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
