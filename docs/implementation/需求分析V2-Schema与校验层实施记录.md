# 需求分析 V2 Schema 与 Prompt 校验层实施记录

- 状态：代码与文档已提交；等待 Backend CI 验证
- 工作分支：`feature/requirement-analysis-v2-contract`
- 基线分支：`refactor/v2.0.0-architecture`
- Schema 版本：`2.0`
- 设计文档：[需求分析 Prompt V1 → V2 字段迁移与 Schema 契约](../requirements/需求分析Prompt-V1到V2迁移与Schema契约.md)
- 架构决策：[ADR-022：需求分析 Prompt V1 → V2 契约、兼容与启用策略](../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md)
- Prompt 文档：[需求分析 Prompt V2 正式文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)

## 文档职责与决策依据

本文件记录实现范围、文件清单、验证证据和未完成事项；架构级兼容策略、Question 元数据保真要求及 V2 启用门禁以 [ADR-022](../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md) 为准。字段和 Prompt 细节分别由 requirements 下两份规格维护，避免在实施记录中复制规格正文。

## 本次交付

- [x] V1 → V2 字段迁移对照表。
- [x] V2 Pydantic 严格模型。
- [x] 顶层问题集合与现有 PR-04 数据边界对齐。
- [x] 数值范围与 operator 一致性校验。
- [x] 编号唯一性、问题规则引用、警告对象引用校验。
- [x] 原文证据片段校验器。
- [x] Draft 2020-12 JSON Schema。
- [x] Schema / Pydantic 结构一致性测试。
- [x] 负向测试覆盖非法字段、引用、范围和虚构证据。
- [x] 编写 V2 System Prompt / User Prompt 常量及变量契约（未启用）。
- [x] 增加 Prompt 文本和输出 Schema 一致性测试。

## 变更文件

- `backend/app/requirements/analysis_schema_v2.py`
- `backend/app/requirements/schemas/requirement-analysis-v2.schema.json`
- `backend/tests/test_requirement_analysis_v2_schema.py`
- `backend/app/requirements/prompt_v2.py`
- `backend/tests/test_requirement_analysis_v2_prompt.py`
- `docs/requirements/需求分析Prompt-V1到V2迁移与Schema契约.md`
- `docs/requirements/需求分析Prompt-V2文本与变量契约.md`
- `docs/implementation/需求分析V2-Schema与校验层实施记录.md`

## 关键实现说明

1. 只新增独立 V2 契约和 Prompt 模块，不修改 V1 文件。
2. 不修改当前 RequirementAnalysisTaskExecutor、RequirementAnalysisResultWriter、数据库 Prompt 记录或现有 API。
3. `analysis_result` 和 `questions` 保持当前后端外层响应结构。
4. V2 问题对象新增的分类、关联、影响和建议字段尚未接入数据库持久化；后续集成必须升级 ResultWriter 和问题元数据存储，不得丢弃。
5. 证据校验只做归一化空白后的原文子串检查，不以语义相似度替代证据。
6. JSON Schema 由 Pydantic 生成，再补充 range/operator 条件；上下界大小关系由 Pydantic 业务校验。
7. JSON Schema 与 Pydantic 测试比较字段集合、必需字段及关键条件，不做完整文本字节比较，以避免 Pydantic 锁定版本变更造成无关的标题/元数据差异。
8. V2 Prompt 常量和变量契约已经编写，但没有接入现有 Executor，也没有创建或启用数据库 Prompt Version。

## 验证记录

- Pydantic 模型规则已在隔离 Python 环境执行核心场景验证：有效 payload、额外字段、必需集合、重复编号、无效引用、数值范围、异常确认状态和虚构证据。
- JSON Schema Draft 2020-12 结构检查及有效 payload 验证通过（隔离 Python 环境）。
- 已增加 12 个 Schema / Pydantic 契约测试和 4 个 Prompt 资产测试；尚未在仓库 Backend CI 中执行。
- GitHub Shell Script Line Endings：通过，Run <https://github.com/pengfei-site/GameTest-AI/actions/runs/48465886069>。
- Backend CI：本次未触发。仓库 Backend CI 的 push 触发分支限定为 `refactor/v2.0.0-architecture`，pull_request 触发要求目标分支为该主线；本次按项目约定只提交工作分支，未擅自创建 PR。
- Ruff format、Ruff、Mypy、完整 pytest：尚未获得仓库 CI 结果，不标记为通过。

## Prompt V2 资产说明

V2 Prompt 文本和变量 Schema 已形成代码资产，但未接入现有 Executor，也未创建或启用数据库 Prompt Version。

Legacy V1 的 `legacy-v1/tests/test_requirement_schema.py` 仅包含 Schema 示例数据，没有完整原始需求文本，不能作为质量对比样本。真实 V1/V2 对比必须等待取得保留原文的真实需求样本，不得根据 V1 输出反向编造原始需求。

## 未完成范围

- Executor 与 ResultWriter V2 集成。
- RequirementQuestion 元数据持久化与 API 输出升级。
- 真实需求样本集建设和 V1/V2 同样本对比。
- 真实模型验收。
- 数据库 Prompt Version 注册和启用。

## 后续实施：Executor、ResultWriter 与 Question 元数据保真

本次在既有 V2 Schema 候选资产基础上，完成第一段运行链路改造：

- RequirementAnalysisTaskExecutor 根据冻结执行快照中的 analysis_schema_version 分流；1.0 保持既有 V1 解析行为，2.0 使用 V2 System Prompt、Pydantic 严格校验和原文证据校验。未知版本拒绝执行。
- V2 的 question_id 映射到现有业务主键字段 question_key，同时保留 question_type、related_rule_ids、source_text、impact、suggested_resolution。
- ResultWriter 在持久化边界再次校验 V2 Schema 版本、问题结构和原文证据；并将全部问题元数据写入 requirement_questions。
- 新增 Alembic 0017_requirement_question_v2，扩展问题元数据列；既有记录通过 nullable 字段和空数组默认值保持兼容。
- RequirementService 与 Requirements API 已扩展问题元数据读写；异步任务创建在 V2 下要求 Prompt 文本、变量契约和输出 JSON Schema 与 V2 候选契约完全一致，防止错误 Prompt 与 Schema 版本组合。
- 新增 Executor V2 映射/证据拒绝测试，并扩展 ResultWriter 集成测试覆盖问题元数据持久化。

### 本阶段边界与验收状态

- V1 默认版本仍为 1.0，现有 V1 Prompt 和执行路径未被替换。
- V2 仅在请求明确指定 analysis_schema_version=2.0 且 Prompt 契约匹配时才允许进入任务创建；当前没有注册或激活新的数据库 Prompt Version。
- 本次代码与测试已提交到功能分支；尚未在项目 Backend CI、完整 pytest、真实 PostgreSQL 迁移环境或真实模型上执行。不能据此认定运行验收通过。
- 前端 Requirement API 类型与需求分析页已支持读取/展示 question_id、question_type、related_rule_ids、impact、source_text、suggested_resolution；新增页面测试覆盖 V2 问题与证据展示。当前仅完成只读展示，澄清事件编辑交互未在本阶段扩展。真实 V1/V2 同原文样本回归仍待提供可追溯的原始策划需求和 V1 输出。
- 关联架构决策：ADR-022（../decisions/ADR-022-需求分析Prompt-V1到V2契约兼容与启用策略.md）。
