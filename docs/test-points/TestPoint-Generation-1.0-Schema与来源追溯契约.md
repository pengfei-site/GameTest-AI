# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

各对象类型的 ID 字段名称及编号格式已由 Requirement Analysis 1.0 契约明确冻结，实施时必须采用以下显式映射，不得根据前缀自行推断对象类型：

| object_type | 上游 ID 字段 | 正则 |
|---|---|---|
| business_rules | business_rule_id | `^BR[0-9]{3,}# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

 |
| preconditions | precondition_id | `^PRE[0-9]{3,}# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

 |
| states | state_id | `^ST[0-9]{3,}# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

 |
| state_transitions | transition_id | `^TR[0-9]{3,}# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

 |
| numeric_constraints | numeric_constraint_id | `^NUM[0-9]{3,}# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

 |
| exception_cases | exception_case_id | `^EX[0-9]{3,}# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

 |
| non_functional_requirements | nfr_id | `^NFR[0-9]{3,}# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

 |
| design_risks | design_risk_id | `^RSK[0-9]{3,}# TestPoint Generation 1.0 Schema 与来源追溯契约

- 状态：Generation 1.0 数据契约、独立校验器、Executor / ResultWriter 分流、API 读回适配、Prompt 资产与注册契约、System Prompt 任务快照冻结、Profile 隔离及 PostgreSQL HTTP / Worker 全链路集成验收已完成；本地真实 Provider 任务验收尚未执行，真实环境 Prompt 尚未注册或启用
- 版本：1.0
- 日期：2026-12-14
- 适用范围：测试点分析产物、结构校验、需求来源追溯和来源覆盖统计
- 上游契约：[需求分析 Prompt V2 文本与变量契约](../requirements/需求分析Prompt-V2文本与变量契约.md)
- 业务基线：[GameTest-AI 用例生产业务流程与环节定义](../architecture/GameTest-AI用例生产业务流程与环节定义.md)
- 决策记录：[ADR-024](../decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)

## 1. 目标与边界

TestPoint Generation 1.0 回答“哪些内容需要验证、验证目标是什么、依据是什么”，不提前生成测试用例的详细操作步骤。

Generation 1.0 使用独立的 Pydantic 模型、JSON Schema 和 Validator。Legacy 的输入结构、字段和校验路径保持不变，不在同一个模型中混合 Legacy/Generation 1.0 字段。

本契约定义数据结构与校验语义，不代表 Prompt 已注册或启用，也不代表 API、数据库或 Worker 已完成适配。

## 2. 顶层结构

