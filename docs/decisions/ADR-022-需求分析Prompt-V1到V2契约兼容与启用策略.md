# ADR-022：需求分析 Prompt V1 → V2 契约、兼容与启用策略

- 状态：已接受（V2 运行链路尚未启用）
- 日期：2026-12-10
- 适用范围：PR-04 Requirement Analysis、PR-05 AI Platform、需求分析 Prompt / Schema / Executor / ResultWriter / API
- 关联决策：[ADR-019：PR-04 需求分析隔离与澄清并发模型](./ADR-019-PR04需求分析与澄清并发模型.md)、[ADR-020：PR-05 AI Platform 与异步任务执行边界](./ADR-020-PR05-AI平台与异步任务执行边界.md)
- 详细规格：[V1 → V2 字段迁移与 Schema 契约](../requirements/需求分析-版本迁移与Schema契约.md)、[Prompt V2 文本与变量契约](../requirements/需求分析-Prompt文本与变量契约.md)

## 背景

V1 需求分析结构来自 Legacy V1 的 RequirementAnalysis 模型与 Prompt。V2 需要提高结构化程度、原文证据可追溯性和跨字段校验能力，同时必须兼容 V2 当前已经建立的 PR-04 / PR-05 数据边界。若仅在 Prompt 文本或 Schema 文件中记录这些要求，后续 Executor、ResultWriter、数据库和 API 实现可能各自解释，造成字段丢失、版本错配或过早启用。

本 ADR 冻结 V1 → V2 的架构级决策。具体字段、枚举、JSON Schema 和 Prompt 完整文本仍由关联 requirements 规格文档维护，实施状态由 implementation 记录维护。

## 决策

### D01：分析 Schema 版本显式隔离

- RequirementAnalysis 使用既有 `analysis_schema_version` 标识结果结构版本；V1 与 V2 必须按版本选择对应的解析、校验和展示逻辑。
- V2 Schema 版本为 `2.0`。不得将 V1 历史 JSON 原地批量改写为 V2，也不得仅因字段形状相似就将 V1 结果标记为 V2。
- 有原始需求文本的历史记录，如需 V2 结果，应使用 V2 契约重新分析；只有 V1 结构化结果而无原文时，保留原版本，不伪造证据或自动提升确认状态。
- V1 执行路径在 V2 完成集成和验收前保持可用。

### D02：沿用现有分析结果与问题集合边界

- 模型响应顶层保持 `{analysis_result, questions}`。
- `analysis_result` 保存结构化需求分析快照；`questions` 表示本次分析独立产生的待确认问题集合。
- V1 的 `open_questions` 迁移到独立 `questions`，不得将问题仅作为分析 JSON 内的普通字符串列表保存。
- 本 ADR 不改变 ADR-019 定义的 analysis 隔离、澄清 revision、QuestionResolutionEvent 追加式语义及生成门禁。

### D03：V2 问题元数据必须端到端保真

V2 Question 至少包含以下契约字段：`question_id`、`question_text`、`question_type`、`related_rule_ids`、`source_text`、`impact`、`suggested_resolution`。

- `question_id` 在持久化边界映射到现有 Question 标识字段时，必须保持稳定且可追溯。
- Executor、ResultWriter、RequirementQuestion 持久化模型、API DTO / Response 和前端读取必须共同支持这些字段。
- 若数据库采用 JSONB 或其他等价方式承载扩展元数据，必须明确 Schema、索引/查询需求和 API 映射，并经迁移评审。
- 任何层都不得静默丢弃不认识的 V2 字段；不支持完整 V2 契约的运行链路必须拒绝以 V2 模式执行，而不是降级保存部分结果。

### D04：Prompt、Schema 与 Analysis 版本必须一致

- V2 Prompt 版本、输出 Schema 版本及 RequirementAnalysis.analysis_schema_version 必须形成可审计的一致关系。
- Prompt Version 发布后遵循 ADR-020 的不可变版本原则；修改 Prompt 内容必须创建新 Prompt Version。
- Prompt 的唯一权威文本分别为代码中的版本化常量及其注册时保存的精确 Prompt Version 快照；文档负责说明和引用，不维护另一份可独立漂移的运行时副本。
- 注册数据库 Prompt Version 时，必须记录其输出 Schema 版本和变量契约元数据。

