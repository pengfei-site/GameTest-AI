# Requirement Analysis Prompt 1.0 设计与变量契约

- 契约版本：`requirement-analysis-1.0`
- Schema 版本：`1.0`
- Prompt 合同标识：`requirement-analysis-prompt-1.0`
- System Prompt 版本：`3`
- User Prompt 版本：`1`
- 状态：Prompt V3 代码实现及专项回归已通过；数据库已有正式 PromptTemplate / PromptVersion（User Prompt V1）；G4 真实 Provider 样本尚未通过，正式业务 Gate 仍关闭
- System Prompt 权威实现：`backend/app/requirements/prompt_v1.py`
- 输入证据校验：`backend/app/requirements/analysis_evidence_v1.py`
- Schema：[Requirement Analysis 1.0 Schema 与 Validator 契约](./Requirement-Analysis-1.0-Schema与Validator契约.md)
- 业务规则：[Requirement Analysis 1.0 业务流程与领域规格](./Requirement-Analysis-1.0-业务流程与领域规格.md)

## 1. 设计目标与冻结边界

Prompt 1.0 将已冻结的 Requirement Analysis 1.0 业务契约转化为模型可执行指令。Prompt 负责分析方法、来源使用边界、八类业务对象提取、Evidence 组织、Questions / Warnings 区分和 JSON 输出要求。

Prompt 不替代 Pydantic Schema、JSON Schema、Business Validator 或输入证据校验。Prompt 不得修改、放宽或重新解释已冻结的 54 项规则。

本 Prompt 只输出八类业务对象及 `analysis_warnings`，不恢复 `design_intents`、`target_players` 或 `player_value_analysis`。Question 类型枚举仍按已冻结 Schema 原样保留，不代表 Prompt 可以开展已经取消的分析领域。

## 2. Prompt 组成

### 2.1 System Prompt

System Prompt 是角色职责与强制分析约束的唯一权威正文，位于 `SYSTEM_PROMPT_V1`。主要内容：

1. 三类输入来源及证据边界。
2. 八类业务对象的提取范围。
3. `confirmed` / `needs_confirmation` 与 Evidence 的关系。
4. Conditions、related_refs、数值和编号规则。Evidence ID 全局唯一，按 EV 前缀及首次出现顺序分配编号；编号允许不连续，删除后不回收。
5. Questions、analysis_warnings 与 design_risks 的职责边界。
6. 全局一致性检查。
7. 严格 JSON 输出协议。

System Prompt 版本号独立于 Schema 版本和 Prompt 合同标识。

### 2.2 User Prompt

User Prompt 只传递冻结的任务上下文，不重复维护业务规则正文。

模板唯一变量：

| 变量 | 类型 | 必需 | 说明 |
|---|---|---|---|
| `requirement_context` | string | 是 | 三类来源的确定性 JSON 序列化文本 |

变量 Schema 使用 `PROMPT_VARIABLES_SCHEMA_V1`，禁止额外变量。输出 Schema 直接由 `requirement_analysis_v1_json_schema()` 生成，避免维护第二份字段定义。

## 3. 输入上下文契约

任务执行上下文由三类来源构成。它们是 AITask 内部执行快照，不是 Requirement Analysis 1.0 输出 Schema 的新增字段。

### 3.1 需求原文

来源：`RequirementDocumentVersion`。

- `source_id`：需求文档版本 UUID。
- `source_name`：需求文档标题。
- `source_version`：文档版本号。
- `location`：`document_version:{version_id}`。
- `content`：该版本冻结的 `extracted_text`。
- 同时保留 `source_content_sha256`。

Evidence 的 `source_type` 使用 `requirement_text`。

### 3.2 项目背景资料

项目背景包括：

1. 若 `Project.description` 非空，将其作为一个明确的项目背景来源。
2. 任务创建请求可额外提交 `project_context_sources`，每项包含：
   - `source_id`
   - `source_name`
   - `source_version`
   - `location`
   - `content`

项目背景资料只能作为背景事实，不自动成为本次产品需求规则。所有元数据必须由调用方提供真实值；未知版本应明确填写 `unspecified`，不得由模型推测。

Evidence 的 `source_type` 使用 `project_context`。

### 3.3 已确认的需求补充

来源：同一需求文档版本当前成功分析（`is_current=true`）所关联的 Question Resolution Event。

只纳入每个 Question 当前最新事件为 `resolved` 或 `revised` 且具有非空 `resolution_text` 的答复。若最新事件为 `reopened`，不纳入上下文。历史旧答复不作为当前有效结论。

每条答复保留：

- Question ID 和问题正文；
- Event UUID；
- revision_no；
- 事件定位；
- resolution_text 原文。

该类来源在 Evidence 中使用 `project_context`，但上下文内部保留 `origin_kind=confirmed_clarification`，以便区分一般项目背景与人工确认答复。

Question 文本、建议解决方案、comment 和已重开的答复均不能代替 `resolution_text`。

## 4. 快照与确定性

创建正式 1.0 任务时，`AITask.execution_snapshot` 冻结：

- 原始需求文本及来源身份；
- 项目描述和显式提交的项目背景资料；
- 当前有效的已确认需求补充；
- User Prompt 正文、变量 Schema、输出 Schema；
- System Prompt 正文和版本；
- Prompt 合同标识、User Prompt 版本；
- Schema / 业务契约版本；
- 原有模型、Provider、需求文档版本及内容哈希字段。