```json
{
  "schema_version": "1.0",
  "modules": [],
  "test_points": [],
  "coverage_summary": {
    "source_coverage": []
  }
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| schema_version | string | 是 | 固定为 `1.0` |
| modules | array | 是 | 1～50 项 |
| test_points | array | 是 | 1～500 项 |
| coverage_summary | object | 是 | 只包含必填的 source_coverage |
| coverage_summary.source_coverage | array | 是 | 与上游来源集合一一对应 |

所有对象均禁止未声明字段（`additionalProperties: false`）。

## 3. 模块 Module

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| module_id | string | 是 | `^MOD[0-9]{3,}$`，批次内唯一 |
| module_name | string | 是 | 1～100 字符 |
| description | string | 是 | 1～500 字符 |

每个测试点的 module_id 必须引用本批次 modules 中已声明的模块。模块不嵌套测试点，采用顶层平铺结构。

## 4. 测试点 TestPoint

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| point_id | string | 是 | `^TP[0-9]{3,}$`，批次内唯一 |
| module_id | string | 是 | 必须引用已声明模块 |
| title | string | 是 | 1～200 字符 |
| objective | string | 是 | 1～1000 字符 |
| source_references | array | 是 | 1～20 项，不得重复 |
| classification_tags | array | 是 | 1～5 项，不得重复 |
| test_dimensions | array | 是 | 1～20 个非空字符串，每项最多 500 字符 |
| preconditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| input_conditions | array | 是 | 0～20 个非空字符串，每项最多 500 字符 |
| expected_behavior | string | 是 | 1～2000 字符 |
| priority | string | 是 | P0、P1、P2、P3 |
| risk_level | string | 否 | low、medium、high、critical |

### 4.1 分类标签

唯一分类字段为 `classification_tags`：

| 枚举 | 含义 |
|---|---|
| functional | 功能规则验证 |
| numerical | 数值关系验证 |
| boundary | 边界条件验证 |
| exception | 异常场景验证 |
| design_risk | 策划设计风险验证 |

每个测试点至少一个标签。确实涉及多个验证维度时允许多标签；不得为了覆盖所有标签而强行生成测试点。

Generation 1.0 不保留旧版 `category` 字段，也不保留 `positive`、`negative`、`state`、`data` 等旧标签。正向/反向场景、状态与数据特征由 `preconditions`、`input_conditions` 等语义字段表达。

### 4.2 场景字段职责

- `test_dimensions`：说明该测试点具体检查哪些维度。
- `preconditions`：说明执行验证前必须成立的条件。
- `input_conditions`：说明触发场景、输入、玩家分层或配置条件。
- `expected_behavior`：说明系统应呈现的可观察业务行为，不写详细操作步骤。

以上三个数组均采用字符串，不在第一版引入额外嵌套对象。

## 5. 来源引用 SourceReference

每条来源引用结构：

```json
{
  "source_type": "business_rule",
  "source_id": "R001"
}
```

首批只允许三种来源：

| source_type | 上游字段 | ID 格式 |
|---|---|---|
| business_rule | analysis_result.business_rules[].rule_id | `^R[0-9]{3,}$` |
| design_intent | analysis_result.design_intents[].intent_id | `^DI[0-9]{3,}$` |
| design_risk | analysis_result.design_risks[].risk_id | `^DR[0-9]{3,}$` |

同一测试点不得重复引用相同的 source_type + source_id 组合。一个测试点可以引用多种来源；一个来源也可以被多个测试点覆盖。

### 5.1 来源真实性校验

JSON Schema 只负责检查对象结构、来源类型和 ID 格式。独立 Generation 1.0 Validator 必须使用本次任务冻结的需求分析上下文，逐项检查 source_id 是否存在于对应数组。

校验上下文可为 Effective Requirement Context 快照或包含 analysis_result 的需求分析快照。不得在验证过程中读取“当前最新”需求分析内容替代本次任务快照。

Validator 必须检查：
1. 三类来源数组均存在且类型正确；允许数组为空。
2. 各来源 ID 非空、格式正确且在所属数组内唯一。
3. 引用的 source_type 与 source_id 必须在对应来源数组中匹配；不得跨类型匹配。
4. 引用不存在时校验失败，不得仅因 ID 格式正确而放行。
5. 来源对象的 status（confirmed / needs_confirmation）不改变其可引用性，但必须保留在上游快照中。

### 5.2 待确认来源的语义

本段为旧来源模型下的历史规则，不适用于新建 TestPoint Generation 1.0 任务。新任务必须先通过第 24.2 节全局准入校验：八类业务对象至少存在一个，且所有对象均为 `confirmed`；任何 `needs_confirmation` 对象都会阻止整个任务创建。因此，新任务不允许引用 `needs_confirmation` 对象。历史任务及其既有来源快照按创建时冻结的契约保留，不因本次规则更新而改写。

## 6. 来源覆盖统计 CoverageSummary

结构：

```json
{
  "source_coverage": [
    {
      "source_type": "business_rule",
      "source_id": "R001",
      "coverage_status": "covered",
      "test_point_ids": ["TP001"],
      "reason": ""
    }
  ]
}
```

| 字段 | 类型 | 必填 | 约束 |
|---|---|---|---|
| source_type | string | 是 | business_rule、design_intent、design_risk |
| source_id | string | 是 | 与来源类型对应的 ID 格式 |
| coverage_status | string | 是 | covered、partially_covered、not_covered、not_applicable |
| test_point_ids | array | 是 | 0～500 个不重复的 point_id |
| reason | string | 是 | 0～1000 字符；按状态执行语义约束 |

状态语义：

| 状态 | test_point_ids | reason |
|---|---|---|
| covered | 至少 1 个 | 可为空 |
| partially_covered | 至少 1 个 | 必须说明尚未覆盖的部分 |
| not_covered | 必须为空 | 必须说明未覆盖原因 |
| not_applicable | 必须为空 | 必须说明不适用原因 |

### 6.1 覆盖交叉校验

Validator 必须将上游实际来源集合、测试点 source_references 和 source_coverage 三者交叉核对：

1. 上游三类来源中的每一个来源，覆盖统计必须恰好出现一次。
2. 覆盖统计不得出现上游不存在的来源。
3. 覆盖记录中的 test_point_ids 必须全部存在于本批次 test_points。
4. 覆盖记录关联的每个测试点必须实际引用该来源。
5. 测试点引用的每个来源必须存在对应覆盖记录。
6. 同一来源的覆盖记录不得重复。
7. covered / partially_covered 至少关联一个测试点；not_covered / not_applicable 不得关联测试点。
8. partially_covered、not_covered、not_applicable 必须提供非空 reason。

覆盖状态是模型对覆盖程度的声明，Validator 负责结构和关联真实性校验；它不能仅凭关联数量证明测试点在业务语义上完整覆盖来源。语义充分性仍需结合测试目标和验证维度检查。

## 7. Validator 责任边界

Generation 1.0 Validator 独立实现，至少包含：

- JSON/Pydantic 结构校验；
- schema_version 校验；
- module_id 与模块集合引用校验；
- module_id、point_id 唯一性校验；
- classification_tags 枚举、非空和去重校验；
- 三类来源的 ID 格式、唯一性和真实存在性校验；
- source_references 去重校验；
- source_coverage 完整性、唯一性和双向关联校验；
- 测试点相似度/重复候选检查（仅产生 warning 或 candidate，不自动删除数据）。

相似度检查基于 Generation 1.0 字段：title、objective、test_dimensions、input_conditions。它属于质量提示，不替代结构和来源校验。

## 8. 版本边界与 Legacy 兼容策略

- 本次重构首次正式定义的测试点生成契约命名为 **TestPoint Generation 1.0**，Schema 标识固定为 `1.0`。
- 旧结构统一称为 **Legacy TestPoint**，其 `module`、`points`、`requirement_id`、`category`、`source_rule` 等字段只用于既有旧执行路径和历史数据兼容。
- Generation 1.0 使用独立模型、JSON Schema、Validator、Executor 与 ResultWriter；不得在同一对象中混入 Legacy 字段。
- 不对历史 Legacy category 做机械枚举替换；不自动迁移历史 JSONB 结果。
- PromptVersion.version_no 是模板修订序号，不等于 Schema 版本。Prompt 文本可多次修订而不改变 Schema 1.0。
- 任务执行必须依据创建时冻结的 Schema 契约标识选择解析、校验和持久化路径，不得根据当前启用 Prompt 或运行时最新配置推断历史任务版本。
- Generation 1.0 完整执行链路通过验收并启用前，不得将其视为已上线能力。

## 9. 实施验收清单

- [x] 独立 Pydantic Generation 1.0 模型与导出 Schema
- [x] 独立 TestPoint Generation 1.0 Validator
- [x] 三类来源引用真实存在性测试
- [x] needs_confirmation 来源保留语义测试
- [x] 来源 ID 伪造、跨类型引用和重复 ID 测试
- [x] 模块引用和批次内 ID 唯一性测试
- [x] 覆盖统计遗漏、多余、重复、错误关联测试
- [x] Legacy 回归测试，确认旧执行路径不变
- [x] 任务输出 Schema 版本冻结与 Legacy 默认识别
- [x] Prompt、任务上下文快照与 Validator 契约一致性测试
- [x] CI 与 Staging 验收通过

## 10. 尚未授权的变更

本契约本身不授权数据库迁移、API 契约修改、Worker 编排修改或 Generation 1.0 Prompt 启用。完成独立模型和 Validator 后，应先审查现有任务上下文快照及 ResultWriter 的接入方式，再决定是否需要更大范围的工程变更。

## 11. 工程实施状态与命名迁移（2026-12-14）

Generation 1.0 的模型、Validator、静态 Schema 与测试文件已统一命名：

- `backend/app/test_points/models_v1.py`：正式 Generation 1.0 Pydantic 模型与 Draft 2020-12 Schema 生成函数。
- `backend/app/test_points/schemas/test-point-v1.schema.json`：正式 Generation 1.0 静态 JSON Schema。
- `backend/app/test_points/validator_v1.py`：正式 Generation 1.0 Validator，使用传入的冻结 `analysis_result` 快照验证三类来源，并核对来源覆盖记录与测试点引用的双向关系。
- `backend/tests/test_test_point_v1_models.py`、`backend/tests/test_test_point_v1_validator.py`：对应模型与 Validator 测试。

此前 `_v2` 仅为开发阶段临时命名，已统一调整；正式 Schema 标识为 `1.0`。该命名调整不代表 Executor、ResultWriter 或 Prompt 已接入。

Validator 当前支持两种上下文包装：直接传入 `analysis_result` 对象，或传入包含 `analysis_result` 字段的快照对象。三个来源数组均必须存在；数组可以为空。Validator 不访问数据库，也不查询最新分析记录。

本次实现仍未接入现有任务执行链路、Prompt 注册、API 或数据库。Legacy Validator 未修改。此前模型与 Validator 实现的 CI 验收已通过；本次仅调整契约文档命名，未触发代码 CI。


## 12. Worker TestPoint 结果路由修复（2026-12-14）

本阶段核对发现：Worker 进程实际注入的是 `TestCaseTaskResultWriterRouter`（位于 `backend/app/test_cases/result_writer.py`）。该 Router 的 `on_claim()` 已将 `test_point_generation` 交给 `TestPointTaskResultWriter`，但 `apply()` 缺少对应分支，导致 TestPoint 任务结束时不会调用其业务结果持久化器。

已修复：
- 在 `TestCaseTaskResultWriterRouter.apply()` 中增加 `test_point_generation` 分支，转发到既有 `TestPointTaskResultWriter.apply()`。
- 保留 `requirement_analysis` 和 `test_case_generation` 的原有分支及处理方式。
- 在 `backend/tests/test_test_case_result_writer.py` 增加 Router 转发测试，验证 TestPoint 的 `on_claim` 与 `apply` 均被路由到 G6 Writer。

本次修复仅恢复现有 Legacy TestPoint 结果持久化路由，不代表 Generation 1.0 Executor、Generation 1.0 ResultWriter 或 Generation 1.0 Prompt 已接入。数据库结构、API 契约和 Prompt 启用状态均未改变。下一阶段仍需设计并实现基于冻结版本契约的 Legacy / Generation 1.0 执行与持久化分流。


## 13. 任务输出 Schema 版本冻结（2026-12-14）

TestPoint 任务创建时，必须在 `AITask.execution_snapshot` 中冻结输出契约标识：

- `output_schema_version: "legacy"`：使用旧版 `module` / `points` 结构。
- `output_schema_version: "1.0"`：使用 TestPoint Generation 1.0 平铺结构。

版本标识从本次任务选中的 `PromptVersion.output_schema` 中解析，而不是从 PromptVersion.version_no 推断：

1. JSON Schema 未声明 `properties.schema_version` 时，标记为 `legacy`。
2. `properties.schema_version.const` 明确为 `"1.0"` 时，标记为 `"1.0"`。
3. `properties.schema_version.enum` 仅包含 `"1.0"` 时，也标记为 `"1.0"`。
4. 显式声明了其他版本、多个不确定枚举值或无效声明时，任务创建失败；不得猜测或静默降级为 Legacy。

`prompt_output_schema` 仍然完整保存 JSON Schema 定义；`output_schema_version` 是独立的契约标识，两者职责不同。输入上下文的 `context_schema_version` 不受影响。

历史任务兼容规则：

- 新建任务直接读取冻结的 `output_schema_version`。
- 早于本次变更创建、缺少该字段的任务，只能根据其自身冻结的 `prompt_output_schema` 判断：没有显式 `schema_version` 声明才归为 Legacy；明确声明 `"1.0"` 才归为 Generation 1.0。
- 历史任务不得查询当前启用 Prompt 或最新 PromptVersion 来决定解析路径。
- 历史任务若存在无法识别的显式版本声明，应作为不支持的任务契约处理，不得自动转换或猜测。

本阶段仅完成任务创建时的版本冻结与版本解析测试。当前 Executor 和 ResultWriter 仍按 Legacy 结构运行；Generation 1.0 Prompt 尚未注册或启用。下一阶段再依据该冻结标识接入 Executor 分流。


## 14. Executor 按冻结输出版本分流（2026-12-14）

`TestPointTaskExecutor` 已按任务快照中的 `output_schema_version` 选择执行契约：

- `legacy`：保留既有 Legacy system prompt、`module` / `points` 响应解析和 Legacy Validator。
- `1.0`：使用 Generation 1.0 system prompt，解析 `schema_version`、`modules`、`test_points`、`coverage_summary)，并调用 `TestPointV1ContentValidator`。
- 未知版本：以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。

