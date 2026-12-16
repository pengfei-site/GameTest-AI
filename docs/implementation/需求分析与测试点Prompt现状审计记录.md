> **后续决策更新（2026-12-14）**：本审计第 5～8 节关于新增独立“策划设计分析”角色、任务类型及其位于测试点分析之前的建议，属于当时的候选方案，已被后续业务决策取代。当前基线已进一步收敛：Requirement Analysis 1.0 不增加策划目的/意图分析、玩家分层或玩家收益比较；仅保留基于需求证据的 design_risks。此前“并入需求分析”的策划意图分析建议也已被取代。完整业务职责以 [Requirement Analysis 1.0 业务流程与领域规格](../requirements/Requirement-Analysis-1.0-业务流程与领域规格.md) 为准。本文其余关于现有代码能力、执行链路和未完成工程事项的审计事实仍需结合审计基线理解，不因本补充自动改变代码状态。

# 需求分析与测试点 Prompt 现状审计记录

- 审计日期：2026-12-14
- 审计分支：`refactor/v2.0.0-architecture`
- 审计基线 HEAD：`f4d9ba90fc980433392f0c2cc126b4ff874df663`
- 审计范围：需求分析 V1/V2 Prompt、Schema、任务执行与启用状态；G6 TestPoint Prompt 配置、执行器与确定性校验；相关 ADR 和实施记录。
- 审计性质：只读代码与文档审计；本记录不启用 V2、不注册 Prompt Version、不修改业务执行行为。

## 1. 结论摘要

1. 需求分析 V2 已有正式候选 Prompt、变量契约、Draft 2020-12 JSON Schema、Pydantic 严格模型、原文证据校验，以及 Worker / ResultWriter / API / 前端的数据保真实现。
2. V2 仍是候选能力：`analysis_schema_version=1.0` 仍是默认版本；V2 的数据库 Prompt Version 尚未注册或激活。G1、G2、G3 已完成，G4 真实 Provider 调用和 V1/V2 同样本质量对比仍未完成。
3. 当前主线的 TestPoint 生成已接入 PromptTemplate / PromptVersion，但 Prompt 正文来自数据库配置；System Prompt 仍在 Executor 中硬编码。它是“测试点生成”执行能力，不等于已经建立完整的“测试点分析”角色规格。
4. 当前链路是“需求分析与澄清 → TestPoint 生成”，尚无独立的“策划设计分析”业务类型、Prompt、Schema、数据模型或任务执行阶段。
5. 因此，不能直接把新的策划设计分析 Prompt 塞进现有 TestPoint Prompt。应先明确角色职责、输入证据、输出合同和人工决策边界，再决定任务模型与流水线改造。

## 2. 需求分析 V2：已实现内容

### 2.1 Prompt 正式资产

权威代码位于 `backend/app/requirements/prompt_v2.py`：

- System Prompt：`SYSTEM_PROMPT_V2`，版本 `2`。
- User Prompt：`USER_PROMPT_TEMPLATE_V2`，仅使用 `requirement` 一个变量。
- 变量 Schema：`PROMPT_VARIABLES_SCHEMA_V2`，禁止额外变量。
- 输出 Schema：由 `RequirementAnalysisV2Payload` 导出，并声明 JSON Schema Draft 2020-12。
- Schema 版本：`2.0`。

Prompt 的核心职责是把原始策划需求转换为可追溯的结构化需求模型。原始需求是业务事实来源；明确事实、待确认事项和分析警告分开表达；每条业务事实必须带可在原文中定位的 `source_text`。它不负责评估高投入玩家与普通玩家之间的养成收益，也不负责生成测试点。

### 2.2 Schema 与运行校验

权威实现位于：

- `backend/app/requirements/analysis_schema_v2.py`
- `backend/app/requirements/schemas/requirement-analysis-v2.schema.json`

已实现：

- Pydantic 严格类型与禁止额外字段。
- 对象编号格式、集合内编号唯一性。
- Question 对业务规则的引用检查。
- Analysis Warning 对本次输出对象的引用检查。
- Numeric Range 与 operator/value 的组合校验。
- confirmed Exception 的触发条件和预期行为完整性。
- 所有业务事实 `source_text` 必须存在于原始需求文本（仅归一化空白）。

