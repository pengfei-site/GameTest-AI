from app.test_points.models_v1 import TEST_POINT_SCHEMA_VERSION
from app.test_points.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    SYSTEM_PROMPT_V1,
    USER_PROMPT_TEMPLATE_V1,
    prompt_output_schema_v1,
    prompt_version_metadata_v1,
)


def test_v1_user_prompt_variables_match_executor_supported_context() -> None:
    variables = {
        "generation_profile",
        "batch_id",
        "analysis_id",
        "context_sha256",
        "options",
        "requirement_context",
    }
    declared = PROMPT_VARIABLES_SCHEMA_V1["properties"]
    assert isinstance(declared, dict)
    assert set(declared) == variables
    assert set(PROMPT_VARIABLES_SCHEMA_V1["required"]) == variables
    assert PROMPT_VARIABLES_SCHEMA_V1["additionalProperties"] is False

    template_variables = {
        part.removeprefix("{{").removesuffix("}}")
        for part in USER_PROMPT_TEMPLATE_V1.split()
        if part.startswith("{{") and part.endswith("}}")
    }
    assert template_variables == variables


def test_v1_system_prompt_preserves_source_and_design_risk_semantics() -> None:
    assert "冻结需求分析上下文是唯一业务依据" in SYSTEM_PROMPT_V1
    assert "needs_confirmation" in SYSTEM_PROMPT_V1
    assert "design_intents" in SYSTEM_PROMPT_V1
    assert "design_risks" in SYSTEM_PROMPT_V1
    assert "不得编造高投入玩家与普通玩家之间的收益差异" in SYSTEM_PROMPT_V1
    assert "coverage_summary.source_coverage" in SYSTEM_PROMPT_V1
    assert (\n        "顶层必须且只能包含 schema_version、modules、test_points、coverage_summary"\n        in SYSTEM_PROMPT_V1\n    )


def test_v1_prompt_output_schema_matches_generation_contract() -> None:
    schema = prompt_output_schema_v1()

    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert (\n        schema["properties"]["schema_version"]["const"] == TEST_POINT_SCHEMA_VERSION\n    )
    assert set(schema["required"]) == {
        "schema_version",
        "modules",
        "test_points",
        "coverage_summary",
    }


def test_v1_prompt_metadata_uses_independent_prompt_and_schema_versions() -> None:
    metadata = prompt_version_metadata_v1()

    assert metadata["schema_version"] == "1.0"
    assert metadata["system_prompt_version"] == "1"
    assert metadata["user_prompt_version"] == "1"