对于早于显式版本冻结变更创建的任务，Executor 仅从该任务自身冻结的 `prompt_output_schema` 解析版本；没有版本声明时按 Legacy 处理，明确声明 Generation 1.0 时按 1.0 处理。缺少冻结 Schema 或声明不受支持时拒绝执行，不读取当前 Prompt 配置。

两条路径均使用 `execution_snapshot.context_snapshot` 作为唯一验证上下文，不重新查询 RequirementAnalysis。Executor 仍将模型产物放在结果的 `test_point_collection` 字段中，以保持结果信封结构稳定；该字段在 Generation 1.0 路径中承载 Generation 1.0 payload。

**当前边界：** Generation 1.0 ResultWriter 尚未接入。现有 `TestPointTaskResultWriter` 仍只识别 Legacy `module` / `points`。因此，即使 Executor 已具备 Generation 1.0 生成与校验能力，也不能注册或启用 Generation 1.0 Prompt；必须先完成 ResultWriter 的版本分流和持久化测试。API 与历史 Legacy 结果兼容也需在后续阶段验证。


## 15. ResultWriter 按冻结输出版本分流（2026-12-14）

`TestPointTaskResultWriter` 已按 `AITask.execution_snapshot` 中冻结的 `output_schema_version` 选择持久化路径：

- `legacy`：继续使用既有 `module` / `points` 结构，写入内容仍按原逻辑补充批次模块名称；既有历史任务行为保持不变。
- `1.0`：读取 `schema_version`、`modules`、`test_points` 和 `coverage_summary`；逐条 TestPoint 写入 `test_points` / `test_point_versions` 的 JSONB 内容，保留 Generation 1.0 测试点字段，不注入 Legacy `module` 字段。
- `1.0` 的完整 `test_point_collection`（包括平铺模块定义与来源覆盖统计）同时保存在批次 `result_summary` JSONB 中，避免逐条拆分时丢失批次级信息，供后续 API 读回使用。

持久化前再次检查任务版本、批次标识、上下文哈希、Validator 通过状态、模块引用、测试点 ID 唯一性及 JSONB 可序列化性。未知输出版本、结构不匹配或模块引用错误均拒绝写入；不静默降级为 Legacy。

本阶段没有新增数据库表或迁移。现有 `test_points.current_content`、`test_point_versions.content` 和 `test_point_generation_batches.result_summary` 均为 JSONB，足以保存 Generation 1.0 单点内容和完整批次集合。API 读回兼容性已在第 16 节完成核对。因此本阶段完成后仍不得注册或启用 Generation 1.0 Prompt，直到 Prompt 资产注册、System Prompt 快照和真实任务验收完成。


## 16. API 读回兼容性验收（2026-12-14）

核对现有 API 序列化路径：

- 批次接口的 `_batch()` 将数据库 `result_summary` 原样放入响应，不裁剪其中的 Generation 1.0 `test_point_collection`。
- 测试点详情、批次测试点列表和版本历史接口分别通过 `_point()`、`_version()` 返回 JSONB `content`，不对内容字段做 Legacy 专属重组。
- 因此，Generation 1.0 的批次级 `modules` / `coverage_summary` 与单点级 `source_references` / `classification_tags` / `test_dimensions` 等字段可沿用现有 API 契约读回；无需新增 API DTO、数据库字段或迁移。
- 新增序列化测试覆盖 Generation 1.0 批次集合、单点内容、版本内容，并验证 Legacy 内容仍按原样返回。现有 PostgreSQL API 集成测试继续覆盖 Legacy HTTP 读回及版本编辑流程。

本阶段只验证 API 序列化契约，没有启用 Generation 1.0 Prompt，也没有改变生成 API 的请求结构或业务行为。Prompt 注册与启用仍须等待全链路验收完成。


## 17. TestPoint Generation 1.0 Prompt 资产设计（2026-12-14）

已新增正式 Prompt 资产模块：

- `backend/app/test_points/prompt_v1.py`：包含 System Prompt、User Prompt 模板、变量 Schema、输出 Schema 提供函数和版本元数据。
- `backend/tests/test_test_point_v1_prompt.py`：验证模板变量与 Executor 当前支持变量一致、关键来源语义约束存在、输出 Schema 固定为 Generation 1.0，以及 Prompt 修订版本与 Schema 版本独立。
 