### 2.3 执行链路与版本门禁

`RequirementService` 按 `analysis_schema_version` 区分 V1 与 V2：

- `1.0`：继续现有 V1 解析路径。
- `2.0`：要求 Prompt Version 的 User Prompt 文本、变量 Schema 和输出 JSON Schema 与 V2 契约完全匹配；不匹配时拒绝创建任务。
- V2 System Prompt 正文和版本号会冻结到 AITask `execution_snapshot`；Worker 使用任务快照，不回读可变代码配置。
- ResultWriter 再次校验 V2 结构与原文证据，避免仅依赖模型自觉遵守 Prompt。

这条路径已经有 G3 集成验收，但不能据此推导 V2 已成为默认生产版本。

## 3. 需求分析 V2：当前启用状态

| 项目 | 当前状态 |
|---|---|
| V1 Schema | `1.0`，当前默认 |
| V2 Schema | `2.0`，候选 |
| V2 Prompt 代码常量 | 已存在 |
| V2 Pydantic / JSON Schema | 已实现 |
| V2 Executor / ResultWriter 集成 | G3 已通过 |
| Question 元数据持久化与 API 读取 | 已实现 |
| 数据库 V2 Prompt Version | 尚未注册 / 激活 |
| 真实 Provider 样本调用 | 尚未执行 |
| V1 / V2 同样本质量对比 | 未完成 |
| V2 发布启用授权 | 未取得 |

PR #11 已于 2026-12-10 合并到 `refactor/v2.0.0-architecture`，Merge Commit 为 `47cfd5b3d2094e2f1e78f6a4863c356c41d5085d`。PR 合并交付的是候选实现，不代表 G4 完成或 V2 获得启用授权。

G4 真实样本评测入口为 `backend/scripts/run_requirement_analysis_g4_sample.py`。它通过用户已有模型配置调用真实 Provider，要求显式 `--confirm-send`，结果写入用户指定的本地文件；它不会创建 AITask、写业务分析记录、注册 Prompt Version 或修改默认 V1 配置。真实策划原文、历史 V1 JSON 和完整模型输出不得提交到公开仓库。

## 4. 当前 TestPoint Prompt 与执行实现

### 4.1 Prompt 配置方式

`TestPointGenerationService._execution_configuration` 按以下条件查找数据库 Prompt：

- `PromptTemplate.business_type = test_point_generation`。
- `PromptTemplate.code = generation_profile`。
- `PromptTemplate.is_enabled = true`。
- 在组织模板与系统模板范围内选择匹配项，并取最高版本号。

创建批次时，将 Prompt Template、Prompt Version、模板正文、变量 Schema、输出 Schema、Provider / Model 配置及有效需求上下文一起冻结到 AITask `execution_snapshot`。

### 4.2 Executor 与 Validator

- User Prompt 正文来自数据库 Prompt Version 的 `template_text`，按冻结的 Effective Requirement Context 渲染变量。
- System Prompt 当前硬编码在 `backend/app/test_points/execution.py`，不是 PromptVersion 的独立字段。
- Executor 解析 JSON 后先检查 `module` 与 `points` 的基本形状，再调用 `TestPointContentValidator`。
- Validator 校验必需字段、category / priority 枚举、point_id 唯一性、requirement_id 是否存在、source_rule 是否与来源规则一致，并对疑似重复项给出 warning / parameterization candidate。
- 当前 Validator 的主要追溯依据是 `business_rules`；它不是策划设计风险评估器，也不比较不同玩家群体的配置与收益。

从当前执行代码看，Prompt Version 的 `output_schema` 会被纳入快照，但 TestPoint Executor 没有像需求分析 V2 那样执行完整 Pydantic / JSON Schema 合同校验；运行时主要依赖基本结构检查与确定性 Validator。这是后续完善 TestPoint Prompt / Schema 合同时需要单独处理的差异。

### 4.3 缺失的策划设计分析能力

当前仓库未发现独立的：

- `design_analysis` Prompt business type / generation profile。
- 策划设计分析 System / User Prompt 版本化资产。
- 策划设计分析 JSON Schema / Pydantic 模型。
- 设计分析任务、结果版本、API 或人工审核状态。
- 高投入玩家与普通玩家的配置差异、养成收益差异及触发场景分析合同。

