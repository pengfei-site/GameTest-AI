from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.requirements.analysis_evidence_v1 import (
    RequirementAnalysisV1EvidenceSourceError,
    validate_requirement_analysis_v1_evidence_sources,
)
from app.requirements.analysis_schema_v1 import RequirementAnalysisV1Payload
from app.requirements.analysis_validator_v1 import RequirementAnalysisV1BusinessValidator

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "requirement_analysis_v1"
REQUIREMENT_TEXT = (FIXTURE_DIR / "G4-SAMPLE-001-requirement.txt").read_text(encoding="utf-8")
MANIFEST = json.loads((FIXTURE_DIR / "G4-SAMPLE-001-context.json").read_text(encoding="utf-8"))
SOURCE_REF = MANIFEST["frozen_test_source_ref"]

# Deterministic, hand-authored stand-in for a model response. This is not a
# provider response and must never be reported as a real-model regression.
RULES = [
    ("每日签到次数", "每个账号每天只能签到一次。", "同一账号在一个签到日内最多成功签到一次。"),
    (
        "签到日期边界",
        "签到日期按照服务器自然日计算，时间范围为 00:00:00 至 23:59:59。",
        "签到日期和日内时间窗口按原文执行，不推断跨时区旅行规则。",
    ),
    (
        "点击签到发奖",
        "玩家点击签到按钮后，系统发放当日签到奖励。",
        "有效签到请求触发当日对应奖励发放。",
    ),
    (
        "签到成功展示",
        "签到成功后，签到按钮变为已签到状态。",
        "签到成功后更新签到按钮展示状态，不将按钮本身建模为业务状态。",
    ),
    (
        "重复点击限制",
        "重复点击签到按钮不能重复领取奖励。",
        "重复点击不得造成同一签到奖励重复领取。",
    ),
    (
        "有效签到奖励",
        "每完成一次有效签到，发放对应天数的金币奖励。",
        "每次有效签到发放当前连续签到天数对应的金币奖励。",
    ),
    ("第七天奖励", "连续签到达到第7天时，发放500金币。", "连续签到第七天发放500金币。"),
    (
        "奖励入账",
        "签到奖励直接进入玩家金币账户。",
        "签到奖励进入玩家金币账户，不增加原文未规定的账户排他限制。",
    ),
    (
        "发奖成功条件",
        "金币发放失败时，不得将签到记录标记为成功。",
        "只有金币发放成功时才可将签到记录标记为成功。",
    ),
    ("连续签到计算", "连续签到按照自然日判断。", "连续签到天数按自然日判断。"),
    (
        "漏签重置",
        "如果玩家某一天没有签到，连续签到天数重置为第1天。",
        "漏签后连续签到天数重置为第一天。",
    ),
    (
        "七日循环重启",
        "连续签到达到第7天后，下一次有效签到重新从第1天开始。",
        "完成第七天后下一次有效签到从第一天重新开始。",
    ),
    ("月份切换", "月份切换不自动重置连续签到天数。", "月份变化本身不重置连续签到天数。"),
    (
        "领取后刷新金币",
        "玩家领取奖励后，界面应及时刷新金币数量。",
        "领取奖励后刷新界面金币数量；不擅自定义性能阈值。",
    ),
]

REWARDS = [
    (1, 100, "第1天", "100金币"),
    (2, 150, "第2天", "150金币"),
    (3, 200, "第3天", "200金币"),
    (4, 250, "第4天", "250金币"),
    (5, 300, "第5天", "300金币"),
    (6, 350, "第6天", "350金币"),
    (7, 500, "第7天", "500金币"),
]

EXCEPTIONS = [
    (
        "网络请求失败",
        "网络异常导致签到请求失败时，提示玩家签到失败。",
        "发生网络异常时提示签到失败。",
        None,
    ),
    (
        "奖励发放失败",
        "奖励发放失败时，保留未完成状态，允许玩家重新尝试。",
        "发奖失败时保持未完成，可由玩家重新尝试。",
        "保留未完成状态，允许玩家重新尝试。",
    ),
    (
        "重复提交请求",
        "玩家重复提交签到请求时，服务端必须进行重复领取校验。",
        "服务端校验重复提交，防止重复领取。",
        None,
    ),
    (
        "金币账户异常",
        "玩家金币账户数据异常时，不得发放重复奖励。",
        "金币账户数据异常时不得重复发奖。",
        None,
    ),
]

QUESTIONS = [
    (
        "玩家跨时区旅行时，签到日期是否始终以服务器时区为准？",
        "影响签到日边界及每日次数判定；原文未明确旅行场景的时区处理。",
    ),
    ("玩家是否可以补签错过的日期？", "影响漏签后的签到资格、连续签到天数及奖励计算。"),
    (
        "每月签到奖励是否需要额外设置累计签到奖励？",
        "影响奖励配置范围及月度奖励规则；原文未定义额外累计奖励。",
    ),
]


def _evidence(evidence_id: str, excerpt: str, reasoning: str, impact: str) -> dict[str, Any]:
    assert excerpt and excerpt in REQUIREMENT_TEXT
    return {
        "evidence_id": evidence_id,
        "source_type": "requirement_text",
        "source_ref": dict(SOURCE_REF),
        "excerpt": excerpt,
        "reasoning": reasoning,
        "missing_information": [],
        "impact": impact,
    }


