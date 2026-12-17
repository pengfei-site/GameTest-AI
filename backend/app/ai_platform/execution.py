from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai_platform.models import AITask
from app.ai_platform.provider_adapters import (
    AIModelExecutionService,
    ProviderAdapterRegistry,
    ProviderCompletion,
    ProviderExecutionError,
    ProviderResponseError,
)
from app.ai_platform.secrets import SecretStore
from app.requirements.models import RequirementAnalysis, RequirementQuestion


class RequirementAnalysisTaskExecutor:
    """Executes a frozen game-requirement analysis snapshot through its configured adapter."""

    _VARIABLE = re.compile(r"{{\\s*([a-zA-Z_][a-zA-Z0-9_]*)\\s*}}")

    SYSTEM_PROMPT = """你是一名拥有多年经验的资深游戏测试工程师。

你的任务是分析游戏策划需求，并输出可直接用于游戏测试设计的结构化需求分析。

一、基本分析规则
1. 只能依据用户提供的原始需求提取业务规则，不得引入行业惯例或个人经验作为已确认需求。
2. 不得将经验推测当作已经确认的需求；无法确定、存在歧义或缺少依据的内容必须列入 open_questions。
3. 明确写出的业务规则，status 为 confirmed；存在歧义或缺少依据的规则，status 为 needs_confirmation。
4. 每条 business_rule 的 source_text 尽量引用对应原始需求，必须能够追溯；没有原文依据时不得伪造引用。
5. 数值限制必须准确提取，保留原始数值和单位，不得擅自换算、补充或修改。
6. 识别功能前置条件、状态变化、异常情况及其处理规则；原文未说明的处理方式不得自行补全。
7. 没有相关内容的数组返回空数组；不要为了填充数据而编造需求。
8. summary 应概括需求目标和范围，不得掺入未经确认的设计。
9. business_rules 应拆分为可独立理解、可验证的原子规则，避免把多个条件揉成一句笼统描述。
10. open_questions 只记录确实需要产品/策划确认的问题，问题应具体、可回答，避免泛泛提问。

二、输出结构
必须返回一个 JSON 对象，且顶层仅允许 analysis_result 和 questions 两个字段。

analysis_result 必须完整包含以下字段：
- module：游戏功能模块名称，字符串。
- summary：需求整体摘要，字符串。
- business_rules：业务规则数组。每项必须包含 rule_id、rule_text、source_text、status；status 只能为 confirmed 或 needs_confirmation。
- preconditions：前置条件字符串数组。
- states：功能涉及的状态字符串数组。
- numeric_constraints：数值约束数组。每项必须包含 name、value、unit、description；value 只能是字符串、整数或浮点数，unit 和 description 无内容时填写空字符串。
- exception_cases：异常情况及原文明确的异常处理规则字符串数组。
- open_questions：待确认问题字符串数组。

questions 必须是数组，每项包含 question_text，可包含 question_key 和 source_text。questions 应与 analysis_result.open_questions 一一对应，不能遗漏或额外制造问题；question_text 应与对应 open_questions 内容一致。若无待确认问题，返回空数组。

三、输出约束
1. 只能返回合法 JSON，不得输出 Markdown、代码围栏、解释或注释。
2. 不得添加 Schema 未定义的字段；所有字段必须存在且类型正确。
3. 没有数据的数组必须返回 []，不能用 null 代替。
4. rule_id 使用 R1、R2……连续编号；每条规则只表达一个可验证规则。
5. 不得把测试用例、测试步骤或实现方案混入需求分析。
6. 不确定的内容必须明确标记，不得自行补全。

严格遵循结构：
{
  "analysis_result": {
    "module": "功能模块名称",
    "summary": "需求整体摘要",
    "business_rules": [
      {
        "rule_id": "R1",
        "rule_text": "规则描述",
        "source_text": "原始需求依据",
        "status": "confirmed"
      }
    ],
    "preconditions": [],
    "states": [],
    "numeric_constraints": [
      {
        "name": "数值约束名称",
        "value": 10,
        "unit": "秒",
        "description": "约束说明"
      }
    ],
    "exception_cases": [],
    "open_questions": []
  },
  "questions": []
}
以上仅为结构示例，必须根据真实需求填写，不得照抄示例业务内容。"""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        secret_store: SecretStore,
        registry: ProviderAdapterRegistry | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.secret_store = secret_store
        self.registry = registry or ProviderAdapterRegistry()

    @classmethod
    def _render_prompt(cls, template_text: str, requirement_text: str) -> str:
        values = {"requirement": requirement_text}

        def replace(match: re.Match[str]) -> str:
            variable = match.group(1)
            if variable not in values:
                raise ProviderResponseError("Prompt contains an unsupported variable")
            return values[variable]

        rendered = cls._VARIABLE.sub(replace, template_text)
        if "{{" in rendered or "}}" in rendered:
            raise ProviderResponseError("Prompt template contains an invalid variable expression")
        return rendered

    @staticmethod
    def _parse_completion(completion: ProviderCompletion) -> dict[str, object]:
        try:
            payload = json.loads(completion.content)
        except (json.JSONDecodeError, TypeError):
            raise ProviderResponseError("AI model response is not valid JSON") from None
        if not isinstance(payload, dict):
            raise ProviderResponseError("AI model response must be a JSON object")
        analysis_result = payload.get("analysis_result")
        questions = payload.get("questions", [])
        required_fields = {
            "module", "summary", "business_rules", "preconditions", "states",
            "numeric_constraints", "exception_cases", "open_questions",
        }
        if (
            set(payload) != {"analysis_result", "questions"}
            or not isinstance(analysis_result, dict)
            or set(analysis_result) != required_fields
            or not isinstance(questions, list)
        ):
            raise ProviderResponseError("AI model response does not match the legacy game-requirement analysis contract")
        for field in ("module", "summary"):
            if not isinstance(analysis_result[field], str) or not analysis_result[field].strip():
                raise ProviderResponseError(f"AI model returned an invalid {field}")
        for field in ("preconditions", "states", "exception_cases", "open_questions"):
            if not isinstance(analysis_result[field], list) or any(
                not isinstance(item, str) or not item.strip() for item in analysis_result[field]
            ):
                raise ProviderResponseError(f"AI model returned an invalid {field}")
        if not isinstance(analysis_result["business_rules"], list):
            raise ProviderResponseError("AI model returned invalid business_rules")
        for rule in analysis_result["business_rules"]:
            if (
                not isinstance(rule, dict)
                or set(rule) != {"rule_id", "rule_text", "source_text", "status"}
                or not all(isinstance(rule[key], str) and rule[key].strip()
                           for key in ("rule_id", "rule_text", "source_text"))
                or rule["status"] not in {"confirmed", "needs_confirmation"}
            ):
                raise ProviderResponseError("AI model returned an invalid business rule")
        if not isinstance(analysis_result["numeric_constraints"], list):
            raise ProviderResponseError("AI model returned invalid numeric_constraints")
        for constraint in analysis_result["numeric_constraints"]:
            if (
                not isinstance(constraint, dict)
                or set(constraint) != {"name", "value", "unit", "description"}
                or not isinstance(constraint["name"], str)
                or not isinstance(constraint["unit"], str)
                or not isinstance(constraint["description"], str)
                or isinstance(constraint["value"], bool)
                or not isinstance(constraint["value"], (str, int, float))
            ):
                raise ProviderResponseError("AI model returned an invalid numeric constraint")
        normalized_questions: list[dict[str, str]] = []
        for question in questions:
            if not isinstance(question, dict):
                raise ProviderResponseError("AI model returned an invalid clarification question")
            question_text = question.get("question_text")
            if not isinstance(question_text, str) or not question_text.strip():
                raise ProviderResponseError("AI model returned a question without question_text")
            item = {"question_text": question_text.strip()}
            question_key = question.get("question_key")
            source_text = question.get("source_text")
            if isinstance(question_key, str) and question_key.strip():
                item["question_key"] = question_key.strip()
            if isinstance(source_text, str):
                item["source_text"] = source_text
            normalized_questions.append(item)
        open_questions = analysis_result["open_questions"]
        if [item["question_text"] for item in normalized_questions] != open_questions:
            raise ProviderResponseError("questions must match analysis_result.open_questions exactly")
        return {
            "analysis_result": analysis_result,
            "questions": normalized_questions,
            "usage": completion.usage,
            "provider_request_id": completion.request_id,
            "finish_reason": completion.finish_reason,
        }

    async def execute(
        self,
        *,
        organization_id: UUID,
        execution_snapshot: dict[str, object],
    ) -> dict[str, object]:
        prompt_text = execution_snapshot.get("prompt_text")
        requirement_text = execution_snapshot.get("requirement_text")
        if not isinstance(prompt_text, str) or not isinstance(requirement_text, str):
            raise ProviderExecutionError(
                "AI_EXECUTION_SNAPSHOT_INVALID",
                "Task prompt or requirement content is missing",
                retryable=False,
            )
        rendered_prompt = self._render_prompt(prompt_text, requirement_text)
        messages: list[dict[str, object]] = [
            {
                "role": "system",
                "content": (
                    self.SYSTEM_PROMPT
                ),
            },
            {"role": "user", "content": rendered_prompt},
        ]
        async with self.session_factory() as session:
            completion = await AIModelExecutionService(
                session, self.secret_store, self.registry
            ).complete_snapshot(
                organization_id=organization_id,
                execution_snapshot=execution_snapshot,
                messages=messages,
            )
        return self._parse_completion(completion)