AI 平台 PromptTemplate 当前允许的 business_type 为 `requirement_analysis`、`test_point_generation`、`test_case_generation`、`validation`；新增角色若需要独立任务类型，必须评估 DB Check Constraint、API Schema、Worker Executor / ResultWriter Router 和审计快照的完整改造范围。

## 5. 角色边界与处理顺序建议

建议将业务链路明确为：

1. **需求分析**：回答“策划原文明确规定了什么、哪些内容尚未明确”。输出事实、规则、数值、状态、异常、问题和证据。
2. **策划设计分析（新增）**：回答“不同玩家群体在给定配置下获得怎样的养成收益；哪些配置偏差会在什么条件下形成体验预期落差和设计风险”。输出对比、触发场景、影响点、证据、风险和待策划确认事项；不擅自判定策划设计错误，不修改原始需求事实。
3. **测试点分析 / 生成（现有 G6 能力需升级）**：回答“哪些可验证测试目标能够覆盖已确认需求规则，以及经策划确认或明确要求验证的风险场景”。测试点必须保留来源规则或风险场景追溯关系；不能把设计风险自动提升为需求事实。
4. **测试用例生成与审查**：按单个测试点形成可执行、可验证用例，再进行独立质量审查。

策划设计分析必须位于测试点分析之前。测试点分析不能替代策划设计分析，也不能先生成测试点再让策划设计分析反向解释测试点。

## 6. 策划设计分析的输入边界

建议至少包括：

- 指定版本的原始策划文档与需求分析快照。
- 已确认的澄清结果及事件版本。
- 高投入玩家、普通玩家等群体的定义与分层口径。
- 对应群体的养成配置、资源投入、成长曲线、收益规则和关键参数。
- 玩家预期或设计目标的来源（若未提供，必须标记未知）。
- 数据来源、版本、时间范围、单位、统计口径和计算方法。

若没有群体定义或可比较配置数据，角色只能列出缺失数据和需要确认的问题，不得臆造“高投入”阈值、收益比例、玩家预期或数值偏差。

## 7. 策划设计分析的输出边界（待 Schema 设计冻结）

建议输出对象至少覆盖：

- `design_intent`：有来源依据的设计目标与意图。
- `player_cohorts`：输入中明确给出的玩家分层口径。
- `configuration_comparisons`：可追溯配置项、群体值、单位、数据来源及计算口径。
- `divergence_findings`：配置差异及其可复算的数值结果。
- `trigger_scenarios`：具体触发条件、玩家状态、行为、系统反馈和预期落差。
- `impact_assessment`：受影响群体、成长收益、资源效率、体验或公平性影响；缺乏数据时标记未知。
- `design_risks`：风险描述、证据、影响范围、严重度和置信度。
- `questions`：需要策划或数据责任人确认的问题。
- `review_recommendations`：可供策划评估的选项，不替策划作最终设计决定。

上述是领域对象候选，不是已经冻结的 JSON Schema；具体字段、枚举、公式和来源引用格式需在下一阶段依据真实配置样本确定。

## 8. 下一阶段工作顺序

| 顺序 | 工作 | 交付物 / 门禁 |
|---|---|---|
| A | 完成 G4 真实 Provider 调用与 V1/V2 同样本对比 | 私有评测结果、脱敏结论；不自动启用 V2 |
| B | 冻结策划设计分析角色输入、职责和输出对象 | 正式需求规格与示例样本 |
| C | 设计策划设计分析 Prompt / JSON Schema / Pydantic | 版本化 Prompt 与严格 Schema 测试 |
| D | 评估独立任务类型、数据模型、API、Worker / ResultWriter 接入 | ADR 与迁移/API 影响清单 |
| E | 完善 TestPoint Prompt / Schema 与来源追溯 | 测试点分析角色规格和验证器增强方案 |
| F | 用同一真实样本做角色链路验收 | 需求分析 → 策划设计分析 → 测试点分析的端到端质量证据 |

A 与 B～E 可以并行准备；在 G4 完成之前，不得把需求分析 V2 标记为正式启用。新角色的规格设计也不应改变当前 V1 默认执行配置。

## 9. 本次审计未做事项