### 17.1 System Prompt 职责

System Prompt 固定以下约束：

1. 仅使用任务冻结的需求分析上下文，不补充未经证实的业务事实。
2. 只允许引用真实存在的 business_rules、design_intents、design_risks。
3. 对 `needs_confirmation` 来源保留待确认语义，不得将推断冒充确认事实。
4. 不得虚构高投入玩家与普通玩家的收益差异、数值或配置。
5. 测试点只描述验证目标、维度、条件和预期行为，不生成详细测试步骤。
6. 按功能模块组织，使用固定五类 classification_tags。
7. 对所有真实来源生成完整、双向一致的 source_coverage。
8. 严格输出 Generation 1.0 Schema，不添加未声明字段。

### 17.2 User Prompt 变量契约

User Prompt 使用以下六个变量，均由现有 Executor 的 `_render_prompt()` 支持：

| 变量 | 来源 | 类型 |
|---|---|---|
| `generation_profile` | 任务快照 | string |
| `batch_id` | 任务快照 | string |
| `analysis_id` | 任务快照 | string |
| `context_sha256` | 任务快照 | string |
| `options` | 任务快照 | JSON 序列化字符串 |
| `requirement_context` | 完整 context_snapshot | JSON 序列化字符串 |

`requirement_context` 包含 `analysis_result`、`business_rules`、`resolved_questions` 以及上下文版本、来源文档和哈希等冻结信息。设计意图和设计风险通过 `analysis_result.design_intents`、`analysis_result.design_risks` 读取，不再另造一份平行上下文。

### 17.3 输出契约

`prompt_output_schema_v1()` 直接返回 TestPoint Generation 1.0 Draft 2020-12 JSON Schema。Schema 的 `schema_version` 固定为 `1.0`；Prompt 版本元数据中的 System Prompt / User Prompt 修订号均为 `1`。Prompt 修订号不替代 Schema 版本号。

### 17.4 当前边界与下一步

本阶段只建立 Prompt 资产和自动化契约测试，尚未完成数据库 Prompt 注册或执行接入：

- 现有 `PromptVersion` 仅保存 `template_text`、`variables_schema`、`output_schema`，没有 System Prompt 字段。
- 当前 TestPoint Executor 的 Generation 1.0 System Prompt 仍是执行代码中的硬编码文本；新增 Prompt 资产模块尚未替换该路径。
- 在本节编写时，任务快照尚未冻结独立 System Prompt；该缺口已在第 18 节完成修复：新建 Generation 1.0 任务会冻结 System Prompt 正文、修订标识及 SHA-256，Executor 从任务快照读取并校验。
- 注册契约校验已在第 19 节完成；独立 Profile 的 PostgreSQL 选择隔离已在第 20、21 节完成。
- 尚未完成的是在独立 Profile 下创建并执行真实 Generation 1.0 任务的端到端验收，因此仍不得启用默认 Profile 或将其视为已上线能力。

本节记录 Prompt 资产最初建立时的边界；后续实施状态以第 18 至 21 节为准。


### 17.5 Prompt 源码格式验收修正（2026-12-14）

首次 Backend CI 在 Ruff 检查阶段发现 Prompt 多行字符串中的若干中文行超过 100 字符，且部分段落误包含字面量 `\\n`。已将长句按语义拆行，并将这些字面量换行为真实 Prompt 段落换行；不改变来源约束、字段要求、覆盖规则或输出协议。

修复提交：`fdb4e64037c9fe89b47359d3ff58137e3a017f87`。该提交的 Backend CI 与 Staging Compose 验收结果待确认。


### 17.6 第二轮 Ruff 行宽修正（2026-12-14）

Backend CI 再次在 Ruff E501 检查中发现 3 行 Prompt 正文超过 100 字符，分别位于 expected_behavior 字段说明、source_coverage 的测试点引用说明，以及测试点重复性检查说明。已按语义拆行，未改变 Prompt 规则含义。

修复提交：`5f62f04cb510871d613c201ab1de4abffadacc2e`。该提交的完整 Backend CI 与 Staging Compose 验收结果待确认。


## 18. System Prompt 任务快照冻结（2026-12-14）

Generation 1.0 新任务创建时，在 `AITask.execution_snapshot` 中冻结以下字段：

- `system_prompt_text`：完整 System Prompt 正文，取自 `prompt_v1.py` 的正式资产。
- `system_prompt_version`：System Prompt 独立修订号，不等同于 PromptVersion.version_no 或 Schema version。
- `system_prompt_sha256`：System Prompt 正文 UTF-8 字节的 SHA-256。

任务创建时仅当冻结的 `output_schema_version` 为 `1.0` 才写入上述字段；Legacy 任务不增加这些字段，也不改变其原有 System Prompt。Executor 对新 Generation 1.0 任务只读取快照中的 System Prompt，并在调用模型前校验 SHA-256，不从当前代码资产覆盖任务内容。

历史兼容规则：三个字段全部缺失时，视为 System Prompt 快照机制引入前创建的 Generation 1.0 任务，继续使用当时 Executor 内嵌的原始短 System Prompt；字段部分缺失、字段类型不合法或哈希不匹配时，以不可重试的 `AI_EXECUTION_SNAPSHOT_INVALID` 拒绝执行。不得用当前正式 Prompt 资产补写或覆盖历史任务快照。

本次仅复用 `AITask.execution_snapshot` JSONB，不新增数据库字段或迁移；不注册或启用 Prompt，不改变 default Profile，也不改变 Legacy 执行路径。


## 19. Prompt 注册契约校验（2026-12-14）

本阶段完成 Prompt 注册入口的只读审计，并补充 TestPoint Generation 1.0 专属契约校验。该校验只约束明确声明 Generation 1.0 输出 Schema 的 TestPoint Prompt；Legacy TestPoint Prompt 和其他业务类型保持既有注册行为。

### 19.1 注册契约检查

新增 `backend/app/test_points/prompt_contract.py`，在 Prompt Template 首次创建和 PromptVersion 后续修订时执行以下检查：

1. User Prompt 模板占位符必须恰好对应 Executor 支持的六个变量：`generation_profile`、`batch_id`、`analysis_id`、`context_sha256`、`options`、`requirement_context`。
2. `variables_schema` 必须与正式 Prompt 资产中的变量 Schema 完全一致，包括 required、properties、类型和 additionalProperties 约束。
3. `output_schema` 必须与 `prompt_output_schema_v1()` 生成的正式 Generation 1.0 Schema 完全一致，避免只声明 schema_version=1.0、实际结构却不匹配。
4. 显式声明的输出版本必须唯一且为 `1.0`；未知或不明确版本拒绝注册，不得降级为 Legacy。
5. Generation 1.0 Profile 的 code 不得使用 `default`，避免影响既有默认执行路径。
6. 内置 System Prompt、User Prompt 及版本元数据必须存在且保持 Generation 1.0 版本关系。

### 19.2 System Prompt 与数据库 PromptVersion 的边界