Worker 只读取该快照，不在执行时重新查询当前项目描述或重新选择澄清事件。任务创建后发生的背景资料编辑、Question 修订或重开，不得改变已创建任务的输入。

显式项目背景资料参与请求幂等哈希。不同背景输入不得通过相同幂等请求被误认为相同任务输入。

## 5. Evidence 来源校验

`analysis_evidence_v1.py` 提供独立的输入感知证据校验，不改变冻结的 Business Validator：

1. Evidence 的四字段 `source_ref` 必须与本次任务快照中的真实来源完全匹配。
2. `requirement_text` 只能引用需求原文来源。
3. `project_context` 只能引用项目背景或已确认补充来源。
4. `analysis_inference` 必须引用本次输入中真实存在的来源；若提供 excerpt，该摘录必须能在对应来源中找到。
5. `requirement_text` / `project_context` 的 excerpt 必须非空且是对应来源内容的原文子串。
6. `missing_evidence` 继续遵循 Schema：`source_ref=null`、`excerpt=""`，并填写缺失信息。

该校验在 Executor 收到模型输出时执行，并在 ResultWriter 持久化前再次执行。它不能证明外部来源本身真实，只能确认模型引用的来源身份和摘录确实存在于本次冻结输入中。

## 6. 执行链路

1. API 接收 `requirement-analysis-1.0`、Schema 1.0、PromptVersion ID 和可选显式项目背景资料。
2. Service 校验 PromptVersion 的 User Prompt 正文、变量 Schema 和输出 Schema 与代码中的正式 Prompt 1.0 完全一致。
3. Service 构建三类输入来源，并在创建 AITask 时冻结上下文及 Prompt 正文。
4. Executor 校验快照中的 Prompt 版本、合同标识和输入上下文，渲染唯一变量 `requirement_context`。
5. 模型输出先通过 `RequirementAnalysisV1Payload`、Business Validator 和输入证据来源校验。
6. ResultWriter 再次核对任务身份、Prompt 快照、需求原文来源、Schema、Business Validator 和 Evidence 来源，然后在同一持久化事务中保存完整 Question 契约及分析结果。

正式 1.0 与历史 Legacy 1.0 通过 `analysis_contract_version` 明确区分，不以 Schema 版本号单独判断执行路径。

## 7. 自动化测试

- `backend/tests/test_requirement_analysis_v1_prompt.py`：变量、System Prompt 范围、Schema 绑定、版本元数据、确定性序列化及 Prompt 渲染。
- `backend/tests/test_requirement_analysis_v1_evidence.py`：原文摘录匹配、来源身份、项目背景来源、确认答复来源和推断来源追溯。
- 既有 Schema、Business Validator、ResultWriter 和任务执行测试继续作为集成验收基础。

## 8. 注册与启用边界

### 8.1 当前代码版本

截至 2026-12-16，权威实现位于 `backend/app/requirements/prompt_v1.py`：

- Prompt 合同标识：`requirement-analysis-prompt-1.0`。
- System Prompt 版本：`3`。V3 在 V1 基础上强化 Evidence 首次定义与全局复用约束，并补充 ConditionItem 的合法 / 非法结构示例。
- User Prompt 版本：`1`，正文和唯一变量未因 System Prompt V3 而改变。
- Schema 版本：`1.0`；Variables Schema 与 Output Schema 继续由代码权威定义。
- Prompt 版本元数据由 `prompt_version_metadata_v1()` 输出；System Prompt 版本独立于数据库 PromptVersion 的 `version_no`。

### 8.2 数据库注册现状

数据库中已经存在正式 Prompt 注册记录，不应再将其描述为“尚未注册”：

- Organization ID：`0a729237-fbb5-410e-a627-a1835c9caee5`。
- PromptTemplate ID：`b7e47fcd-41c7-4476-95f7-bb71402acab8`。
- PromptTemplate code：`requirement_analysis_1_0a729237`。
- PromptVersion ID：`5f256328-07b4-4102-bc8f-119d877157ca`。
- 当前已知数据库版本号：`version_no=1`。

PromptVersion 保存 User Prompt 正文、Variables Schema 和 Output Schema；System Prompt 正文及其版本由代码常量和任务执行快照管理。因此，System Prompt 从 V1 升至 V3，并不意味着必须仅为此创建新的数据库 PromptVersion。当前 User Prompt V1、变量契约和输出 Schema 未因本轮优化而改变。本轮不创建重复 PromptVersion，也不修改数据库记录。

### 8.3 验收与启用状态

截至 2026-12-16：

- Backend CI：通过。
- 本地专项回归：`48 passed`。
- 上述结果证明代码与专项测试通过，不代表真实 Provider 输出质量通过。
- G4-SAMPLE-001 已进行五次真实 Provider 实验；第五次输出因长度截断而 JSON 无法解析，且仍发现 Evidence 复用不一致及 ConditionItem 结构违规。
- 第六次 Provider 调用尚未获得授权，不得自动发起。
- `REQUIREMENT_ANALYSIS_CONTRACT_ENABLED` 仍为 `False`；不得创建正式 Requirement Analysis 1.0 任务或切换默认执行路径。

后续启用前仍需使用真实原始需求资料完成受控回归，并确保模型输出通过 Schema、Business Validator 和输入证据来源校验；Provider 调用须取得用户明确授权。代码测试通过、Prompt 注册存在和正式业务 Gate 开启是三个不同状态，不得混为一谈。

本文件与 `prompt_v1.py` 共同维护 Prompt 1.0 设计；不得将旧 V2 Prompt 文本改名后充当正式 Prompt 1.0。