### D05：V2 启用采用完整链路门禁

在以下条件全部满足前，V2 仅作为候选代码与规格资产，不得注册为活动 Prompt Version，不得替换当前 V1 执行配置：

1. Executor 能按 Schema 版本选择 V2 System Prompt、User Prompt 和响应解析器。
2. Pydantic 与 Draft 2020-12 JSON Schema 校验通过，原文证据校验接入执行结果验收。
3. ResultWriter 和 RequirementQuestion 持久化完整保存所有 V2 Question 元数据。
4. API / 前端可读取并正确呈现新增字段；未知或不兼容版本有明确失败语义。
5. 有保留原始需求文本和 V1 输出的真实样本，完成 V1/V2 同样本对比；不得用反向编造的原文替代。
6. Backend CI、集成测试及真实模型执行验收通过。
7. 启用动作经过明确的发布确认，并保留切回 V1 的配置路径。

### D06：职责与文档归档边界

- 本 ADR 是 V1 → V2 架构决策的权威记录，维护决策、理由、兼容性、约束及启用门禁。
- `docs/requirements/` 维护领域规格：字段映射、对象结构、枚举、校验规则、Prompt 文本和变量契约。
- `docs/implementation/` 维护代码交付范围、文件清单、测试证据、实施偏差和未完成事项。
- 详细规格不得复制 ADR 全文；应链接本 ADR。ADR 不复制完整 Prompt 或 JSON Schema。
- 本 ADR 不替代 ADR-019 的需求分析/澄清生命周期决策，也不替代 ADR-020 的 Prompt Version / AITask 执行快照与任务边界。

## 后果与权衡

- 显式版本隔离使 V1 历史数据和当前执行路径保持稳定，但短期需要维护版本化解析与展示逻辑。
- Question 元数据端到端保真会增加数据库、ResultWriter、API 和前端改造范围；这是避免分析语义在持久化边界丢失的必要成本。
- V2 启用门禁延后了 Prompt 发布，但能避免模型输出结构领先于实际存储和消费能力。
- 将 ADR、领域规格和实施记录分层，减少重复文本和相互矛盾的文档副本。

## 验收要求

1. V1 与 V2 结果可依据 `analysis_schema_version` 正确解析，历史数据不被静默改写。
2. V2 保持 `analysis_result` 与独立 `questions` 顶层结构。
3. Question 全部扩展字段从模型响应到数据库、API 和前端均可追溯，无静默丢弃。
4. Prompt Version、Schema 版本和 Analysis Schema 版本可审计且一致。
5. 未满足 D05 前，V1 仍是当前执行版本，V2 不得被激活。
6. requirements 与 implementation 文档按 D06 分工，并链接本 ADR。


## 后续版本治理补充（2026-12-14）

本节补充后续业务版本决策，不抹除本 ADR 对历史 V1/V2 实现和兼容要求的记录。

1. **新正式业务基线命名为 Requirement Analysis 1.0。** 这是第一次正式冻结的完整需求分析业务契约；不是把既有 Schema 2.0 的版本字符串改成 1.0。
2. **策划设计分析并入需求分析。** 它是需求分析内部分析视角，不建立独立业务任务、产物、保存节点或人工确认节点。旧审计记录中“新增独立策划设计分析角色/任务”的建议已被取代。
3. 新 1.0 必须覆盖需求事实、业务规则与边界、策划意图、玩家配置/收益比较、设计风险、待确认问题和分析警告；人工查看、按需修订、保存即持久化并供测试点分析使用，不增加第一版审批流程。
4. 设计风险分析必须受证据和数据约束。缺少玩家群体定义、配置、收益规则或统计口径时，不得臆造差异或收益结论；AI 提供风险和证据，策划保留最终设计决定权。
5. 历史旧 Schema 1.0、历史 Schema 2.0 与新正式 Requirement Analysis 1.0 必须具有无歧义的契约身份。不得仅凭 `analysis_schema_version` 中相同的字符串推断结构相同；历史任务继续按冻结快照和原契约处理。
6. Prompt 模板修订号、Prompt 名称、输出 Schema 版本和业务产物版本分别治理，不相互替代。
7. 新业务规格见 [Requirement Analysis 1.0 业务流程与领域规格](../requirements/Requirement-Analysis-1.0-业务流程与领域规格.md)。在完成历史数据、Executor、ResultWriter、API、前端及默认版本切换的兼容设计并通过单独实施验收前，本补充不授权修改运行链路、注册/启用 Prompt 或调用真实模型。