`PromptVersion` 继续保存 User Prompt 模板、变量 Schema 和输出 Schema，不新增 System Prompt 数据库字段。System Prompt 是代码正式资产，在创建任务时将正文、修订号和 SHA-256 冻结进 `AITask.execution_snapshot`；Executor 只使用任务快照。PromptVersion.version_no 仍然只表示 User Prompt 模板修订序号，不代表 System Prompt 修订号或 Schema 版本。

### 19.3 Profile 安全默认值

Generation 1.0 Prompt 即使通过注册契约校验，首次创建的 PromptTemplate 也默认保持禁用。Legacy Prompt 的既有默认启用行为不变。后续必须在独立、非 `default` 的 generation_profile 下完成真实任务端到端验收，再单独决定是否启用；本阶段没有创建任何数据库 Prompt 配置，也没有启用或修改 default Profile。

### 19.4 测试与当前边界

新增 `backend/tests/test_test_point_prompt_contract.py`，覆盖正式资产通过、默认 Profile 拒绝、模板变量不匹配、变量 Schema 不匹配、输出 Schema 不匹配、非法模板表达式，以及 Legacy/其他业务类型兼容。

本阶段仅修改注册服务的校验逻辑、独立校验模块、自动化测试和本文档；不涉及数据库迁移、Prompt 数据注册、真实任务执行或默认 Profile 变更。CI 结果以本次提交对应的 GitHub Actions 为准。


## 20. TestPoint Generation Profile PostgreSQL 隔离验收（2026-12-14）

新增 PostgreSQL 集成测试，直接通过 `TestPointGenerationService.create_batch()` 触发真实数据库查询，不以 mock 或纯函数测试替代数据库选择逻辑。

### 20.1 已覆盖的选择规则

测试在隔离的测试数据中构造 Legacy 默认 Profile、Generation 1.0 全局 Profile，以及同 code 的组织级 Profile，并验证：

1. 不传 `generation_profile` 时，默认值 `default` 精确选择 Legacy Prompt；任务快照中的 `prompt_code`、`prompt_version_no` 和 `output_schema_version` 与 Legacy 配置一致。
2. 显式传入 `test-point-generation-1` 时选择 Generation 1.0，不会被 `default` Prompt 替代。
3. 同一独立 Profile 同时存在全局与组织级 Prompt 时，组织级 Prompt 优先，即使全局 Prompt 的版本号更大。
4. 同一组织级 Prompt Template 存在多个 PromptVersion 时，选择该模板内 `version_no` 最大的版本。
5. 创建任务后禁用 PromptTemplate，并追加更高版本的 PromptVersion（不修改已有不可变版本）；已创建任务的 `AITask.execution_snapshot` 仍保持创建时冻结的 Prompt 正文、版本号、输出 Schema 版本及 System Prompt 正文/版本/哈希。
6. 请求不存在的 Profile 时返回 422 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且不产生额外 Batch、AITask、OutboxEvent 或 IdempotencyRecord。

### 20.2 验收边界

- 测试 Prompt 记录只在 CI PostgreSQL 测试数据库中构造，不会创建或启用任何真实环境 Prompt。
- 本次没有修改 Profile 查询规则、默认 Profile、数据库 Schema 或迁移。
- 任务快照验证的是创建时配置被复制并持久化；不代表数据库对 `execution_snapshot` JSONB 建立了不可变触发器。
- 本测试验证 Profile 的选择隔离和任务快照冻结，不代表 Generation 1.0 Prompt 已在生产注册或启用。


## 21. Profile 隔离验收修正与 CI 结果（2026-12-14）

第 20 节 PostgreSQL 集成测试已完成修正并通过 CI。测试直接执行真实数据库 Profile 选择逻辑，验证 Legacy 默认 Profile 与 Generation 1.0 独立 Profile 的隔离，以及任务创建时 Prompt 配置快照的冻结行为。

### 21.1 测试修正说明

首次 Backend CI 失败并非 Profile 查询逻辑错误，而是测试代码尝试更新已有 PromptVersion 的 `template_text`。数据库将 PromptVersion 作为不可变版本保护，因此该 UPDATE 被拒绝。

已修正测试：不再修改已存在的 PromptVersion；改为断言已选版本正文保持不变，再追加 `version_no=3` 的新版本。PromptTemplate 可以被禁用，但 PromptVersion 通过新增版本演进。该修正遵守既有不可变版本约束，没有放宽数据库保护规则，也没有修改生产 Profile 选择逻辑。

### 21.2 最终验收结果

针对修正提交 `c3a8932a1d7ab30f14059ec26fbb49389c9f16d6`，GitHub Actions 以下工作流均已完成且结果为 success：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49263106374` | success |
| Shell Script Line Endings | `49263106386` | success |
| Staging Compose Validation | `49263106397` | success |

### 21.3 验收结论与边界

- 默认 `default` Profile 仍选择 Legacy Prompt。
- 显式指定 `test-point-generation-1` 时选择独立 Generation 1.0 Profile；组织级配置优先于全局配置。
- 同一组织级 Prompt Template 存在多个版本时选择最高 `version_no`。
- 任务创建后禁用模板并追加新 PromptVersion，不会改变已创建任务快照中的 Prompt 正文、版本、输出 Schema 和 System Prompt 内容。
- 不存在的 Profile 返回 `TEST_POINT_PROMPT_NOT_CONFIGURED`，且失败创建不产生额外业务记录。
- 测试只在 CI PostgreSQL 测试数据库中构造配置；没有在真实环境注册或启用 Generation 1.0 Prompt，没有修改默认 Profile，也没有改变 Worker 执行行为。

**本阶段结论：Profile 隔离及真实数据库选择逻辑验收通过。** 下一阶段可以进入独立 Profile 下的真实任务端到端验收，但在该验收完成前仍不得启用默认 Profile 或将 Generation 1.0 视为已上线能力。

## 22. Generation 1.0 PostgreSQL HTTP / Worker 全链路集成验收（2026-12-14）

在既有 `backend/tests/test_test_point_api_integration.py` 中扩展完整 Generation 1.0 任务链路验收。该测试使用隔离 PostgreSQL 测试数据库和确定性 OpenAI-compatible Provider Stub；数据库、API、Outbox、Worker Runtime、Executor、Validator、ResultWriter 和 API 读回均执行真实项目代码。Provider Stub 只替代外部模型服务，不替代任务执行或持久化组件。

### 22.1 验收路径

1. 通过真实 HTTP API 注册 Generation 1.0 Prompt，验证新建时 `is_enabled=false`。
2. 通过 Prompt Template 更新 API 显式启用仅用于本次隔离测试的 `test-point-generation-1` Profile；不修改 `default`。
3. 使用独立的 succeeded RequirementAnalysis 测试记录，包含真实格式的 `R001` business rule，以及空的 `design_intents` / `design_risks` 数组。
4. 通过 TestPoint Generation HTTP API 创建任务，检查 `generation_profile`、Prompt Template / Version、`output_schema_version=1.0`、System Prompt 正文/版本/SHA-256 和需求分析上下文快照均已冻结。
5. 将目标 OutboxEvent 派发为 `dispatched`，由真实 `AITaskWorker` claim，并通过 `AITaskRuntime` 执行 `TestPointTaskExecutor`。
6. 检查模型响应经过 Generation 1.0 解析与 `TestPointV1ContentValidator` 校验，任务、批次、Attempt、TaskEvent 均进入成功终态。
7. 检查 `test_points.current_content` 和 `test_point_versions.content` 保留 Generation 1.0 字段且不注入 Legacy `module` 字段；批次 `result_summary.test_point_collection` 完整保留 `modules` 与 `coverage_summary`。
8. 通过 HTTP API 分别读回批次集合、批次测试点列表、测试点详情和版本历史，核对内容与原始 Generation 1.0 Provider 响应一致。
9. 检查 Provider 请求实际收到任务快照冻结的 Generation 1.0 System Prompt。

### 22.2 CI 结果

修正 Provider 请求计数断言后，提交 `f3609dfa8fbbbe35dc1c3add84f54ef8539e0c48` 对应的 GitHub Actions 全部通过：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49266280455` | success |
| Shell Script Line Endings | `49266280567` | success |
| Staging Compose Validation | `49266280485` | success |

