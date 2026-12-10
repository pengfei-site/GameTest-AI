# 需求分析 V2 Schema 与校验层实施记录

- 状态：代码与文档已提交；等待 CI 验证
- 工作分支：`feature/requirement-analysis-v2-contract`
- 基线分支：`refactor/v2.0.0-architecture`
- Schema 版本：`2.0`
- 设计文档：[需求分析 Prompt V1 → V2 字段迁移与 Schema 契约](../requirements/需求分析Prompt-V1到V2迁移与Schema契约.md)

## 本次交付

- [x] V1 → V2 字段迁移对照表。
- [x] V2 Pydantic 严格模型。
- [x] 顶层问题集合与现有 PR-04 数据边界对齐。
- [x] 数值范围与 operator 一致性校验。
- [x] 编号唯一性、问题规则引用、警告对象引用校验。
- [x] 原文证据片段校验器。
- [x] Draft 2020-12 JSON Schema。
- [x] Schema / Pydantic 契约一致性测试。
- [x] 负向测试覆盖非法字段、引用、范围和虚构证据。

## 变更文件

- `backend/app/requirements/analysis_schema_v2.py`
- `backend/app/requirements/schemas/requirement-analysis-v2.schema.json`
- `backend/tests/test_requirement_analysis_v2_schema.py`
- `docs/requirements/需求分析Prompt-V1到V2迁移与Schema契约.md`
- `docs/implementation/需求分析V2-Schema与校验层实施记录.md`

## 关键实现说明

1. 只新增独立 V2 契约模块，不修改 V1 文件。
2. 不修改当前 RequirementAnalysisTaskExecutor、RequirementAnalysisResultWriter、Prompt 数据库记录或现有 API。
3. `analysis_result` 和 `questions` 保持当前后端外层响应结构。
4. V2 问题对象新增的分类、关联、影响和建议字段尚未接入数据库持久化；后续集成必须升级 ResultWriter 和问题元数据存储，不得丢弃。
5. 证据校验只做归一化空白后的原文子串检查，不以语义相似度替代证据。
6. JSON Schema 由 Pydantic 生成，再补充 range/operator 条件；上下界大小关系由 Pydantic 业务校验。

## 验证记录

- 本地项目 pytest / Ruff / Mypy：尚未执行。
- GitHub CI：等待本分支提交后触发。
- 只有 CI 全部通过后，才将本记录状态更新为已验收。

## 未完成范围

- V2 System Prompt / User Prompt。
- Executor 与 ResultWriter V2 集成。
- RequirementQuestion 元数据持久化与 API 输出升级。
- 真实模型同样本 V1/V2 对比。
- 数据库 Prompt Version 注册和启用。
