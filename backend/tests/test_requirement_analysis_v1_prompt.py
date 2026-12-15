from __future__ import annotations

import json

from app.requirements.analysis_schema_v1 import requirement_analysis_v1_json_schema
from app.requirements.prompt_v1 import (
    PROMPT_VARIABLES_SCHEMA_V1,
    REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
    SYSTEM_PROMPT_V1,
    SYSTEM_PROMPT_VERSION_V1,
    USER_PROMPT_TEMPLATE_V1,
    USER_PROMPT_VERSION_V1,
    prompt_output_schema_v1,
    prompt_version_metadata_v1,
    serialize_requirement_context_v1,
)


def test_v1_prompt_template_variables_match_declared_schema() -> None:
    declared = PROMPT_VARIABLES_SCHEMA_V1
    assert declared["additionalProperties"] is False
    assert declared["required"] == ["requirement_context"]
    assert set(declared["properties"]) == {"requirement_context"}
    assert USER_PROMPT_TEMPLATE_V1.count("{{requirement_context}}") == 1
    assert "{{" not in USER_PROMPT_TEMPLATE_V1.replace("{{requirement_context}}", "")
    assert "}}" not in USER_PROMPT_TEMPLATE_V1.replace("{{requirement_context}}", "")


def test_v1_prompt_defines_frozen_eight_object_and_evidence_boundaries() -> None:
    for object_name in (
        "business_rules",
        "preconditions",
        "states",
        "state_transitions",
        "numeric_constraints",
        "exception_cases",
        "non_functional_requirements",
        "design_risks",
    ):
        assert object_name in SYSTEM_PROMPT_V1

    assert "不得增加 design_intents、target_players、player_value_analysis" in SYSTEM_PROMPT_V1
    assert "confirmed_clarifications" in SYSTEM_PROMPT_V1
    assert "source_id、source_name、source_version、location" in SYSTEM_PROMPT_V1
    assert "missing_evidence" in SYSTEM_PROMPT_V1
    assert "needs_confirmation" in SYSTEM_PROMPT_V1


def test_v1_prompt_output_schema_is_the_frozen_schema_generator() -> None:
    assert prompt_output_schema_v1() == requirement_analysis_v1_json_schema()


def test_v1_prompt_metadata_keeps_contract_and_prompt_versions_distinct() -> None:
    metadata = prompt_version_metadata_v1()
    assert metadata == {
        "contract_version": "requirement-analysis-1.0",
        "prompt_contract_version": REQUIREMENT_ANALYSIS_PROMPT_CONTRACT_VERSION_V1,
        "schema_version": "1.0",
        "system_prompt_version": SYSTEM_PROMPT_VERSION_V1,
        "user_prompt_version": USER_PROMPT_VERSION_V1,
    }


def test_context_serialization_is_deterministic_and_preserves_unicode() -> None:
    context = {
        "requirement_source": {"source_id": "REQ001", "content": "每日签到奖励"},
        "project_context_sources": [{"source_id": "CTX001", "content": "项目背景"}],
        "confirmed_clarifications": [],
    }
    serialized = serialize_requirement_context_v1(context)
    assert serialized == json.dumps(
        context, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    assert "每日签到奖励" in serialized
    assert "项目背景" in serialized


def test_executor_renders_v1_context_variable_without_mutating_json_braces() -> None:
    from app.ai_platform.execution import RequirementAnalysisTaskExecutor

    rendered = RequirementAnalysisTaskExecutor._render_prompt(
        "输入：{{requirement_context}}",
        "legacy requirement",
        variables={"requirement_context": '{"content":"保留 {{literal}} 和 JSON {}"}'},
    )
    assert rendered == '输入：{"content":"保留 {{literal}} 和 JSON {}"}'


def test_executor_rejects_unknown_or_malformed_v1_prompt_variables() -> None:
    import pytest

    from app.ai_platform.execution import RequirementAnalysisTaskExecutor
    from app.ai_platform.provider_adapters import ProviderResponseError

    with pytest.raises(ProviderResponseError, match="unsupported variable"):
        RequirementAnalysisTaskExecutor._render_prompt(
            "{{unexpected}}", "", variables={"requirement_context": "{}"}
        )
    with pytest.raises(ProviderResponseError, match="invalid variable"):
        RequirementAnalysisTaskExecutor._render_prompt(
            "{{requirement_context", "", variables={"requirement_context": "{}"}
        )


def test_v1_prompt_explicitly_matches_schema_field_names_and_id_formats() -> None:
    required_tokens = (
        '"business_rule_id"',
        '"rule_name"',
        '"precondition_id"',
        '"state_id"',
        '"transition_id"',
        '"numeric_constraint_id"',
        '"exception_case_id"',
        '"nfr_id"',
        '"design_risk_id"',
        '"condition_type"',
        '"operator"',
        '"evidence_id"',
        '"source_ref"',
        '"missing_information"',
        '"analysis_warnings"',
        '"questions"',
        '"BR001"',
        '"PRE001"',
        '"ST001"',
        '"TR001"',
        '"NUM001"',
        '"EX001"',
        '"NFR001"',
        '"RSK001"',
        '"EV001"',
    )
    for token in required_tokens:
        assert token in SYSTEM_PROMPT_V1

    assert "不得加连字符" in SYSTEM_PROMPT_V1
    assert "同一份 Evidence 被多个业务对象或 Question 引用时" in SYSTEM_PROMPT_V1
    assert "内容完全相同的 Evidence 不得使用不同 ID 重复创建" in SYSTEM_PROMPT_V1
    assert "九个数组即使没有内容也必须输出 []" in SYSTEM_PROMPT_V1
    assert "精简表达、最小充分 excerpt 和紧凑 JSON 排版" in SYSTEM_PROMPT_V1


def test_v1_system_prompt_revision_has_a_new_snapshot_version() -> None:
    assert SYSTEM_PROMPT_VERSION_V1 == "3"


def test_v1_prompt_requires_byte_equivalent_evidence_reuse() -> None:
    required_rules = (
        "首次定义、全局复用",
        "逐字段复制首次生成的完整 Evidence 对象",
        "不得针对引用对象重新措辞、缩写、补充或改写 reasoning/impact",
        "完整 JSON 对象必须字节级内容等价",
        "最终 JSON 中每次引用仍须输出完整对象",
    )
    for rule in required_rules:
        assert rule in SYSTEM_PROMPT_V1


def test_v1_prompt_shows_valid_and_invalid_condition_value_shapes() -> None:
    assert (
        '{"condition_type":"签到记录","operator":"not_exists",'
        '"description":"当日不存在签到记录"}'
    ) in SYSTEM_PROMPT_V1
    assert (
        '{"condition_type":"连续签到天数","operator":"gte",'
        '"description":"连续签到至少达到3天","value":3}'
    ) in SYSTEM_PROMPT_V1
    assert (
        '{"condition_type":"签到记录","operator":"not_exists",'
        '"description":"当日不存在签到记录","value":false}'
    ) in SYSTEM_PROMPT_V1
    assert (
        '{"condition_type":"连续签到天数","operator":"gte",'
        '"description":"连续签到至少达到3天","value":"3"}'
    ) in SYSTEM_PROMPT_V1