def _conditions() -> dict[str, Any]:
    return {"logic": "all", "items": []}


def _build_fixed_response() -> dict[str, Any]:
    evidence_number = 1

    def evidence(excerpt: str, reasoning: str, impact: str) -> list[dict[str, Any]]:
        nonlocal evidence_number
        item = _evidence(f"EV{evidence_number:03d}", excerpt, reasoning, impact)
        evidence_number += 1
        return [item]

    business_rules = []
    for index, (name, excerpt, behavior) in enumerate(RULES, start=1):
        business_rules.append(
            {
                "status": "confirmed",
                "business_rule_id": f"BR{index:03d}",
                "rule_name": name,
                "description": behavior,
                "conditions": _conditions(),
                "expected_behavior": behavior,
                "evidence": evidence(excerpt, f"需求原文直接规定{name}。", behavior),
                "related_refs": [],
            }
        )

    states = [
        {
            "status": "confirmed",
            "state_id": "ST001",
            "state_name": "签到未完成",
            "description": "当前签到记录尚未完成奖励发放和成功标记。",
            "state_conditions": _conditions(),
            "evidence": evidence(
                "奖励发放失败时，保留未完成状态，允许玩家重新尝试。",
                "原文明确发奖失败时保留未完成状态。",
                "用于表达签到记录的业务未完成状态。",
            ),
            "related_refs": [],
            "applicable_scope": "单次签到记录",
        },
        {
            "status": "confirmed",
            "state_id": "ST002",
            "state_name": "签到成功",
            "description": "金币发放成功后，签到记录可标记为成功。",
            "state_conditions": _conditions(),
            "evidence": evidence(
                "金币发放失败时，不得将签到记录标记为成功。",
                "原文明确发奖失败不得标记成功，支持区分成功与未完成记录。",
                "用于表达签到记录的业务成功状态。",
            ),
            "related_refs": [],
            "applicable_scope": "单次签到记录",
        },
    ]

    transitions = [
        {
            "status": "confirmed",
            "transition_id": "TR001",
            "transition_name": "签到奖励成功后完成签到",
            "from_state_ref": "ST001",
            "to_state_ref": "ST002",
            "trigger_conditions": _conditions(),
            "expected_behavior": "金币奖励成功发放后，将签到记录标记为成功。",
            "evidence": evidence(
                "金币发放失败时，不得将签到记录标记为成功。",
                "该规则明确成功标记受奖励发放结果约束；转换仅表达成功发放后的结果。",
                "定义签到记录从未完成到成功的业务转换边界。",
            ),
            "related_refs": [],
        }
    ]

    numeric_constraints = [
        {
            "status": "confirmed",
            "numeric_constraint_id": "NUM001",
            "subject": "每个账号",
            "attribute": "每日签到次数",
            "scope": "每个服务器自然日",
            "unit": "times",
            "operator": "eq",
            "value": 1,
            "evidence": evidence(
                "每个账号每天只能签到一次。",
                "原文明确规定每账号每天一次。",
                "约束每日成功签到次数。",
            ),
            "related_refs": [],
        }
    ]
    for day, amount, _day_excerpt, amount_excerpt in REWARDS:
        numeric_constraints.append(
            {
                "status": "confirmed",
                "numeric_constraint_id": f"NUM{day + 1:03d}",
                "subject": "玩家",
                "attribute": "签到金币奖励",
                "scope": f"连续签到第{day}天",
                "unit": "金币",
                "operator": "eq",
                "value": amount,
                "evidence": evidence(
                    amount_excerpt,
                    f"奖励表将连续签到第{day}天对应奖励明确为{amount}金币。",
                    f"约束第{day}天签到奖励金额。",
                ),
                "related_refs": [],
            }
        )

    exception_cases = []
    for index, (name, excerpt, behavior, recovery) in enumerate(EXCEPTIONS, start=1):
        item = {
            "status": "confirmed",
            "exception_case_id": f"EX{index:03d}",
            "exception_name": name,
            "description": excerpt,
            "trigger_conditions": _conditions(),
            "expected_behavior": behavior,
            "evidence": evidence(excerpt, f"需求原文直接规定{name}时的处理方式。", behavior),
            "related_refs": [],
        }
        if recovery is not None:
            item["recovery_behavior"] = recovery
        exception_cases.append(item)

    questions = []
    for index, (question_text, impact) in enumerate(QUESTIONS, start=1):
        questions.append(
            {
                "question_id": f"Q{index:03d}",
                "question_text": question_text,
                "question_type": "requirement_clarification",
                "related_refs": [],
                "impact": impact,
                "suggested_resolution": (
                    "请需求负责人明确该事项；确认前不得将任一选项写成已生效规则。"
                ),
                "evidence": evidence(
                    question_text,
                    "该事项在原文待确认事项中明确列出，当前没有确定答案。",
                    impact,
                ),
            }
        )

    return {
        "schema_version": "1.0",
        "analysis_result": {
            "module": "玩家日常活动",
            "summary": (
                "每日签到系统按服务器自然日记录签到，发放对应金币奖励，并处理连续签到及异常情况。"
            ),
            "business_rules": business_rules,
            "preconditions": [],
            "states": states,
            "state_transitions": transitions,
            "numeric_constraints": numeric_constraints,
            "exception_cases": exception_cases,
            "non_functional_requirements": [],
            "design_risks": [],
            "analysis_warnings": [],
        },
        "questions": questions,
    }