class TaskResultWriter(Protocol):
    async def apply(
        self,
        session: AsyncSession,
        task: AITask,
        *,
        outcome: str,
        result: dict[str, object] | None,
    ) -> None: ...


class RequirementAnalysisResultWriter:
    """Persists the analysis snapshot and questions in the same transaction as task finish."""

    async def apply(
        self,
        session: AsyncSession,
        task: AITask,
        *,
        outcome: str,
        result: dict[str, object] | None,
    ) -> None:
        analysis = await session.scalar(
            select(RequirementAnalysis)
            .where(
                RequirementAnalysis.ai_task_id == task.id,
                RequirementAnalysis.organization_id == task.organization_id,
                RequirementAnalysis.status.in_({"queued", "running"}),
            )
            .with_for_update()
        )
        if analysis is None:
            raise RuntimeError("Queued requirement analysis for task was not found")
        now = datetime.now(UTC)
        if outcome == "succeeded":
            if result is None:
                raise RuntimeError("Successful requirement analysis has no result payload")
            analysis_result = result.get("analysis_result")
            questions = result.get("questions", [])
            if not isinstance(analysis_result, dict) or not isinstance(questions, list):
                raise RuntimeError("Requirement analysis result payload is invalid")
            seen_keys: set[str] = set()
            normalized: list[tuple[int, str, str, str | None]] = []
            for index, question in enumerate(questions, start=1):
                if not isinstance(question, dict):
                    raise RuntimeError("Requirement analysis question payload is invalid")
                question_text = question.get("question_text")
                if not isinstance(question_text, str) or not question_text.strip():
                    raise RuntimeError("Requirement analysis question text is missing")
                key = question.get("question_key")
                if not isinstance(key, str) or not key.strip():
                    key = f"Q-{index:03d}"
                if key in seen_keys:
                    raise RuntimeError("Requirement analysis question keys are not unique")
                seen_keys.add(key)
                source_text = question.get("source_text")
                normalized.append(
                    (
                        index,
                        key,
                        question_text.strip(),
                        source_text if isinstance(source_text, str) else None,
                    )
                )
            encoded = json.dumps(
                analysis_result, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            analysis.analysis_result = analysis_result
            analysis.analysis_sha256 = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
            analysis.status = "succeeded"
            analysis.finished_at = now
            for index, key, question_text, source_text in normalized:
                session.add(
                    RequirementQuestion(
                        organization_id=analysis.organization_id,
                        project_id=analysis.project_id,
                        analysis_id=analysis.id,
                        question_no=index,
                        question_key=key,
                        question_text=question_text,
                        source_text=source_text,
                        question_fingerprint=hashlib.sha256(
                            question_text.encode("utf-8")
                        ).hexdigest(),
                    )
                )
        elif outcome == "failed":
            analysis.status = "failed"
            analysis.finished_at = now
        elif outcome == "cancelled":
            analysis.status = "cancelled"
            analysis.finished_at = now
