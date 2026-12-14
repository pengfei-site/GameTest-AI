from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)

REQUIREMENT_ANALYSIS_SCHEMA_VERSION = "2.0"
JSON_SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=4)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class StatusMixin(StrictModel):
    status: Literal["confirmed", "needs_confirmation"]


class BusinessRuleV2(StatusMixin):
    rule_id: Annotated[str, StringConstraints(pattern=r"^R[0-9]{3,}$")]
    rule_text: NonEmptyText
    source_text: NonEmptyText


class PreconditionV2(StatusMixin):
    condition_id: Annotated[str, StringConstraints(pattern=r"^PC[0-9]{3,}$")]
    description: NonEmptyText
    source_text: NonEmptyText


class StateV2(StatusMixin):
    state_id: Annotated[str, StringConstraints(pattern=r"^S[0-9]{3,}$")]
    state_name: NonEmptyText
    description: NonEmptyText
    source_text: NonEmptyText


class NumericRangeV2(StrictModel):
    min: StrictInt | StrictFloat
    max: StrictInt | StrictFloat
    min_inclusive: bool
    max_inclusive: bool

    @model_validator(mode="after")
    def validate_bounds(self) -> NumericRangeV2:
        if self.min > self.max:
            raise ValueError("numeric range min must be less than or equal to max")
        return self


class NumericConstraintV2(StrictModel):
    constraint_id: Annotated[str, StringConstraints(pattern=r"^NC[0-9]{3,}$")]
    name: NonEmptyText
    value: StrictStr | StrictInt | StrictFloat | NumericRangeV2
    unit: str
    operator: Literal[
        "equal",
        "not_equal",
        "greater_than",
        "greater_than_or_equal",
        "less_than",
        "less_than_or_equal",
        "range",
        "unknown",
    ]
    description: str
    source_text: NonEmptyText

    @model_validator(mode="after")
    def validate_operator_value(self) -> NumericConstraintV2:
        is_range = isinstance(self.value, NumericRangeV2)
        if self.operator == "range" and not is_range:
            raise ValueError("operator=range requires a NumericRangeV2 value")
        if self.operator != "range" and is_range:
            raise ValueError("NumericRangeV2 value requires operator=range")
        return self


class ExceptionCaseV2(StatusMixin):
    exception_id: Annotated[str, StringConstraints(pattern=r"^E[0-9]{3,}$")]
    description: NonEmptyText
    trigger_condition: str
    expected_behavior: str
    source_text: NonEmptyText

    @model_validator(mode="after")
    def validate_confirmed_behavior(self) -> ExceptionCaseV2:
        if self.status == "confirmed" and (
            not self.trigger_condition.strip() or not self.expected_behavior.strip()
        ):
            raise ValueError("confirmed exception requires trigger_condition and expected_behavior")
        return self


class OpenQuestionV2(StrictModel):
    question_id: Annotated[str, StringConstraints(pattern=r"^Q[0-9]{3,}$")]
    question_text: NonEmptyText
    question_type: Literal[
        "ambiguity",
        "missing_information",
        "conflict",
        "unverifiable",
        "dependency",
    ]
    related_rule_ids: list[Annotated[str, StringConstraints(pattern=r"^R[0-9]{3,}$")]]
    source_text: str
    impact: Literal["high", "medium", "low", "unknown"]
    suggested_resolution: str


class NonFunctionalRequirementV2(StatusMixin):
    requirement_id: Annotated[str, StringConstraints(pattern=r"^NFR[0-9]{3,}$")]
    category: Literal[
        "performance",
        "security",
        "stability",
        "compatibility",
        "usability",
        "scalability",
        "data_consistency",
        "other",
    ]
    description: NonEmptyText
    acceptance_criteria: str
    source_text: NonEmptyText


class DesignIntentV2(StatusMixin):
    intent_id: Annotated[str, StringConstraints(pattern=r"^DI[0-9]{3,}$")]
    description: NonEmptyText
    target_player_segments: list[NonEmptyText]
    intended_outcome: NonEmptyText
    source_text: NonEmptyText


class DesignRiskV2(StatusMixin):
    risk_id: Annotated[str, StringConstraints(pattern=r"^DR[0-9]{3,}$")]
    category: Literal[
        "progression_value_gap",
        "player_segment_imbalance",
        "numerical_configuration",
        "experience_deviation",
        "rule_interaction",
        "other",
    ]
    description: NonEmptyText
    trigger_condition: NonEmptyText
    affected_player_segments: list[NonEmptyText]
    potential_impact: NonEmptyText
    related_intent_ids: list[Annotated[str, StringConstraints(pattern=r"^DI[0-9]{3,}$")]]
    related_source_ids: list[Identifier]
    source_text: NonEmptyText


class AnalysisWarningV2(StrictModel):
    warning_id: Annotated[str, StringConstraints(pattern=r"^W[0-9]{3,}$")]
    category: Literal[
        "contradiction",
        "insufficient_evidence",
        "unsupported_assumption",
        "incomplete_rule",
        "other",
    ]
    description: NonEmptyText
    related_ids: list[Identifier]
    source_text: str
    severity: Literal["high", "medium", "low"]


