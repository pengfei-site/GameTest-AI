from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

TEST_POINT_SCHEMA_VERSION_V2 = "2.0"
JSON_SCHEMA_DRAFT = "https://json-schema.org/draft/2020-12/schema"

NonEmptyText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]
ModuleId = Annotated[str, StringConstraints(pattern=r"^MOD[0-9]{3,}$")]
PointId = Annotated[str, StringConstraints(pattern=r"^TP[0-9]{3,}$")]
RuleId = Annotated[str, StringConstraints(pattern=r"^R[0-9]{3,}$")]
IntentId = Annotated[str, StringConstraints(pattern=r"^DI[0-9]{3,}$")]
RiskId = Annotated[str, StringConstraints(pattern=r"^DR[0-9]{3,}$")]
SourceType = Literal["business_rule", "design_intent", "design_risk"]
ClassificationTag = Literal[
    "functional",
    "numerical",
    "boundary",
    "exception",
    "design_risk",
]
Priority = Literal["P0", "P1", "P2", "P3"]
RiskLevel = Literal["low", "medium", "high", "critical"]
CoverageStatus = Literal[
    "covered",
    "partially_covered",
    "not_covered",
    "not_applicable",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TestPointModuleV2(StrictModel):
    module_id: ModuleId
    module_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


class SourceReferenceV2(StrictModel):
    source_type: SourceType
    source_id: Annotated[
        str,
        StringConstraints(
            pattern=r"^(R[0-9]{3,}|DI[0-9]{3,}|DR[0-9]{3,})$",
            strip_whitespace=True,
        ),
    ]

    @model_validator(mode="after")
    def validate_source_prefix(self) -> SourceReferenceV2:
        expected_prefix = {
            "business_rule": "R",
            "design_intent": "DI",
            "design_risk": "DR",
        }[self.source_type]
        if not self.source_id.startswith(expected_prefix):
            raise ValueError("source_id prefix does not match source_type")
        return self


class TestPointV2(StrictModel):
    point_id: PointId
    module_id: ModuleId
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    objective: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]
    source_references: Annotated[list[SourceReferenceV2], Field(min_length=1, max_length=20)]
    classification_tags: Annotated[
        list[ClassificationTag],
        Field(min_length=1, max_length=5),
    ]
    test_dimensions: Annotated[
        list[
            Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
        ],
        Field(min_length=1, max_length=20),
    ]
    preconditions: Annotated[
        list[
            Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
        ],
        Field(max_length=20),
    ]
    input_conditions: Annotated[
        list[
            Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
        ],
        Field(max_length=20),
    ]
    expected_behavior: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    priority: Priority
    risk_level: RiskLevel | None = None

    @model_validator(mode="after")
    def validate_unique_collections(self) -> TestPointV2:
        if len(set(self.classification_tags)) != len(self.classification_tags):
            raise ValueError("classification_tags must not contain duplicates")
        source_keys = [(item.source_type, item.source_id) for item in self.source_references]
        if len(set(source_keys)) != len(source_keys):
            raise ValueError("source_references must not contain duplicates")
        return self


class SourceCoverageV2(StrictModel):
    source_type: SourceType
    source_id: Annotated[
        str,
        StringConstraints(
            pattern=r"^(R[0-9]{3,}|DI[0-9]{3,}|DR[0-9]{3,})$",
            strip_whitespace=True,
        ),
    ]
    coverage_status: CoverageStatus
    test_point_ids: Annotated[list[PointId], Field(max_length=500)]
    reason: Annotated[str, StringConstraints(max_length=1000)]

    @model_validator(mode="after")
    def validate_coverage_semantics(self) -> SourceCoverageV2:
        expected_prefix = {
            "business_rule": "R",
            "design_intent": "DI",
            "design_risk": "DR",
        }[self.source_type]
        if not self.source_id.startswith(expected_prefix):
            raise ValueError("source_id prefix does not match source_type")
        if len(set(self.test_point_ids)) != len(self.test_point_ids):
            raise ValueError("test_point_ids must not contain duplicates")

        has_points = bool(self.test_point_ids)
        requires_points = self.coverage_status in {"covered", "partially_covered"}
        if has_points != requires_points:
            raise ValueError(
                "covered/partially_covered require test_point_ids; "
                "not_covered/not_applicable require an empty list"
            )
        if self.coverage_status != "covered" and not self.reason.strip():
            raise ValueError("reason is required unless coverage_status is covered")
        return self


