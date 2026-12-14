from app.requirements.analysis_schema_v2 import REQUIREMENT_ANALYSIS_SCHEMA_VERSION
from app.requirements.prompt_v2 import (
    PROMPT_VARIABLES_SCHEMA_V2,
    SYSTEM_PROMPT_V2,
    USER_PROMPT_TEMPLATE_V2,
    prompt_output_schema_v2,
    prompt_version_metadata_v2,
)


def test_v2_user_prompt_has_only_the_supported_requirement_variable() -> None:
    assert USER_PROMPT_TEMPLATE_V2.count("{{requirement}}") == 1
    assert "{{" not in USER_PROMPT_TEMPLATE_V2.replace("{{requirement}}", "")
    assert "}}" not in USER_PROMPT_TEMPLATE_V2.replace("{{requirement}}", "")
    assert PROMPT_VARIABLES_SCHEMA_V2["required"] == ["requirement"]
    assert PROMPT_VARIABLES_SCHEMA_V2["additionalProperties"] is False


def test_v2_system_prompt_enforces_source_evidence_and_strict_response_envelope() -> None:
    assert "唯一业务事实来源" in SYSTEM_PROMPT_V2
    assert "source_text" in SYSTEM_PROMPT_V2
    assert "analysis_warnings" in SYSTEM_PROMPT_V2
    assert "design_intents" in SYSTEM_PROMPT_V2
    assert "design_risks" in SYSTEM_PROMPT_V2
    assert "related_source_ids" in SYSTEM_PROMPT_V2
    assert "顶层必须且只能包含 analysis_result 和 questions" in SYSTEM_PROMPT_V2
    assert "不得输出 Markdown" in SYSTEM_PROMPT_V2


def test_v2_prompt_output_schema_matches_versioned_contract() -> None:
    schema = prompt_output_schema_v2()

    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["required"] == ["analysis_result", "questions"]
    assert schema["properties"].keys() == {"analysis_result", "questions"}
    analysis_fields = schema["$defs"]["RequirementAnalysisV2Result"]["properties"]
    assert "design_intents" in analysis_fields
    assert "design_risks" in analysis_fields


def test_v2_prompt_metadata_matches_schema_version() -> None:
    metadata = prompt_version_metadata_v2()

    assert metadata["schema_version"] == REQUIREMENT_ANALYSIS_SCHEMA_VERSION == "2.0"
    assert metadata["system_prompt_version"] == "2"
    assert metadata["user_prompt_version"] == "2"