class RequirementAnalysisV2Result(StrictModel):
    module: NonEmptyText
    summary: NonEmptyText
    business_rules: list[BusinessRuleV2]
    preconditions: list[PreconditionV2]
    states: list[StateV2]
    numeric_constraints: list[NumericConstraintV2]
    exception_cases: list[ExceptionCaseV2]
    non_functional_requirements: list[NonFunctionalRequirementV2]
    design_intents: list[DesignIntentV2]
    design_risks: list[DesignRiskV2]
    analysis_warnings: list[AnalysisWarningV2]


class RequirementAnalysisV2Payload(StrictModel):
    """Complete model response; clarification questions remain a separate collection."""

    analysis_result: RequirementAnalysisV2Result
    questions: list[OpenQuestionV2]

    @model_validator(mode="after")
    def validate_references_and_ids(self) -> RequirementAnalysisV2Payload:
        result = self.analysis_result
        identifier_groups = [
            [item.rule_id for item in result.business_rules],
            [item.condition_id for item in result.preconditions],
            [item.state_id for item in result.states],
            [item.constraint_id for item in result.numeric_constraints],
            [item.exception_id for item in result.exception_cases],
            [item.requirement_id for item in result.non_functional_requirements],
            [item.question_id for item in self.questions],
            [item.intent_id for item in result.design_intents],
            [item.risk_id for item in result.design_risks],
            [item.warning_id for item in result.analysis_warnings],
        ]
        for identifiers in identifier_groups:
            if len(identifiers) != len(set(identifiers)):
                raise ValueError("identifiers must be unique within each object collection")

        rule_ids = {item.rule_id for item in result.business_rules}
        for question in self.questions:
            unknown_rule_ids = set(question.related_rule_ids) - rule_ids
            if unknown_rule_ids:
                raise ValueError(
                    f"question {question.question_id} references unknown rules: "
                    f"{sorted(unknown_rule_ids)}"
                )

        intent_ids = {item.intent_id for item in result.design_intents}
        source_ids = set().union(
            {item.rule_id for item in result.business_rules},
            {item.condition_id for item in result.preconditions},
            {item.state_id for item in result.states},
            {item.constraint_id for item in result.numeric_constraints},
            {item.exception_id for item in result.exception_cases},
            {item.requirement_id for item in result.non_functional_requirements},
        )
        for risk in result.design_risks:
            unknown_intents = set(risk.related_intent_ids) - intent_ids
            if unknown_intents:
                raise ValueError(
                    f"design risk {risk.risk_id} references unknown intents: "
                    f"{sorted(unknown_intents)}"
                )
            unknown_sources = set(risk.related_source_ids) - source_ids
            if unknown_sources:
                raise ValueError(
                    f"design risk {risk.risk_id} references unknown sources: "
                    f"{sorted(unknown_sources)}"
                )

        known_ids = set().union(*(set(group) for group in identifier_groups))
        for warning in result.analysis_warnings:
            unknown_ids = set(warning.related_ids) - known_ids
            if unknown_ids:
                raise ValueError(
                    f"warning {warning.warning_id} references unknown ids: {sorted(unknown_ids)}"
                )
        return self


def validate_requirement_analysis_v2_evidence(
    payload: RequirementAnalysisV2Payload,
    requirement_text: str,
) -> None:
    """Ensure every supplied source excerpt is present in the original requirement.

    Whitespace is normalized before comparison so line wrapping and indentation do not
    invalidate otherwise exact excerpts. This check does not infer or repair evidence.
    """
    if not isinstance(requirement_text, str) or not requirement_text.strip():
        raise ValueError("requirement_text must be a non-empty string")

    normalized_requirement = " ".join(requirement_text.split())
    evidence_items: list[tuple[str, str]] = []
    result = payload.analysis_result

    for field_name in (
        "business_rules",
        "preconditions",
        "states",
        "numeric_constraints",
        "exception_cases",
        "non_functional_requirements",
        "design_intents",
        "design_risks",
    ):
        for index, item in enumerate(getattr(result, field_name)):
            evidence_items.append(
                (f"analysis_result.{field_name}[{index}].source_text", item.source_text)
            )

    for index, item in enumerate(payload.questions):
        if item.source_text.strip():
            evidence_items.append((f"questions[{index}].source_text", item.source_text))

    for index, item in enumerate(result.analysis_warnings):
        if item.source_text.strip():
            evidence_items.append(
                (f"analysis_result.analysis_warnings[{index}].source_text", item.source_text)
            )

    invalid_paths = [
        path
        for path, evidence in evidence_items
        if " ".join(evidence.split()) not in normalized_requirement
    ]
    if invalid_paths:
        raise ValueError(
            "source_text is not present in original requirement: " + ", ".join(invalid_paths)
        )


def requirement_analysis_v2_json_schema() -> dict[str, object]:
    """Return the committed Draft 2020-12 contract, including cross-field range rules."""
    schema = RequirementAnalysisV2Payload.model_json_schema()
    schema["$schema"] = JSON_SCHEMA_DRAFT
    definitions = schema["$defs"]
    numeric_constraint_schema = definitions["NumericConstraintV2"]
    numeric_constraint_schema["allOf"] = [
        {
            "if": {
                "properties": {"operator": {"const": "range"}},
                "required": ["operator"],
            },
            "then": {
                "properties": {"value": {"$ref": "#/$defs/NumericRangeV2"}},
            },
            "else": {
                "properties": {"value": {"not": {"$ref": "#/$defs/NumericRangeV2"}}},
            },
        }
    ]
    return schema