首次 Backend CI 失败原因是原集成测试仍断言 Provider 只会收到一次请求；增加 Generation 1.0 任务后，Legacy 与 Generation 1.0 各产生一次请求。已将断言更新为两次，并分别检查两次请求均使用隔离 Provider 凭据。首次运行中新增的 Generation 1.0 全链路断言已执行通过，失败仅发生在其后的旧请求数量断言。

### 22.3 验收结论与边界

**Generation 1.0 的数据库 HTTP 创建、快照冻结、真实 Outbox 派发、Worker Runtime 执行、Validator、ResultWriter 持久化及 API 读回链路已通过自动化集成验收。**

本阶段 Provider 使用确定性 Stub，因此不代表真实 DeepSeek / 外部模型推理已通过，也不评价模型在真实需求输入上的输出质量。下一步应在本地隔离 E2E 环境使用真实 Provider 执行一次 Generation 1.0 任务；该任务应使用独立 `test-point-generation-1` Profile，且不得修改或启用 `default`。在真实 Provider 验收完成前，不得将 Generation 1.0 视为已完成上线验收。

## 23. 本地真实 Provider Generation 1.0 验收脚本（2026-12-14）

已扩展 `scripts/local_provider_e2e.py`，使本地隔离 E2E 环境能够连续执行真实 Requirement Analysis 与 TestPoint Generation 1.0 两个任务。该脚本使用真实 DeepSeek Provider；与第 22 节的确定性 Provider Stub 集成测试不同，本节用于验证真实模型输出能否满足 Generation 1.0 的来源、Schema 和覆盖契约。

### 23.1 执行路径

1. 在本地 E2E 数据库创建独立组织、项目、Provider、Model 和需求文档。
2. 通过 Requirement Analysis 1.0 任务生成业务规则及 `design_intents`、`design_risks` 数组；脚本检查业务规则 ID 与来源数组结构。
3. 从 Backend 虚拟环境加载 `prompt_v1.py` 中的正式 User Prompt、变量 Schema、输出 Schema 及 System Prompt 元数据。
4. 通过 API 创建独立 `test-point-generation-1` Prompt。确认首次创建默认禁用，再显式启用该组织级 Profile。
5. 查询 Generation Readiness，确认不存在未解决问题后，使用独立 Profile 创建 TestPoint Generation 1.0 任务。
6. 等待真实 Worker 执行完成，检查批次集合、测试点、版本历史及 API 读回内容。
7. 查询 PostgreSQL 核对 TestPoint 任务的 `generation_profile`、`output_schema_version`、`prompt_code`、System Prompt 版本和 SHA-256 均与正式资产一致。
8. 核对两个任务的 Attempt、Outbox、IdempotencyRecord、TaskEvent，并检查 Docker API / Worker 日志未泄露 Provider Key。

### 23.2 执行命令与费用

在本地 E2E 环境切换完成、API / Worker Ready 且 `.env.local-e2e` 已配置有效 `DEEPSEEK_API_KEY` 后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

每次脚本运行最多提交两次真实模型请求：一次 Requirement Analysis，一次 TestPoint Generation 1.0。真实模型调用会产生 Provider 费用。脚本不会启用或修改 `default` Profile，不访问 Staging / Production 数据库，也不清理 E2E 数据卷。

### 23.3 当前验收状态

脚本与运行手册已更新，但尚未在用户本地隔离 E2E 环境执行。因此真实 DeepSeek Generation 1.0 任务结果仍为**待验收**；不得把脚本实现或 CI 通过等同于真实 Provider 成功。执行后应补录分支 / HEAD、Requirement Analysis Task ID、TestPoint Batch ID、TestPoint Task ID、终态、生成数量、来源覆盖、API 读回、快照哈希及日志脱敏结论。
### 23.4 脚本静态检查与 CI

已将 `scripts/local_provider_e2e.py` 纳入 Backend CI 的触发路径和 Python 检查范围：

- `py_compile` 检查脚本语法。
- Ruff format / Ruff 检查脚本格式与静态问题。
- 脚本所需的正式 Prompt 资产通过 Backend 虚拟环境加载，不复制或维护第二份 Prompt / Schema。
- CI 自动格式化后生成提交 `abf8eb2e24776455ea6f9bde98ee74a9f64965d8`。

对应提交 `b43302e5dacec03932b36eb983df83fa344205e8` 的检查结果：

| 工作流 | Run ID | 结果 |
|---|---:|---|
| Backend CI | `49268977851` | success |
| Shell Script Line Endings | `49268977853` | success |
| PostgreSQL 16.16 E2E Role Isolation Drill | `49268977864` | success |

这些结果证明本地验收脚本通过语法、格式和静态检查，不代表脚本已连接本地 E2E 环境或已产生真实 DeepSeek 任务结果。

## 24. Requirement Analysis 1.0 准入门禁与快照事务一致性（2026-12-15）

状态：Accepted（业务规则已确认；Schema、Validator、Service、API 与数据库实现待后续工程实施和验收）。

本节定义 TestPoint Generation 1.0 消费正式 Requirement Analysis 1.0 时的准入与快照一致性规则。若本节与本文此前针对历史 Requirement Analysis V2 来源结构的说明冲突，则在 `analysis_contract_version = "requirement-analysis-1.0"` 的任务路径中以本节为准；历史 Legacy / V2 任务仍按各自冻结的契约处理，不得混用或静默迁移。

### 24.1 准入检查范围与固定顺序

启动 TestPoint Analysis 前，后端必须检查冻结前的当前 Requirement Analysis 1.0 结果中的以下八类业务对象，顺序固定：

1. `business_rules`
2. `preconditions`
3. `states`
4. `state_transitions`
5. `numeric_constraints`
6. `exception_cases`
7. `non_functional_requirements`
8. `design_risks`

`analysis_warnings` 不是业务对象，不参与准入状态检查，也不计入业务对象数量。

### 24.2 对象状态与空集合规则

