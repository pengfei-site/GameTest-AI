"""Frozen Requirement Analysis 1.0 structural schema.

This module is intentionally isolated from the historical V2 payload models.
Cross-object and evidence sufficiency rules belong to the Business Validator.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)

REQUIREMENT_ANALYSIS_SCHEMA_VERSION = "1.0"
REQUIREMENT_ANALYSIS_CONTRACT_VERSION = "requirement-analysis-1.0"
JSON_SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
EvidenceId = Annotated[str, StringConstraints(pattern=r"^EV[0-9]{3,}$")]
QuestionId = Annotated[str, StringConstraints(pattern=r"^Q[0-9]{3,}$")]
WarningId = Annotated[str, StringConstraints(pattern=r"^W[0-9]{3,}$")]
Scalar = StrictStr | StrictInt | StrictFloat | StrictBool
Number = StrictInt | StrictFloat


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class RelatedRef(StrictModel):
    object_type: Literal[
        "business_rules",
        "preconditions",
        "states",
        "state_transitions",
        "numeric_constraints",
        "exception_cases",
        "non_functional_requirements",
        "design_risks",
    ]
    object_id: NonEmptyText


class ConditionItem(StrictModel):
    condition_type: NonEmptyText
    operator: Literal[
        "eq",
        "neq",
        "gt",
        "gte",
        "lt",
        "lte",
        "in",
        "not_in",
        "contains",
        "not_contains",
        "exists",
        "not_exists",
    ]
    description: NonEmptyText
    value: Scalar | list[Scalar] | None = None

    @model_validator(mode="after")
    def validate_operator_value(self) -> ConditionItem:
        has_value = "value" in self.model_fields_set
        if self.operator in {"exists", "not_exists"}:
            if has_value:
                raise ValueError("exists/not_exists must not include value")
            return self
        if not has_value or self.value is None:
            raise ValueError("this condition operator requires value")
        value = self.value
        if self.operator in {"gt", "gte", "lt", "lte"}:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("numeric comparison operators require a JSON number")
        if self.operator in {"eq", "neq"} and isinstance(value, list):
            raise ValueError("eq/neq require a scalar value")
        if self.operator in {"in", "not_in"}:
            if not isinstance(value, list) or not value:
                raise ValueError("in/not_in require a non-empty array")
        if self.operator in {"contains", "not_contains"}:
            if not isinstance(value, str) and (not isinstance(value, list) or not value):
                raise ValueError("contains/not_contains require a string or non-empty array")
        if isinstance(value, list):
            if any(isinstance(item, (list, dict)) or item is None for item in value):
                raise ValueError("condition arrays may contain only scalar values")
            if len(value) != len({(type(item).__name__, item) for item in value}):
                raise ValueError("condition arrays must not contain duplicate values")
        return self


class Conditions(StrictModel):
    logic: Literal["all", "any"]
    items: list[ConditionItem]

    @model_validator(mode="after")
    def validate_logic_items(self) -> Conditions:
        if self.logic == "any" and not self.items:
            raise ValueError("any logic requires at least one condition item")
        serialized = [item.model_dump(mode="json") for item in self.items]
        fingerprints = [repr(sorted(item.items())) for item in serialized]
        if len(fingerprints) != len(set(fingerprints)):
            raise ValueError("conditions must not contain duplicate items")
        return self


class SourceRef(StrictModel):
    source_id: NonEmptyText
    source_name: NonEmptyText
    source_version: NonEmptyText
    location: NonEmptyText


class Evidence(StrictModel):
    evidence_id: EvidenceId
    source_type: Literal[
        "requirement_text", "project_context", "analysis_inference", "missing_evidence"
    ]
    source_ref: SourceRef | None
    excerpt: StrictStr
    reasoning: NonEmptyText
    missing_information: list[NonEmptyText]
    impact: NonEmptyText

    @model_validator(mode="after")
    def validate_source_shape(self) -> Evidence:
        if self.source_type == "missing_evidence":
            if self.source_ref is not None or self.excerpt != "":
                raise ValueError("missing_evidence requires source_ref=null and excerpt empty")
            if not self.missing_information:
                raise ValueError("missing_evidence requires missing_information")
        else:
            if self.source_ref is None:
                raise ValueError("non-missing evidence requires source_ref")
            if (
                self.source_type in {"requirement_text", "project_context"}
                and self.missing_information
            ):
                raise ValueError(
                    "requirement_text/project_context require empty missing_information"
                )
        if len(self.missing_information) != len(set(self.missing_information)):
            raise ValueError("missing_information must not contain duplicates")
        return self


class BusinessObjectBase(StrictModel):
    status: Literal["confirmed", "needs_confirmation"]
    evidence: list[Evidence]
    related_refs: list[RelatedRef]


class BusinessRule(BusinessObjectBase):
    business_rule_id: Annotated[str, StringConstraints(pattern=r"^BR[0-9]{3,}$")]
    rule_name: NonEmptyText
    description: NonEmptyText
    conditions: Conditions
    expected_behavior: NonEmptyText


class Precondition(BusinessObjectBase):
    precondition_id: Annotated[str, StringConstraints(pattern=r"^PRE[0-9]{3,}$")]
    precondition_name: NonEmptyText
    description: NonEmptyText
    conditions: Conditions
    applicable_scope: NonEmptyText


class State(BusinessObjectBase):
    state_id: Annotated[str, StringConstraints(pattern=r"^ST[0-9]{3,}$")]
    state_name: NonEmptyText
    description: NonEmptyText
    state_conditions: Conditions
    applicable_scope: NonEmptyText


class StateTransition(BusinessObjectBase):
    transition_id: Annotated[str, StringConstraints(pattern=r"^TR[0-9]{3,}$")]
    transition_name: NonEmptyText
    from_state_ref: NonEmptyText
    to_state_ref: NonEmptyText
    trigger_conditions: Conditions
    expected_behavior: NonEmptyText


class NumericRange(StrictModel):
    min: Number
    max: Number
    min_inclusive: StrictBool
    max_inclusive: StrictBool

    @model_validator(mode="after")
    def validate_bounds(self) -> NumericRange:
        if self.min > self.max:
            raise ValueError("numeric range min must not exceed max")
        if self.min == self.max and not (self.min_inclusive and self.max_inclusive):
            raise ValueError("equal numeric range bounds must both be inclusive")
        return self


class NumericConstraint(BusinessObjectBase):
    numeric_constraint_id: Annotated[str, StringConstraints(pattern=r"^NUM[0-9]{3,}$")]
    subject: NonEmptyText
    attribute: NonEmptyText
    scope: NonEmptyText
    unit: NonEmptyText
    operator: Literal["eq", "neq", "gt", "gte", "lt", "lte"] | None = None
    value: Number | None = None
    range: NumericRange | None = None

    @model_validator(mode="after")
    def validate_numeric_expression(self) -> NumericConstraint:
        has_operator = "operator" in self.model_fields_set
        has_value = "value" in self.model_fields_set
        has_range = "range" in self.model_fields_set
        if has_operator != has_value:
            raise ValueError("operator and value must be supplied together")
        if has_operator and (self.operator is None or self.value is None):
            raise ValueError("operator and value must not be null")
        if has_range and self.range is None:
            raise ValueError("range must not be null")
        if not has_range and not has_operator:
            raise ValueError("numeric constraint requires operator/value or range")
        return self


class ExceptionCase(BusinessObjectBase):
    exception_case_id: Annotated[str, StringConstraints(pattern=r"^EX[0-9]{3,}$")]
    exception_name: NonEmptyText
    description: NonEmptyText
    trigger_conditions: Conditions
    expected_behavior: NonEmptyText
    recovery_behavior: NonEmptyText | None = None

    @model_validator(mode="after")
    def validate_optional_recovery(self) -> ExceptionCase:
        if "recovery_behavior" in self.model_fields_set and self.recovery_behavior is None:
            raise ValueError("recovery_behavior must be omitted rather than null")
        return self


class NonFunctionalRequirement(BusinessObjectBase):
    nfr_id: Annotated[str, StringConstraints(pattern=r"^NFR[0-9]{3,}$")]
    requirement_name: NonEmptyText
    description: NonEmptyText
    quality_attribute: Literal[
        "performance",
        "security",
        "reliability",
        "availability",
        "usability",
        "compatibility",
        "scalability",
        "maintainability",
        "portability",
        "other",
    ]
    applicable_scope: NonEmptyText
    measurement_criteria: NonEmptyText | None = None

    @model_validator(mode="after")
    def validate_optional_measurement(self) -> NonFunctionalRequirement:
        if "measurement_criteria" in self.model_fields_set and self.measurement_criteria is None:
            raise ValueError("measurement_criteria must be omitted rather than null")
        return self


class DesignRisk(BusinessObjectBase):
    design_risk_id: Annotated[str, StringConstraints(pattern=r"^RSK[0-9]{3,}$")]
    risk_name: NonEmptyText
    description: NonEmptyText
    risk_conditions: Conditions
    potential_impact: NonEmptyText
    mitigation_suggestion: NonEmptyText | None = None

    @model_validator(mode="after")
    def validate_optional_mitigation(self) -> DesignRisk:
        if "mitigation_suggestion" in self.model_fields_set and self.mitigation_suggestion is None:
            raise ValueError("mitigation_suggestion must be omitted rather than null")
        return self


class AnalysisWarning(StrictModel):
    warning_id: WarningId
    category: Literal[
        "insufficient_evidence",
        "ambiguous_requirement",
        "conflicting_requirement",
        "missing_dependency",
        "unverifiable_rule",
        "incomplete_numeric_definition",
        "unsupported_inference",
        "scope_gap",
    ]
    description: NonEmptyText
    related_refs: list[RelatedRef]
    severity: Literal["low", "medium", "high", "critical"]


class Question(StrictModel):
    question_id: QuestionId
    question_text: NonEmptyText
    question_type: Literal[
        "requirement_clarification",
        "business_rule_confirmation",
        "numeric_rule_confirmation",
        "state_transition_confirmation",
        "exception_handling_confirmation",
        "design_confirmation",
        "player_value_confirmation",
        "scope_confirmation",
        "dependency_confirmation",
        "non_functional_confirmation",
        "data_confirmation",
    ]
    related_refs: list[RelatedRef]
    impact: NonEmptyText
    suggested_resolution: NonEmptyText
    evidence: list[Evidence] = Field(min_length=1)


class RequirementAnalysisV1Result(StrictModel):
    module: NonEmptyText
    summary: NonEmptyText
    business_rules: list[BusinessRule]
    preconditions: list[Precondition]
    states: list[State]
    state_transitions: list[StateTransition]
    numeric_constraints: list[NumericConstraint]
    exception_cases: list[ExceptionCase]
    non_functional_requirements: list[NonFunctionalRequirement]
    design_risks: list[DesignRisk]
    analysis_warnings: list[AnalysisWarning]


class RequirementAnalysisV1Payload(StrictModel):
    schema_version: Literal["1.0"]
    analysis_result: RequirementAnalysisV1Result
    questions: list[Question]


def requirement_analysis_v1_json_schema() -> dict[str, object]:
    """Return the Draft 2020-12 schema, including structural conditional constraints."""
    schema = RequirementAnalysisV1Payload.model_json_schema()
    schema["$schema"] = JSON_SCHEMA_DRAFT
    schema["$id"] = "https://gametest-ai.local/schemas/requirement-analysis-1.0.schema.json"
    definitions = schema["$defs"]

    condition = definitions["ConditionItem"]
    condition["properties"]["value"] = {
        "anyOf": [
            {"type": "string"},
            {"type": "integer"},
            {"type": "number"},
            {"type": "boolean"},
            {
                "type": "array",
                "items": {
                    "anyOf": [
                        {"type": "string"},
                        {"type": "integer"},
                        {"type": "number"},
                        {"type": "boolean"},
                    ]
                },
                "uniqueItems": True,
                "minItems": 1,
            },
        ]
    }
    scalar_schema = {
        "anyOf": [{"type": "string"}, {"type": "integer"}, {"type": "number"}, {"type": "boolean"}]
    }
    array_schema = {"type": "array", "items": scalar_schema, "minItems": 1, "uniqueItems": True}
    condition["allOf"] = [
        {
            "if": {
                "properties": {"operator": {"enum": ["exists", "not_exists"]}},
                "required": ["operator"],
            },
            "then": {"not": {"required": ["value"]}},
            "else": {"required": ["value"]},
        },
        {
            "if": {"properties": {"operator": {"enum": ["eq", "neq"]}}, "required": ["operator"]},
            "then": {"properties": {"value": scalar_schema}},
        },
        {
            "if": {
                "properties": {"operator": {"enum": ["in", "not_in"]}},
                "required": ["operator"],
            },
            "then": {"properties": {"value": array_schema}},
        },
        {
            "if": {
                "properties": {"operator": {"enum": ["contains", "not_contains"]}},
                "required": ["operator"],
            },
            "then": {"properties": {"value": {"anyOf": [{"type": "string"}, array_schema]}}},
        },
        {
            "if": {
                "properties": {"operator": {"enum": ["gt", "gte", "lt", "lte"]}},
                "required": ["operator"],
            },
            "then": {"properties": {"value": {"type": "number"}}},
        },
    ]
    definitions["Conditions"]["properties"]["items"]["uniqueItems"] = True
    definitions["Conditions"]["allOf"] = [
        {
            "if": {"properties": {"logic": {"const": "any"}}, "required": ["logic"]},
            "then": {"properties": {"items": {"minItems": 1}}},
        }
    ]

    evidence = definitions["Evidence"]
    evidence["properties"]["missing_information"]["uniqueItems"] = True
    evidence["allOf"] = [
        {
            "if": {
                "properties": {"source_type": {"const": "missing_evidence"}},
                "required": ["source_type"],
            },
            "then": {
                "properties": {
                    "source_ref": {"type": "null"},
                    "excerpt": {"const": ""},
                    "missing_information": {"minItems": 1},
                }
            },
            "else": {"properties": {"source_ref": {"$ref": "#/$defs/SourceRef"}}},
        },
        {
            "if": {
                "properties": {"source_type": {"enum": ["requirement_text", "project_context"]}},
                "required": ["source_type"],
            },
            "then": {"properties": {"missing_information": {"maxItems": 0}}},
        },
    ]

    numeric = definitions["NumericConstraint"]
    numeric["properties"]["operator"] = {
        "enum": ["eq", "neq", "gt", "gte", "lt", "lte"],
        "type": "string",
    }
    numeric["properties"]["value"] = {"type": "number"}
    numeric["properties"]["range"] = {"$ref": "#/$defs/NumericRange"}
    numeric["allOf"] = [
        {"if": {"required": ["operator"]}, "then": {"required": ["value"]}},
        {"if": {"required": ["value"]}, "then": {"required": ["operator"]}},
        {"anyOf": [{"required": ["range"]}, {"required": ["operator", "value"]}]},
    ]
    for definition_name, optional_field in (
        ("ExceptionCase", "recovery_behavior"),
        ("NonFunctionalRequirement", "measurement_criteria"),
        ("DesignRisk", "mitigation_suggestion"),
    ):
        definitions[definition_name]["properties"][optional_field] = {
            "type": "string",
            "minLength": 1,
        }
    return schema