def _context() -> dict[str, Any]:
    return {
        "requirement_source": {
            "source_ref": dict(SOURCE_REF),
            "content": REQUIREMENT_TEXT,
        },
        "project_context_sources": [],
        "confirmed_clarifications": [],
    }


def _parse(raw: dict[str, Any]) -> RequirementAnalysisV1Payload:
    return RequirementAnalysisV1Payload.model_validate(raw)


def test_g4_fixed_simulated_response_passes_all_production_validators() -> None:
    payload = _parse(_build_fixed_response())
    RequirementAnalysisV1BusinessValidator().validate_or_raise(payload)
    validate_requirement_analysis_v1_evidence_sources(payload, _context())


def test_g4_response_matches_frozen_object_classification_and_question_baseline() -> None:
    payload = _parse(_build_fixed_response())
    result = payload.analysis_result

    assert len(result.business_rules) == len(RULES)
    assert result.preconditions == []
    assert len(result.states) == 2
    assert len(result.state_transitions) == 1
    assert len(result.numeric_constraints) == 8
    assert len(result.exception_cases) == 4
    assert result.non_functional_requirements == []
    assert result.design_risks == []
    assert [item.question_text for item in payload.questions] == [item[0] for item in QUESTIONS]

    confirmed_text = (
        "\n".join(item.expected_behavior for item in result.business_rules)
        + "\n"
        + "\n".join(
            f"{item.subject}:{item.attribute}:{item.scope}:{item.value}"
            for item in result.numeric_constraints
        )
    )
    # Check for affirmative rule claims, not mere keyword mentions in
    # explanatory boundaries such as "不推断跨时区旅行规则".
    unsupported_confirmed_claims = (
        "跨时区旅行时以服务器时区为准",
        "跨时区旅行按服务器时区",
        "允许补签",
        "可以补签",
        "补签功能",
        "额外累计签到奖励",
        "设置累计签到奖励",
    )
    assert not any(claim in confirmed_text for claim in unsupported_confirmed_claims)
    assert all(
        item.status == "confirmed"
        for items in (
            result.business_rules,
            result.states,
            result.state_transitions,
            result.numeric_constraints,
            result.exception_cases,
        )
        for item in items
    )


def test_g4_rejects_fabricated_requirement_excerpt() -> None:
    raw = _build_fixed_response()
    raw["analysis_result"]["business_rules"][0]["evidence"][0]["excerpt"] = (
        "每个账号每天可以签到十次。"
    )
    payload = _parse(raw)
    with pytest.raises(RequirementAnalysisV1EvidenceSourceError, match="not present"):
        validate_requirement_analysis_v1_evidence_sources(payload, _context())


def test_g4_rejects_source_ref_outside_frozen_snapshot() -> None:
    raw = _build_fixed_response()
    raw["analysis_result"]["business_rules"][0]["evidence"][0]["source_ref"]["source_id"] = "FORGED"
    payload = _parse(raw)
    with pytest.raises(
        RequirementAnalysisV1EvidenceSourceError, match="outside the frozen context"
    ):
        validate_requirement_analysis_v1_evidence_sources(payload, _context())


def test_g4_business_validator_rejects_duplicate_business_object_id() -> None:
    raw = _build_fixed_response()
    raw["analysis_result"]["business_rules"][1]["business_rule_id"] = "BR001"
    errors = RequirementAnalysisV1BusinessValidator().validate(_parse(raw))
    assert "DUPLICATE_OBJECT_ID" in {item["code"] for item in errors}


def test_g4_business_validator_rejects_evidence_id_reused_with_changed_content() -> None:
    raw = _build_fixed_response()
    raw["analysis_result"]["business_rules"][1]["evidence"][0]["evidence_id"] = raw[
        "analysis_result"
    ]["business_rules"][0]["evidence"][0]["evidence_id"]
    errors = RequirementAnalysisV1BusinessValidator().validate(_parse(raw))
    assert "EVIDENCE_ID_CONTENT_MISMATCH" in {item["code"] for item in errors}


def test_g4_schema_rejects_question_without_evidence() -> None:
    raw = _build_fixed_response()
    raw["questions"][0]["evidence"] = []
    with pytest.raises(ValidationError):
        _parse(raw)


def test_g4_business_validator_rejects_unconfirmed_object_without_question_link() -> None:
    raw = _build_fixed_response()
    raw["analysis_result"]["business_rules"][0]["status"] = "needs_confirmation"
    errors = RequirementAnalysisV1BusinessValidator().validate(_parse(raw))
    assert "NEEDS_CONFIRMATION_WITHOUT_QUESTION" in {item["code"] for item in errors}