class CoverageSummaryV2(StrictModel):
    source_coverage: Annotated[list[SourceCoverageV2], Field(max_length=1500)]

    @model_validator(mode="after")
    def validate_unique_sources(self) -> CoverageSummaryV2:
        keys = [(item.source_type, item.source_id) for item in self.source_coverage]
        if len(set(keys)) != len(keys):
            raise ValueError("source_coverage must not contain duplicate sources")
        return self


class TestPointV2Payload(StrictModel):
    schema_version: Literal["2.0"]
    modules: Annotated[list[TestPointModuleV2], Field(min_length=1, max_length=50)]
    test_points: Annotated[list[TestPointV2], Field(min_length=1, max_length=500)]
    coverage_summary: CoverageSummaryV2

    @model_validator(mode="after")
    def validate_batch_uniqueness_and_module_references(self) -> TestPointV2Payload:
        module_ids = [item.module_id for item in self.modules]
        point_ids = [item.point_id for item in self.test_points]
        if len(set(module_ids)) != len(module_ids):
            raise ValueError("module_id values must be unique within the batch")
        if len(set(point_ids)) != len(point_ids):
            raise ValueError("point_id values must be unique within the batch")
        known_modules = set(module_ids)
        unknown_modules = {item.module_id for item in self.test_points} - known_modules
        if unknown_modules:
            raise ValueError(f"test_points reference unknown modules: {sorted(unknown_modules)}")
        return self


def test_point_v2_json_schema() -> dict[str, object]:
    """Return the Draft 2020-12 contract, including conditional source/coverage rules."""
    schema = TestPointV2Payload.model_json_schema()
    schema["$schema"] = JSON_SCHEMA_DRAFT
    definitions = schema["$defs"]

    source_prefix_conditions = [
        ("business_rule", r"^R[0-9]{3,}$"),
        ("design_intent", r"^DI[0-9]{3,}$"),
        ("design_risk", r"^DR[0-9]{3,}$"),
    ]
    for definition_name in ("SourceReferenceV2", "SourceCoverageV2"):
        definition = definitions[definition_name]
        definition["allOf"] = [
            {
                "if": {
                    "properties": {"source_type": {"const": source_type}},
                    "required": ["source_type"],
                },
                "then": {"properties": {"source_id": {"pattern": pattern}}},
            }
            for source_type, pattern in source_prefix_conditions
        ]

    coverage_schema = definitions["SourceCoverageV2"]
    coverage_schema["allOf"].extend(
        [
            {
                "if": {
                    "properties": {
                        "coverage_status": {"enum": ["covered", "partially_covered"]}
                    },
                    "required": ["coverage_status"],
                },
                "then": {"properties": {"test_point_ids": {"minItems": 1}}},
            },
            {
                "if": {
                    "properties": {
                        "coverage_status": {"enum": ["not_covered", "not_applicable"]}
                    },
                    "required": ["coverage_status"],
                },
                "then": {
                    "properties": {
                        "test_point_ids": {"maxItems": 0},
                        "reason": {"minLength": 1},
                    }
                },
            },
            {
                "if": {
                    "properties": {"coverage_status": {"const": "partially_covered"}},
                    "required": ["coverage_status"],
                },
                "then": {"properties": {"reason": {"minLength": 1}}},
            },
        ]
    )

    point_schema = definitions["TestPointV2"]
    point_schema["properties"]["classification_tags"]["uniqueItems"] = True
    point_schema["properties"]["source_references"]["uniqueItems"] = True
    coverage_schema["properties"]["test_point_ids"]["uniqueItems"] = True
    definitions["CoverageSummaryV2"]["properties"]["source_coverage"]["uniqueItems"] = True
    return schema