- 未注册、启用或切换任何 Prompt Version。
- 未修改 Prompt 正文、JSON Schema、数据库迁移或 Worker 执行逻辑。
- 未调用真实 Provider，未发送任何策划原文。
- 未更改 V1 默认版本或 V2 候选状态。


## 10. Requirement Analysis 业务契约身份差距审计（2026-12-15）

审计基线：refactor/v2.0.0-architecture 当前分支。此节记录实际代码差距，不代表实施已完成。

### 10.1 实施前审计确认的现状

本节以下差距已由 2026-12-15 后续实施部分关闭；保留原始审计基线，当前状态见 10.4。

- 初始审计时 RequirementAnalysis ORM 只有 analysis_schema_version；现已通过 0020 migration 增加 nullable analysis_contract_version。
- 初始直接提交路径与 AI 任务路径均未接收业务契约身份；现已在两个 API DTO 和 Service 方法增加可选字段，默认 NULL，不改变 analysis_schema_version 默认值。
- AI 任务现已将 analysis_contract_version（包括 NULL）与 analysis_schema_version 一并冻结到新任务 execution_snapshot。
- 幂等请求哈希显式包含业务契约身份（包括 NULL）；为兼容仍在 24 小时有效期内的旧记录，NULL 请求同时接受旧版哈希进行重放，新记录统一保存新版哈希。
- ResultWriter 现已核对 Analysis/AITask 业务关联、snapshot analysis_id、业务契约版本、Schema 版本、PromptVersion 和 PromptTemplate 归属；Executor 与 ResultWriter 对未知或尚未启用的非空契约 fail closed。
- 当前新正式 Requirement Analysis 1.0 身份可被明确识别，但创建仍返回 422（REQUIREMENT_ANALYSIS_CONTRACT_NOT_ENABLED）；专属 Schema、Validator 和 Prompt 尚未完成，因此没有开放真实执行。
- 历史 NULL + Schema 1.0 / 2.0 路径继续兼容；历史数据与既有 AITask 快照未回填或改写。

### 10.2 已冻结的目标兼容规则

目标契约矩阵及身份约束以 [ADR-022 D07/D08](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md) 和本目录的 Requirement Analysis 1.0 业务规格第 10 节为准：

- NULL + Schema 1.0：历史/Legacy 宽松结构。
- NULL + Schema 2.0：历史 V2 结构。
- requirement-analysis-1.0 + Schema 1.0：新正式业务契约。
- 其他组合拒绝；未知非空契约不得降级。
- 新增 nullable 持久化字段，不回填历史数据。
- 直接创建路径在 Analysis 持久化契约身份；AI 任务同时冻结到 AITask 快照。
- 幂等哈希包含业务契约身份；ResultWriter 校验 Analysis、AITask、快照及 Prompt 来源链。

### 10.3 后续实施切片与验收门禁

| 顺序 | 实施范围 | 必须验证 |
|---|---|---|
| 1 | **已完成（2026-12-15）**：Alembic nullable 字段、ORM 与模型测试 | 历史行保持 NULL，无默认值、无回填；Backend CI 与 PostgreSQL 迁移矩阵通过 |
| 2 | 两个 API DTO、Service 创建路径 | 直接创建和 AI 任务均正确保存契约身份；非法组合拒绝 |
| 3 | AITask 快照与幂等哈希 | 快照冻结契约身份；跨契约复用幂等键返回冲突 |
| 4 | Executor / ResultWriter | 按契约和 Schema 双重分流；身份不一致拒绝写回 |
| 5 | PostgreSQL 集成测试 | Legacy 1.0、历史 V2 2.0、新正式 1.0 隔离；历史快照不变 |
| 6 | API / OpenAPI / 前端 | 新字段读写明确，旧记录 NULL 可兼容展示 |
| 7 | 文档与验收 | 更新实施记录、架构数据字典及 API 契约；CI 与迁移验证通过 |

**实施状态更新（2026-12-15）**：切片 1 已在 `refactor/v2.0.0-architecture` 完成。新增 `backend/alembic/versions/0020_requirement_analysis_contract_version.py`（revision `0020_analysis_contract_version`），并在 `RequirementAnalysis` ORM 增加 nullable `String(80)` 字段。迁移无默认值、无历史回填；真实 PostgreSQL 测试确认既有 Analysis 行仍为 NULL，降级可移除该列。