## 后续版本身份与历史兼容决策（2026-12-15）

本节将 Requirement Analysis 1.0 的业务契约身份与历史 Schema 版本明确分离。它补充 D01、D04 和 2026-12-14 的版本治理补充，不改变历史任务的原始身份，也不授权立即切换默认执行版本。

### D07：业务契约版本独立于输出 Schema 版本

1. Requirement Analysis 必须分别记录业务契约身份与输出结构版本：
   - analysis_contract_version：业务语义契约标识，由服务端创建流程确定并持久化。
   - analysis_schema_version：输出 JSON 结构版本，继续用于选择对应的结构解析和校验器。
   - PromptVersion.version_no：仅表示 Prompt 模板修订序号。
2. 新正式契约标识固定为 requirement-analysis-1.0；其输出 Schema 版本固定为 1.0。模型输出仍保持 analysis_result 与 questions 两个顶层业务入口；业务契约标识由系统管理，不要求模型自行生成。
3. RequirementAnalysis 增加可空的 analysis_contract_version 字段。NULL 明确表示历史/Legacy 未标注业务契约身份，不得推断为 requirement-analysis-1.0。
4. AITask.execution_snapshot 对新 AI 任务冻结 analysis_contract_version，并同时冻结 analysis_schema_version。Analysis 记录与任务快照必须一致。
5. 直接提交分析结果和 AI 异步任务两条创建路径都必须使用同一契约身份规则。直接提交路径没有 AITask，故不能只依赖 AITask 快照保存契约身份。
6. 当前兼容组合如下：

| analysis_contract_version | analysis_schema_version | 解释与处理 |
|---|---|---|
| NULL | 1.0 | 历史/Legacy 宽松结构；保持原有兼容行为，不视为正式 Requirement Analysis 1.0 |
| NULL | 2.0 | 历史 V2 Schema 结构；保持原有 V2 校验与执行边界，不回填业务契约身份 |
| requirement-analysis-1.0 | 1.0 | 新正式 Requirement Analysis 1.0；必须使用专属 Schema、Validator、Prompt 和准入契约 |
| 其他组合 | 任意 | 拒绝创建或执行；不得静默降级 |

7. 新正式契约不得通过只传 analysis_schema_version=1.0 来选择；必须显式声明业务契约身份。未声明身份的旧请求继续按 Legacy 兼容路径处理，后续是否收紧旧 API 另行评估。
8. 创建 AI 任务时，业务契约身份必须进入幂等请求哈希。相同幂等键但业务契约身份不同，应按幂等冲突处理，不能复用另一契约的任务。
9. ResultWriter 必须核对 Analysis 与 AITask 的业务关联、任务快照中的 analysis_id、业务契约版本、Schema 版本，以及 Analysis 保存的 PromptVersion ID 与快照 PromptVersion ID。PromptTemplate ID 还须与该 PromptVersion 的实际归属一致。任一身份不一致即拒绝写回。
10. 历史 Analysis 的 NULL 值和历史 AITask 快照保持不变。不批量回填、不根据 Prompt 名称、Prompt 文本、Schema 字段形状或当前默认配置推断历史契约身份。

### D08：迁移采用可空扩展，不重写历史数据