1. 八类业务对象中的每个对象都必须具有合法的 `status`，且值必须为 `confirmed`。
2. 任一对象为 `needs_confirmation` 时，禁止启动整个 TestPoint Analysis 任务。
3. 状态缺失、状态值非法、对象结构无法识别或业务对象集合缺失 / 类型错误时，均 fail closed，禁止启动；不得默认视为 `confirmed`。
4. 任一类别数组为空均允许，空数组直接跳过。
5. 八类业务对象全部为空时，禁止启动；至少存在一个业务对象且所有对象均为 `confirmed` 才满足准入条件。
6. 按 24.1 的固定顺序检查；遇到第一个未确认对象或其他非法状态立即停止，不继续检查后续对象。
7. 准入失败时返回首个问题对象的 `object_type`、`object_id` 和可识别的状态 / 错误原因；不创建 TestPoint Batch、AITask 或其他任务执行记录，不派发执行事件。

### 24.3 来源引用边界

1. TestPoint 的来源引用必须指向本次 Requirement Analysis 1.0 快照中的八类业务对象；`analysis_warnings`、Question 和 Evidence 不作为 TestPoint 的直接业务来源。
2. 来源引用采用 `object_type` + `object_id` 语义，其中 `object_type` 为上述八个数组名，`object_id` 必须存在于对应数组。
3. 一个 TestPoint 可以引用多个业务对象；不得引用模型自行编造、快照中不存在或类型不匹配的来源。
4. 每条来源引用必须能够通过对应 Requirement Analysis 对象追溯其 Evidence。
5. 因为准入要求所有业务对象均为 `confirmed`，不再设计或输出 `source_confirmation_status` 派生字段；该字段及其 `confirmed` / `needs_confirmation` / `mixed` 枚举不属于本契约。
6. 不允许通过引用 `needs_confirmation` 对象生成 TestPoint；此类对象会在任务创建前的全局准入门禁处阻断整个任务。

本节冻结来源语义，不代表现有 Generation 1.0 Schema 中的 `source_references` 字段和历史三类来源枚举已经完成适配。后续工程实施必须同步调整正式 Schema、Pydantic 模型、Validator、Prompt、Executor 上下文及相关测试，并保留历史任务按其冻结契约执行的兼容路径。

### 24.4 准入校验、快照与任务创建的事务边界

准入校验必须发生在创建 TestPoint Analysis 任务之前。后端必须在同一个数据库事务中完成以下操作：

1. 对目标 RequirementAnalysis 记录执行行级锁定，使用等效于 `SELECT ... FOR UPDATE` 的机制。
2. 在持锁期间读取该记录对应的 Requirement Analysis 1.0 结果及版本身份。
3. 按 24.1 的固定顺序执行 24.2 的准入检查。
4. 校验通过后，基于被锁定的同一版本创建不可变执行快照；快照必须包含后续来源校验所需的完整 Requirement Analysis 1.0 `analysis_result` 及其契约 / Schema / 修订身份。
5. 在同一事务中创建 TestPoint Batch / AITask 及其必要关联记录。
6. 提交事务后才允许 Outbox 派发和 Worker 执行。

任一步骤失败，事务必须回滚，不得留下已创建的 TestPoint 任务或可执行事件。不得先创建任务再执行准入检查，也不得在校验后重新读取“最新”需求分析结果来替代已校验版本。

### 24.5 并发修改语义

1. 所有会修改 RequirementAnalysis 内容或其当前版本身份的写入路径，必须遵守相同的行锁约定，并锁定同一 RequirementAnalysis 记录。
2. 当 TestPoint Analysis 创建事务持有行锁时，并发需求分析修改操作等待锁释放，不得绕过锁直接修改。
3. TestPoint Analysis 事务提交后，等待中的需求修改可以继续正常完成。
4. 已创建的 TestPoint Analysis 任务始终使用创建时冻结的快照；后续需求修改不得改变该任务的输入或历史执行事实。
5. 工程实施必须审查所有需求分析写入入口，确保它们使用一致的锁定顺序；仅在读取侧增加行锁不足以构成完整并发保护。

### 24.6 实施与验收边界

本节是已确认的业务契约，不表示上述逻辑已经在代码中实现。实施时至少需要覆盖：

- 八类对象固定顺序、空数组、全部为空、首个未确认、缺失 / 非法状态的准入测试；
- 准入失败不创建 Batch、AITask、OutboxEvent 和幂等记录的事务测试；
- 准入成功时快照内容与通过校验的 RequirementAnalysis 版本完全一致；
- 并发修改等待行锁释放，以及任务创建后上游修改不改变冻结快照的 PostgreSQL 集成测试；
- Legacy / 历史 V2 路径与正式 Requirement Analysis 1.0 路径互不污染的回归测试。

未经独立工程实施和验收，不得将本节的业务规则描述为已经上线或已通过 CI。


### 24.7 数据库锁等待超时

1. 获取 RequirementAnalysis 行锁时设置有限的锁等待超时，当前契约值为 **10 秒**。
2. 在该时间内无法获得锁时，取消本次任务创建事务并回滚。
3. 超时应返回明确、可识别且允许客户端稍后重试的错误；不得将锁等待超时伪装为需求分析准入失败。
4. 超时失败不得留下 Batch、AITask、OutboxEvent、IdempotencyRecord 或其他部分创建的任务记录。
5. 锁等待超时配置必须作用于本次事务 / 数据库会话的适当范围，避免意外污染连接池中后续请求的会话设置。
6. 10 秒是本契约当前确定的初始值；工程实现和 PostgreSQL 集成测试必须验证实际数据库行为。若未来需要调整，应通过契约变更明确记录，不得由不同执行路径自行采用不同值。


### 24.8 锁等待超时 API 错误契约

当创建 TestPoint Analysis 任务时，因获取 RequirementAnalysis 行锁超过 24.7 规定的 10 秒而失败，API 必须返回：

- HTTP 状态码：`409 Conflict`
- 错误码：`TEST_POINT_ANALYSIS_LOCK_TIMEOUT`
- 面向用户的错误信息：`需求分析正在被其他操作修改，请稍后重试。`

该错误只表示本次任务创建因锁等待超时而取消，不表示 Requirement Analysis 内容未通过准入校验。客户端不得将其展示为“存在未确认需求”。

本契约不要求服务端自动重试；由用户在稍后主动发起重试。失败事务必须遵守 24.7 的完整回滚要求，不得留下任何部分创建的任务记录。


### 24.9 Requirement Analysis 准入失败 API 错误契约

当 Requirement Analysis 1.0 未通过 24.1—24.6 规定的准入校验时，API 必须返回统一的准入失败响应：

- HTTP 状态码：`422 Unprocessable Entity`
- 错误码：`TEST_POINT_ANALYSIS_NOT_READY`
- 响应必须包含按固定校验顺序发现的第一个问题对象的 `object_type`、`object_id`，以及 `status` 或具体错误原因。

该响应表示当前 Requirement Analysis 不满足 TestPoint Analysis 的启动条件，与 24.8 的数据库锁等待超时错误明确区分。

准入失败必须发生在任务记录创建之前；不得创建 Batch、AITask、Execution、OutboxEvent 或其他任务相关记录。不得通过跳过问题对象、自动修复状态或自动重试来绕过准入门禁。


### 24.10 TestPoint Generation 1.0 唯一上游契约与版本分流取消