验收证据：
- [Backend CI](https://github.com/pengfei-site/GameTest-AI/actions/runs/49345333895)：通过，包含 Alembic upgrade/check、0020 PostgreSQL 升级/降级验收、267 项测试及 DB-14 非空迁移矩阵。
- [Staging Compose Validation](https://github.com/pengfei-site/GameTest-AI/actions/runs/49345333783)：通过。
- [PostgreSQL 16.16 E2E Role Isolation Drill](https://github.com/pengfei-site/GameTest-AI/actions/runs/49345996113)：通过，包含 Migrator / Owner 迁移及角色回滚验证。
- [Shell Script Line Endings](https://github.com/pengfei-site/GameTest-AI/actions/runs/49345996120)：通过。

本段记录的是切片 1 完成时的历史状态；后续切片 2 的部分接入见 10.4。专属 Schema / Validator / Prompt、完整端到端隔离验收和前端适配仍未完成。未注册或启用新 Prompt、未切换默认版本、未调用真实 Provider。

本审计轮次不调用真实 Provider。后续每个实施切片仍须先检查分支与工作区状态，再实施并执行对应测试。


### 10.4 实施切片 2：契约身份接入与执行门禁（2026-12-15）

已在 `refactor/v2.0.0-architecture` 实施：

- `AnalysisCreateRequest` 与 `AnalysisTaskCreateRequest` 增加可选 `analysis_contract_version`；默认 NULL，既有 `analysis_schema_version="1.0"` 默认值保持不变。
- `RequirementService.create_analysis()` 与 `create_analysis_task()` 接收并持久化契约身份。直接提交结果写入 Analysis；异步任务同时写入 Analysis 和 AITask.execution_snapshot。
- 新任务快照冻结 `analysis_contract_version` 和 `analysis_schema_version`。NULL 身份继续代表历史兼容路径，不自动升级。
- 幂等哈希显式包含契约身份（包括 NULL）；NULL Legacy 请求同时接受旧版哈希重放，以兼容部署前仍在有效期内的幂等记录。
- Executor 在调用 Provider 前校验契约/Schema 组合并拒绝未启用的非空契约；ResultWriter 校验 Analysis、AITask、快照和 Prompt 来源链身份，不允许静默降级到 Legacy。
- API Analysis 响应增加 `analysis_contract_version` 字段。
- 新增契约身份矩阵、DTO 默认值和新正式契约 fail-closed 测试；更新 V2 ResultWriter 单元测试与 PostgreSQL 集成断言。

**当前门禁：** `requirement-analysis-1.0` + Schema `1.0` 是唯一认可的新正式身份组合，但暂不允许创建或执行。其专属 JSON Schema、Pydantic Validator、Prompt 和端到端隔离验收完成前，服务端返回 422。未切换默认值、未注册/启用 Prompt、未调用真实 Provider。

本切片尚待 CI 验收；CI 通过前不视为交付完成。


## 11. Requirement Analysis 1.0 Schema 范围收敛与一致性审查（2026-12-15）

本节记录 2026-12-15 已确认的业务设计决定。它更新本审计早期第 5～8 节中的策划设计分析候选建议；那些建议仅保留为历史审计记录，不再作为新正式 Requirement Analysis 1.0 的实施要求。

### 11.1 新正式 1.0 范围

- 顶层为 `schema_version`、`analysis_result`、`questions`。
- `analysis_result` 包含 `module`、`summary`，以及 `business_rules`、`preconditions`、`states`、`state_transitions`、`numeric_constraints`、`exception_cases`、`non_functional_requirements`、`design_risks`、`analysis_warnings` 九类数组。
- 不包含 `design_intents`、`target_players`、`player_value_analysis`；不进行策划目的/意图分析、玩家分层或玩家收益比较。
- `design_risks` 仅识别有需求证据支持的潜在风险；风险等级包含 `undetermined`，不得将证据不足自动判为 low。
- Evidence、Numeric Constraints、Conditions、Questions、Warnings、related_refs、ID 唯一性和 Schema / Python Validator 职责边界，详见 [Requirement Analysis 1.0 业务流程与领域规格](../requirements/Requirement-Analysis-1.0-业务流程与领域规格.md) 与 [ADR-022 D09](../decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)。

### 11.2 历史 V2 不做同步删改

当前 `analysis_schema_v2.py`、`requirement-analysis-v2.schema.json` 和 `prompt_v2.py` 仍保留历史 V2 的 `design_intents` 及旧引用结构。这是历史契约的一部分，不代表新正式 1.0 仍需支持策划意图分析。不得为了新 1.0 的范围收敛而修改历史 V2 Schema、Prompt、执行路径或历史数据。

### 11.3 实施状态与门禁

- 新正式 Requirement Analysis 1.0 专属 Schema、Pydantic Validator、Prompt 尚未实现；创建和执行继续 fail closed。
- `analysis_contract_version` 数据库字段、DTO / Service、AITask 快照、幂等哈希、Executor / ResultWriter 身份门禁已接入。
- 2026-12-15 对应 Backend CI、Staging Compose Validation、PostgreSQL 16.16 E2E Role Isolation Drill 和 Shell Script Line Endings 均已通过。历史 D08 记录中“CI 尚待执行”的描述仅代表当时状态，以本更新为准。
- 未切换默认版本、未注册或启用新正式 Prompt、未调用真实 Provider。
- 下一阶段应先完成九类业务对象专属字段与跨对象约束的最终规格核对，再实现新 1.0 专属 Schema / Validator / Prompt，并分别验收 Legacy 1.0、历史 V2 2.0 和新正式 1.0 的隔离行为。


## 12. Requirement Analysis 1.0 Prompt V3 与当前验收状态（2026-12-16）

本节为当前状态更新；若与早期审计章节中的阶段性描述冲突，以本节及正式设计文件 [Requirement Analysis 1.0 Prompt 设计与变量契约](../requirements/Requirement-Analysis-1.0-Prompt设计与变量契约.md) 为准。早期章节保留为历史审计记录，不追溯改写当时结论。

### 12.1 当前 Prompt 资产

- 正式 Requirement Analysis 1.0 Prompt 已实现，权威代码为 `backend/app/requirements/prompt_v1.py`。
- Prompt 合同标识为 `requirement-analysis-prompt-1.0`，Schema 版本为 `1.0`。
- System Prompt 版本为 `3`；User Prompt 版本仍为 `1`。
- V3 强化 Evidence 首次定义与全局复用约束，并增加 ConditionItem 合法 / 非法结构示例；没有改变冻结 Schema、54 项业务规则、User Prompt 变量契约或业务流程。
- 数据库已有正式 PromptTemplate：`b7e47fcd-41c7-4476-95f7-bb71402acab8`；其 PromptVersion 为 `5f256328-07b4-4102-bc8f-119d877157ca`，当前已知 `version_no=1`。该 PromptVersion 保存 User Prompt 正文、Variables Schema 和 Output Schema；System Prompt 正文及版本由代码和任务快照管理。
- 因 User Prompt V1、变量 Schema 和 Output Schema 未因 System Prompt V3 优化而改变，本轮不重复创建数据库 PromptVersion，不修改数据库注册记录。

### 12.2 当前自动化验收状态

- Backend CI：通过。
- 本地专项回归：48 passed。
- 专项范围包括 Prompt、Prompt Contract、Contract Identity、G4 Fixture、G4 Runner 和 Provider Adapter。
- 以上仅证明代码和专项测试通过，不代表真实 Provider 输出通过。

### 12.3 G4 真实样本与正式 Gate

- G4-SAMPLE-001 已完成五次真实 Provider 实验；第五次输出以 `finish_reason=length` 结束，JSON 被截断，未通过解析和验证，并暴露 Evidence 对象复用不一致及 ConditionItem 结构违规。
- 第六次 Provider 调用尚未取得用户明确授权，不得自动执行。
- `REQUIREMENT_ANALYSIS_CONTRACT_ENABLED` 仍为 `False`。正式 Requirement Analysis 1.0 创建与执行门禁继续关闭；不得因 CI 或本地专项回归通过而启用正式业务路径。
- 后续需在用户明确授权后开展下一次真实 Provider 实验，并以 Schema、Business Validator、输入 Evidence 来源校验及样本回归结果作为质量判定依据。

本节只更新 Prompt 资产和验收状态，不修改冻结业务规则、Schema、Validator、数据库记录、默认版本或正式 Gate。