- 数据库迁移仅新增 nullable analysis_contract_version 字段，不设置会把历史行转换为正式 1.0 的默认值，不对历史记录执行回填。
- ORM、API DTO、Service 和 ResultWriter 必须在同一实施切片中保持兼容；不能先让 API 写入新身份而执行链路仍按旧规则解释。
- 新正式契约的 Schema/Validator 和 Prompt 资产必须先具备可执行、可测试的完整合同，再允许创建该契约任务。
- 历史 NULL 记录仍按现有 analysis_schema_version 分流：Schema 1.0 维持旧宽松逻辑，Schema 2.0 维持历史 V2 逻辑。
- 任何未知非空业务契约版本均 fail closed，不允许回退到 Legacy。

### 幂等、写回与验收要求

1. 两条 Analysis 创建路径均能保存业务契约身份；直接提交不依赖 AITask。
2. AI 任务快照同时冻结业务契约版本和 Schema 版本。
3. 幂等哈希包含业务契约版本；同一幂等键跨契约复用返回 409。
4. ResultWriter 验证 Analysis、AITask、execution_snapshot、PromptVersion 和 PromptTemplate 的身份一致性。
5. Legacy NULL / Schema 1.0、Legacy NULL / Schema 2.0、新正式契约 / Schema 1.0 三条路径有隔离测试。
6. 历史 NULL 数据不回填，旧快照不修改；未知契约版本明确拒绝。
7. 完成上述测试和独立实施验收前，不得将新正式 Requirement Analysis 1.0 设为默认，也不得启用其 Prompt 或调用真实模型。


### D08 实施记录（2026-12-15）

- 已新增 Alembic 迁移文件 `0020_requirement_analysis_contract_version.py`，revision 为 `0020_analysis_contract_version`，并在 `RequirementAnalysis` ORM 中增加 `analysis_contract_version: String(80) | NULL`。
- 迁移仅执行 nullable 列扩展，不设置 server default、不更新或回填历史行；PostgreSQL 验收确认既有 Analysis 的该字段保持 NULL。历史 AITask `execution_snapshot` 未修改。
- 本切片仅完成数据库字段与 ORM 持久化基础，不代表 API DTO、Service 创建路径、AITask 快照、幂等哈希、Executor / ResultWriter 或前端适配完成。
- 验收证据： [Backend CI](https://github.com/pengfei-site/GameTest-AI/actions/runs/49345333895)、[Staging Compose Validation](https://github.com/pengfei-site/GameTest-AI/actions/runs/49345333783)、[PostgreSQL 16.16 E2E Role Isolation Drill](https://github.com/pengfei-site/GameTest-AI/actions/runs/49345996113)、[Shell Script Line Endings](https://github.com/pengfei-site/GameTest-AI/actions/runs/49345996120) 均通过。


### D08 后续实施记录：API / Service / 执行身份接入（2026-12-15）

- 两个创建 DTO 增加可选 `analysis_contract_version`，默认 NULL；原有 `analysis_schema_version="1.0"` 默认值未改变。
- 直接创建路径将契约身份写入 RequirementAnalysis；异步任务路径同时写入 RequirementAnalysis 与 AITask.execution_snapshot。
- 新任务快照冻结契约身份和 Schema 身份。幂等哈希显式包含业务契约身份（包括 NULL）；为兼容有效期内的旧幂等记录，NULL 请求同时接受旧版哈希进行重放，新记录统一保存新版哈希。
- Executor 在 Provider 调用前校验契约身份；ResultWriter 校验 Analysis / AITask / snapshot / PromptVersion / PromptTemplate 关联一致性。
- 新正式身份 `requirement-analysis-1.0` + Schema `1.0` 已进入识别矩阵，但创建与执行仍 fail closed，返回明确错误，直至专属 Schema、Validator 和 Prompt 完成。
- API Analysis 响应包含 `analysis_contract_version`；历史 NULL 数据与既有快照不回填、不改写。
- 对应 DTO、兼容矩阵、创建门禁和 ResultWriter 测试已补充。此切片的 CI 尚待执行和验收；未切换默认值、未启用 Prompt、未调用真实 Provider。