状态：Accepted（架构规则已确认；代码调整与测试验收待实施）。

本节更新并取代 24.3 中“保留历史任务按其冻结契约执行的兼容路径”对新 TestPoint Generation 1.0 输入适配器的要求。自本次架构重建完成后，TestPoint Generation 1.0 的新任务只接受正式 Requirement Analysis 1.0，不再为旧版 Requirement Analysis 来源保留新任务输入分流。

1. **唯一允许的上游身份**：创建 TestPoint Generation 1.0 新任务时，关联的 RequirementAnalysis 必须同时满足：
   - `analysis_contract_version = "requirement-analysis-1.0"`
   - `analysis_schema_version = "1.0"`
2. **严格拒绝其他身份**：`analysis_contract_version` 为 NULL、历史版本标识或任何其他非 `requirement-analysis-1.0` 值时，均拒绝创建 TestPoint Generation 1.0 任务；不得根据 Schema 字段形状、Prompt 名称、历史默认值或数据内容推断并转换为正式 1.0。
3. **不建立上游版本分流**：TestPoint Generation 1.0 只维护一套 Requirement Analysis 1.0 输入适配、准入校验、来源映射和来源校验规则，不再为 Legacy / 历史 V2 新任务维护独立输入适配器或来源校验分支。
4. **不改变 TestPoint 输出契约身份**：上游 Requirement Analysis 1.0 与下游 TestPoint Generation 1.0 是独立业务契约；本决策不要求仅因上游契约统一而改变 TestPoint Generation 1.0 的输出 Schema 版本。
5. **历史数据边界**：本决策禁止旧身份创建新的 TestPoint Generation 1.0 任务，不代表授权删除或改写历史 RequirementAnalysis、历史 TestPoint Batch、AITask 或既有执行快照。历史数据保持原样；其读取、审计及既有任务是否允许继续执行，按单独的历史数据处置与运行策略处理，不得借此重新开放旧来源创建新任务。
6. **实施要求**：Service 必须在任务创建事务中检查上述契约身份，并在准入及快照操作前拒绝不匹配身份；API 返回明确的上游契约不支持错误，不得静默降级。测试必须覆盖正式身份成功、NULL 身份拒绝、历史 V2 身份拒绝、未知身份拒绝，以及拒绝时不创建 Batch、AITask、OutboxEvent 和 IdempotencyRecord。
7. 本节与本文早期针对旧三类来源、旧输入适配器和历史来源分流的描述存在差异时，以本节对**新建 TestPoint Generation 1.0 任务**的规定为准。历史资产和历史快照不因此被重写。


### 24.11 Generation 1.0 来源引用与覆盖统计结构统一

状态：Accepted（字段结构与校验语义已确认；具体上游 ID 字段映射仍需按 Requirement Analysis 1.0 正式 Schema 核对）。

本节将本文第 5、6 节中旧三类来源结构更新为 Requirement Analysis 1.0 唯一来源结构。对新建 TestPoint Generation 1.0 任务，以本节为准；不得继续使用旧 `source_type` / `source_id` 结构或旧三类来源枚举。

#### 24.11.1 字段名称与结构

1. TestPoint 内继续使用既有字段名 `source_references`，不改为其他字段名。
2. 每条 SourceReference 固定为以下两个字段，且禁止额外字段：
   - `object_type`：string，必须是八类 Requirement Analysis 1.0 业务对象数组名之一。
   - `object_id`：string，必须是该对象在对应上游数组中的真实唯一 ID。
3. SourceReference 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001"
}
```

4. `object_type` 只允许：
   - `business_rules`
   - `preconditions`
   - `states`
   - `state_transitions`
   - `numeric_constraints`
   - `exception_cases`
   - `non_functional_requirements`
   - `design_risks`
5. `analysis_warnings`、Question、Evidence、已删除的 `design_intents` 均不是 TestPoint 直接业务来源。
6. 一个 TestPoint 可以引用多个不同业务对象；同一 TestPoint 不得重复引用相同的 `object_type` + `object_id` 组合。一个上游对象可以被多个 TestPoint 引用。

#### 24.11.2 上游 ID 映射

Validator 必须依据 `object_type` 选择对应的 Requirement Analysis 1.0 数组，再使用该类对象在正式 Requirement Analysis 1.0 Schema 中定义的 ID 字段解析 `object_id`。必须验证该 ID 在对应数组中真实存在且唯一；不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

 |

Validator 必须按 object_type 显式选择对应数组和 ID 字段，并验证 ID 格式、数组内唯一性及真实存在性。不得跨数组匹配，也不得仅凭 ID 字符串格式放行。

#### 24.11.3 CoverageSummary 结构

1. 顶层字段路径保持 `coverage_summary.source_coverage`。
2. 每条来源覆盖记录使用与 SourceReference 相同的 `object_type`、`object_id` 身份字段，不再使用 `source_type`、`source_id`。
3. 其余覆盖字段及语义继续沿用本文既有 Generation 1.0 定义：`coverage_status`、`test_point_ids`、`reason`，以及既有的 `covered`、`partially_covered`、`not_covered`、`not_applicable` 状态约束。
4. 示例：

```json
{
  "object_type": "numeric_constraints",
  "object_id": "NUM001",
  "coverage_status": "covered",
  "test_point_ids": ["TP001"],
  "reason": ""
}
```

#### 24.11.4 来源与覆盖双向一致性

Validator 必须基于任务冻结的 Requirement Analysis 1.0 快照，交叉核对上游八类业务对象、所有 TestPoint 的 `source_references` 和 `coverage_summary.source_coverage`：

1. 上游八类数组中的每个业务对象，在 `source_coverage` 中必须恰好出现一次；八类空数组允许，不得为不存在的来源生成覆盖记录。
2. `source_coverage` 不得包含冻结快照中不存在的对象，也不得重复同一 `object_type` + `object_id`。
3. 每条 TestPoint 来源引用必须能解析到冻结快照中的真实对象，并且必须存在对应的覆盖记录。
4. 每条覆盖记录中的 `test_point_ids` 必须全部指向本批次真实存在的 TestPoint；且该 TestPoint 必须反向引用该覆盖记录对应的来源。
5. TestPoint 引用某来源时，该来源的覆盖记录必须将该 TestPoint 纳入 `test_point_ids`；不得出现单向关联或两边声明不一致。
6. `coverage_status` 与 `test_point_ids` / `reason` 的既有语义约束保持不变。
7. 覆盖完整性只证明结构和关联关系一致，不代表语义覆盖质量已自动得到证明。

#### 24.11.5 旧字段退出新契约

新建 TestPoint Generation 1.0 输出中，`source_references` 和 `source_coverage` 均不得出现 `source_type` 或 `source_id`；不得接受 `business_rule`、`design_intent`、`design_risk` 旧枚举。本文此前第 5、6、7 节及更早章节中与本节冲突的旧三类来源描述，仅作为历史设计记录，不再构成新 Generation 1.0 的有效 Schema / Validator / Prompt 规则。

本节不授权删除或改写历史 TestPoint Batch、历史 AITask 或历史执行快照。历史数据的读取与处理遵循其既有冻结身份及单独确定的历史数据策略。
