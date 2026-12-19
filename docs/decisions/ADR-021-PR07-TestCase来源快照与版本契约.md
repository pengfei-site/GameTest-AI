# ADR-021：PR-07 / G7 TestCase 来源链、快照与版本契约

- 状态：已接受（PR-07 架构与契约冻结）
- 日期：2026-12-04
- 阶段：G7 / PR-07
- 适用范围：TestCaseGenerationBatch、TestPointSnapshot、TestCaseGenerationItem、TestCase、TestCaseVersion，以及对应 API / Validator / Worker 接入
- 依赖决策：ADR-018（身份与组织权限）、ADR-019（Analysis 与澄清快照）、ADR-020（AITask / Attempt / Outbox / 幂等执行边界）

## 背景

G7 需要将 G6 TestPoint 的准确版本转换为可追溯、可编辑且保留历史版本的 TestCase。原设计在领域模型、字段字典和 OpenAPI 中存在字段名、nullable、来源外键、当前版本投影、DTO 和 P1 ValidationRun 标记不一致。若直接开始 ORM / Migration，将导致来源关系无法由数据库证明、快照生命周期不明确及 API / ORM 契约漂移。

本 ADR 对 G7 P0 作出最终决策。字段字典 V1.0-FROZEN 原文保留；本 ADR 是经 ADR 授权的 PR-07 补充冻结，不追溯修改 G5/G6 已交付 Migration 或历史数据。

## 决策

### D01：Batch 字段与来源权威

`test_case_generation_batches` P0 字段使用字段字典命名：

- `document_id UUID NOT NULL`
- `document_version_id UUID NOT NULL`
- `analysis_id UUID NOT NULL`
- `source_test_point_batch_id UUID NOT NULL`
- `ai_task_id UUID NOT NULL UNIQUE`
- `organization_id UUID NOT NULL`
- `project_id UUID NOT NULL`
- `batch_no INTEGER NOT NULL CHECK (batch_no >= 1)`
- `status`：queued / running / succeeded / partial / failed / cancelled
- `prompt_version_id`、`model_config_id`、`requested_by` 均 NOT NULL
- `started_at`、`finished_at` 可空；`result_summary` JSONB NOT NULL DEFAULT {}`

不使用领域模型草稿中的 `requirement_document_id`，统一为 `document_id`。保留 document / document version / analysis 的显式冗余列，作为可查询、可审计且可被复合 FK 验证的来源投影；source TestPointGenerationBatch 是来源链的权威锚点，冗余列必须与其完全一致。

`ai_task_id` NOT NULL。Batch 与 AITask 通过 `(ai_task_id, organization_id)` 复合 FK 关联；AITask.business_id 指向 Batch ID 的业务关联继续遵循 ADR-020 的事务写入和 ResultWriter 规则，不修改 AITask 状态机。

### D02：外键命名

所有 PR-07 对 Batch 的外键列统一命名为 `test_case_generation_batch_id`。禁止使用 `testcase_generation_batch_id`。不修改 G6 已交付的 `test_points.generation_batch_id`。

### D03：关系基数与 Case 归属

- 一个 TestCaseGenerationBatch 引用一个 TestPointGenerationBatch。
- 每个准入 TestPoint 对应一个 TestPointSnapshot。
- 每个 Snapshot 对应一个 TestCaseGenerationItem。
- 一个 Item 可生成零个或多个 TestCase。
- 每个 TestCase 必须引用一个 GenerationItem 和一个 Snapshot，且二者属于同一个 Batch。
- 每个 TestCase 拥有一个或多个不可变 TestCaseVersion。

保留 `generation_item_id` 与 `test_point_snapshot_id` 两个显式归属列。Case 唯一键为 `UNIQUE(generation_item_id, case_key)`；不得改成仅以 Snapshot 作为唯一归属。

### D04：当前版本投影

`test_cases` 必须包含：

- `current_version_id UUID NOT NULL`
- `current_version_no INTEGER NOT NULL CHECK (current_version_no >= 1)`
- `current_content JSONB NOT NULL`

`current_version_id` 是权威版本引用；版本号和内容是同一事务维护的读取投影。使用延迟复合 FK `(current_version_id, test_case_id, organization_id, project_id)` 指向 `test_case_versions(id, test_case_id, organization_id, project_id)`。Case 与 V1 Version 同事务创建，事务提交时延迟约束必须成立。

### D05：来源链复合约束

数据库必须能够拒绝跨来源拼接，不以 Service 分别查询存在性替代复合约束。

PR-07 前向 Migration 应为已有父表增加所需的候选键 / 复合唯一约束，不得编辑或重写 0006 / 0013 等既有 Migration：

1. `requirement_analyses` 增加唯一候选键 `(id, document_version_id, requirement_document_id, organization_id, project_id)`。
2. `test_point_generation_batches` 增加复合 FK `(analysis_id, document_version_id, document_id, organization_id, project_id)`，指向上述 Analysis 候选键；增加来源批次候选键 `(id, analysis_id, document_version_id, document_id, organization_id, project_id)`。
3. `test_case_generation_batches` 增加候选键 `(id, source_test_point_batch_id, organization_id, project_id)`，供 Snapshot 复合 FK 锁定其声明的来源批次。
4. `test_points` 增加候选键 `(id, generation_batch_id, organization_id, project_id)`。
5. TestCaseGenerationBatch 通过 `(source_test_point_batch_id, analysis_id, document_version_id, document_id, organization_id, project_id)` 复合 FK 指向 TestPointGenerationBatch。
6. TestPointSnapshot 增加 `source_test_point_batch_id`，并通过复合 FK 同时证明：其 Batch 指定了该来源批次、source TestPoint 属于该来源批次、source TestPointVersion 属于该 TestPoint。Snapshot 还增加候选键 `(id, test_case_generation_batch_id, organization_id, project_id)`。
7. TestCaseGenerationItem 通过 `(test_point_snapshot_id, test_case_generation_batch_id, organization_id, project_id)` 指向同 Batch 的 Snapshot；增加候选键 `(id, test_case_generation_batch_id, test_point_snapshot_id, organization_id, project_id)`。
8. TestCase 增加候选键 (id,organization_id,project_id)，通过复合 FK 证明其 GenerationItem 与 Snapshot 同属一个 Batch / organization / project；并保留独立 Snapshot 复合 FK。
9. TestCaseVersion 通过 `(test_case_id, organization_id, project_id)` 关联所属 Case；增加 `(id, test_case_id, organization_id, project_id)` 候选键供 current_version_id 延迟复合 FK 使用。
10. 所有项目业务关系均包含 organization_id / project_id。外键删除动作使用 RESTRICT，不使用 CASCADE。

如既有 RequirementAnalysis / TestPointGenerationBatch 的历史数据不满足新增复合约束，Migration 必须 fail closed 并输出可定位数据，不允许跳过约束或关闭 FK 检查。

### D06：来源准入与历史语义

仅接受来源 TestPointGenerationBatch.status 为 succeeded 或 partial 的批次。逐个 TestPoint 检查：

- organization / project / generation batch 归属正确；
- status = active；
- current_version_id 指向该 TestPoint 的版本；
- current_version_no 与版本 version_no 一致；
- current_content 与当前版本 content 一致；
- 当前版本内容按 G6 TestPointContentValidator 的既有规则重新校验：将单条 current_content 包装为 TestPointCollection（module + points=[content]），并使用来源 TestPointGenerationBatch.context_snapshot 中冻结的 business_rules 作为 Requirement Context；校验 point_id、requirement_id、source_rule、category、priority 等既有字段。point_key 是数据库内部 TP-0001 标识，不等同于内容中的 point_id。不得改用当前 Analysis 结果或后续澄清状态替代该冻结上下文。

在 G7 创建时重新验证当前明确版本，不要求 G6 P1 TestPointValidationRun 存在或 passed。部分来源点不合格时排除不合格项，只对 eligible 点创建 Snapshot / Item；零 eligible 时返回 422 `NO_ELIGIBLE_TEST_POINTS`，且 Batch、AITask、TaskEvent、OutboxEvent、IdempotencyRecord 均不得留下成功创建副作用。

来源 Analysis / Document Version 由来源 TestPointGenerationBatch 冻结。不得要求 Analysis 在 G7 执行时仍为 current；不得因后续 Question reopened 或新 Analysis 产生而改变已创建来源批次的历史有效性。此规则承接 ADR-019。

### D07：Snapshot 原子性、并发与删除

创建 TestCaseGenerationBatch 的事务内完成来源批次校验、eligible 集合选择、Snapshot / Item 创建，以及 AITask / TaskEvent / OutboxEvent / IdempotencyRecord 原子创建。

- 对 eligible TestPoint 按 UUID 稳定排序后逐行 `SELECT ... FOR UPDATE`。
- TestPoint 编辑 / 软删除也必须锁定同一 TestPoint 行。
- Snapshot 事务先取得锁则冻结编辑前版本；编辑先提交则冻结新版本；软删除先提交则不准入。
- Snapshot 复制明确 TestPointVersion 的内容、point_key 与 SHA-256，不依赖未来的 current 指针。
- JSON SHA-256 复用 G6 已有 canonical JSON 规范化 / hash 实现，不在 G7 发明第二套规范。
- Snapshot 创建后数据库 trigger 拒绝 UPDATE 和 DELETE。
- TestPoint / TestPointVersion / Snapshot / Batch / Item / Case / CaseVersion 不因上游删除而级联物理删除。TestPoint 与 TestCase 使用 status=deleted / deleted_at 软删除；历史版本与快照保留。普通业务 API 不提供物理删除。

Batch 的来源身份列、Snapshot 的来源身份列、Item 的父关系列、Case 的来源归属列创建后不可改写；Batch / Item 的执行状态、时间、摘要，以及 Case 的 current-version 投影和软删除字段按各自 Service 规则更新。

### D08：TestCase 内容 Schema 与业务校验

TestCase 内容为独立、版本化的 JSON 对象，不复用 TestPoint JSON Schema。P0 Schema 固定为：

- `title`: string，必填，长度 1..200。
- `preconditions`: string array，默认 []；每项非空，单项长度上限 1000。
- `steps`: array，至少 1 项；每项为 object，包含 `step_no`（正整数）和 `action`（非空 string，长度上限 2000）。step_no 从 1 连续递增且不得重复。
- `expected_results`: string array，至少 1 项；每项非空，长度上限 2000。
- `priority`: enum `P0 | P1 | P2 | P3`。
- `test_data`: object，默认 {}。
- 所有未定义顶层字段拒绝；JSONB 内容必须符合该 Schema。

Validator 为纯 Python 确定性 P0 组件。除上述结构外，还校验来源 Snapshot / Version 关系、生成内容的来源可追溯性、Item 内结果唯一性和异常 / 空结果。模型输出不可信；服务端生成 case_key，格式为 Item 内顺序号 `TC-0001`、`TC-0002`……，按该 Item 从 1 开始。重复投递通过 Item / ResultWriter 幂等处理，不重复创建 Case / Version。

P0 校验摘要写入 GenerationItem 的 `validation_summary JSONB NOT NULL DEFAULT {}`，并聚合到 Batch.result_summary；不创建 ValidationRun 表。

### D09：Batch 编号

创建批次时先锁定来源 TestPointGenerationBatch 行，再在同一事务内分配 `MAX(batch_no) + 1`。唯一约束 `UNIQUE(source_test_point_batch_id, batch_no)` 是最终并发保护。不得使用无锁 MAX+1。

### D10：API 与幂等

保留现有 OpenAPI 资源路径，不新增 Snapshot CRUD。创建请求：

- `generation_profile` 默认 `default`，最长 60。
- `options.include_test_data` 默认 true。
- `options.include_preconditions` 默认 true。
- `selection.mode` 唯一允许 `all_eligible`，默认 all_eligible。
- 所有请求对象 `additionalProperties: false`。
- 必须携带现有 `Idempotency-Key` 参数。

幂等作用域、request hash 规范化、回放响应、保留期和冲突行为完全复用 ADR-020 / 既有 IdempotencyRecord 实现；G7 不新建幂等表、不改变作用域。对经 DTO 默认值归一化后的请求采用既有 request-hash helper；不得自行实现与 G5 不同的 hash 算法。

创建成功返回 202 AsyncAccepted，`resource_type = test_case_generation_batch`，resource_id 为 Batch ID；status_url / events_url 复用既有 Task API 构造规则。

错误语义：
- 不存在或跨租户 / 项目不可见：404 RESOURCE_NOT_FOUND。
- 来源批次状态非 succeeded / partial：409 SOURCE_BATCH_NOT_READY。
- 没有 eligible TestPoint：422 NO_ELIGIBLE_TEST_POINTS。
- 同 Idempotency-Key 不同 request hash：409 IDEMPOTENCY_KEY_REUSED。
- Case 编辑 expected_version_no 过期：409 RESOURCE_VERSION_CONFLICT。
- DTO / 内容结构不合法：422 VALIDATION_ERROR。

所有 Batch / Item / Case / Version 列表使用既有 page / page_size，默认 1 / 20，page_size 最大 100，按 created_at + id 稳定排序。

### D11：权限

复用 0003 已存在的 `test_case.read`、`test_case.generate`、`test_case.update`。本次不新增权限码或权限 Migration。每次读写同时验证 membership、organization、project 和资源归属；不可见资源返回 404。export 权限虽已存在，但本次不实现导出。

### D12：Worker / Outbox 边界

新增 `test_case_generation` Runtime / Executor / ResultWriter 注册，复用 AITask / Attempt / Outbox / Dispatcher / TaskEvent / Idempotency 既有实现。

- AITask.execution_snapshot 固定 Batch ID、source_test_point_batch_id、该来源批次的 context_sha256、Snapshot IDs 与 SHA、generation_profile、options 及必要的非敏感配置引用。
- Worker 通过 source_test_point_batch_id 读取不可变的 G6 context_snapshot，复算并核对 context_sha256 后使用其中冻结的 business_rules；不得读取当前 Analysis / 最新澄清状态替代它。
- Worker 从 Snapshot 读取冻结内容，不读取 TestPoint 当前内容替代 Snapshot。
- Provider 网络请求在 DB 事务之外；Item / Case / Version / Batch 汇总与 Attempt 终态 / TaskEvent 按既有 ResultWriter 事务边界提交。
- 每个 Item 独立持久化结果；重复投递、Attempt 恢复不能重复创建 Case / Version。
- 以向后兼容方式扩展 Outbox dispatch-failed 的业务结果路由。
- 不修改 G5 Task 状态枚举、Attempt lease / heartbeat、Outbox claim / attempt_count / lease、重试、取消、TaskEvent sequence、SSE 或幂等作用域。

### 13. P1 明确排除

`test_case_validation_runs` 与 `POST /projects/{project_id}/test-cases/{test_case_id}/validation-runs` 均标记为 P1 planned，不属于 PR-07 P0。P0 Validator 只提供同步确定性校验及 Item / Batch 摘要，不持久化多次 Validator 执行历史。

### 14. Migration 与回滚

- DB-14 仍是规划编号，不是已预留 Alembic revision。
- 实施前重新读取 GitHub HEAD、`alembic heads` 和迁移依赖图，再确定真实 revision ID。
- PR-07 Migration 新增五张 P0 表、所需复合候选键 / 外键、CHECK / UNIQUE / 索引、Snapshot / Version append-only trigger，以及来源身份不可变保护。
- 对 G6 / Requirement 父表只允许在 PR-07 新 Migration 中追加候选键 / FK，不改写旧 revision。
- 空 PostgreSQL upgrade head、重复 upgrade no-op、`alembic check`、trigger 负向测试和真实并发测试为准入要求。
- downgrade 仅用于未承载业务数据的开发环境；一旦有批次、快照或用例数据，不通过 downgrade 删除历史资产，采用向前修复 Migration。



### 15. 执行配置来源与冻结（D13～D15，2026-12-04 补充冻结）

本节补充冻结 G7 执行配置来源，不改变 G5 AITask / Attempt / Outbox 状态机，也不修改 G6 已有 Batch / TestPoint / Version 契约。

#### D13：Model Config 继承来源 G6 Batch

1. G7 必须继承来源 `TestPointGenerationBatch.model_config_id`，不得继承来源 G6 Batch 的 `prompt_version_id`。
2. 客户端不得提交或覆盖 `model_config_id`、`prompt_version_id`、Provider ID、执行快照或任何凭据。
3. G7 创建时必须在创建事务内重新验证继承的 Model Config：记录属于当前 organization、`is_enabled=true`；关联 Provider 属于同一 organization、`status=active`、`credential_revoked_at IS NULL`；Provider Catalog 启用；Provider adapter 可用；Provider base URL 与凭据引用有效。
4. 任一准入检查失败时 fail closed：拒绝创建，不得静默选择其他组织配置、系统配置或默认模型。失败不得留下 Batch、Snapshot、Item、AITask、TaskEvent、OutboxEvent 或成功 IdempotencyRecord。
5. G7 Batch 与 AITask 的 `model_config_id` 必须等于来源 G6 Batch 的 `model_config_id`。

#### D14：G7 独立解析 PromptVersion

1. G7 Prompt 的 `business_type` 固定为 `test_case_generation`；不得继承 G6 的 `test_point_generation` PromptVersion。
2. 请求中的 `generation_profile` 对应 PromptTemplate.code，默认值为 `default`；不得在找不到匹配项时静默切换 profile。
3. 只选择 `is_enabled=true` 且 `business_type=test_case_generation`、`code=generation_profile` 的 PromptTemplate。先查当前 organization 的组织级模板；存在可用组织级模板时优先使用。没有可用组织级模板（不存在或禁用）时，回退到 `organization_id IS NULL` 的系统级启用模板。
4. 在最终选定的单个 PromptTemplate 内选择最大 `version_no` 的 PromptVersion。不得跨组织级 / 系统级模板混合选取版本；不得选择其他业务类型模板。
5. 组织级模板可用但其版本记录缺失或无有效版本时，配置解析失败并拒绝创建，不回退到系统级版本，以避免掩盖模板配置损坏。系统级模板同样必须存在有效版本。
6. 找不到最终可用 PromptTemplate / PromptVersion 时 fail closed，不创建任何成功业务副作用。

#### D15：执行快照冻结与凭据安全

G7 创建时必须由服务端解析配置并构建不可变的 AITask.execution_snapshot。至少冻结以下非敏感数据：

- Model：`model_config_id`、`model_code`、完整 `model_parameters`、`model_capabilities`。
- Provider：`provider_config_id`、`provider_adapter_key`、`provider_base_url`。
- Prompt：`prompt_template_id`、`prompt_code`、`prompt_business_type`、`prompt_version_id`、`prompt_version_no`、`prompt_text`、`variables_schema`、`output_schema`。
- G7 请求：`generation_profile`、规范化后的 `options`。
- G6 来源：来源 TestPointGenerationBatch ID、Analysis / Document / DocumentVersion ID、冻结 context SHA-256。
- G7 来源快照：每个 Snapshot ID、来源 TestPoint ID / Version ID、point_key 与 content SHA-256。

必须满足：

1. `TestCaseGenerationBatch.model_config_id = AITask.model_config_id`，且均等于来源 G6 Batch 的 `model_config_id`。
2. `TestCaseGenerationBatch.prompt_version_id = AITask.prompt_version_id = execution_snapshot.prompt_version_id`。
3. 快照内的 Model / Provider / Prompt 标识与 Batch / AITask 关系一致；Worker 执行时不得重新解析最新 Model Config、PromptTemplate 或 PromptVersion，不得以源 TestPoint 当前内容替代 Snapshot。
4. Provider 明文 API Key、解密后的 credential JSON、SecretStore 解密结果不得进入 Batch、AITask、execution_snapshot、TaskEvent、Outbox payload 或普通日志。
5. Worker 根据冻结的 `provider_config_id` 在执行时从 SecretStore 取得当前凭据；仍须检查凭据撤销状态。凭据被撤销或不可解密时任务按不可重试配置错误失败，不得绕过撤销状态或自动切换 Provider。
6. Provider 网络调用仍在数据库事务之外；配置解析和资源创建在 G7 创建事务内完成，所有创建记录同事务提交 / 回滚。

#### D13～D15 的实现与验收边界

G7 Create Service 必须从锁定的来源 Batch 取得 Model Config ID，自行完成 Model / Provider 准入、G7 Prompt 解析和 execution_snapshot 构建。HTTP DTO / API 不得暴露这些内部参数。幂等重放必须先返回原有资源，不因后续 Prompt 或 Model 配置变化重新解析并改变既有请求结果。

必要测试包括：来源 Model Config 继承、跨组织 / 禁用 Model Config、Provider / Catalog 禁用、凭据撤销、组织级 Prompt 优先、系统级回退、组织级禁用回退、profile 不存在、Prompt 版本最大号选择、业务类型隔离、快照字段一致性、凭据不泄露、凭据撤销后 Worker 拒绝执行，以及任一配置解析失败时创建事务零残留。

## 后果

- G7 来源关系可以由 PostgreSQL 约束验证，而非依赖应用层约定。
- Snapshot 与版本历史具备数据库级不可变保护。
- TestCase 的当前版本投影与历史版本具有明确关系。
- G7 不需要修改 G5 状态机或 G6 已有 Migration。
- 新增 `source_test_point_batch_id`（Snapshot）和 `validation_summary`（Item）用于数据库级来源证明及 P0 校验结果追溯。
- 字段字典 V1.0-FROZEN 原文保留，通过本 ADR 的 G7 补充冻结节给出实施时的最终字段差异。
- OpenAPI 需要补充具体 DTO / Schema 并明确 P1 ValidationRun。


## 16. G7-M01：G6 模块归属向 TestCase 链路继承（2026-12-19 补充冻结）

本节是 G6 多模块模块归属落地后的向前兼容补充决策。它只扩展 G7 的 Snapshot / Case 模块归属契约，不修改 D01～D15 已冻结的来源、执行、幂等、Worker、版本与权限边界，不修改 G5 / G6 已交付 Migration。PR-07 / G7 P0 曾于 2026-12-05 正式关闭；本节记录的是关闭后发现的跨阶段模块继承缺口，作为独立的 G7-M01 后续契约扩展，不回写或否定原 P0 验收结论。

### D16：模块归属的唯一权威来源

1. G7 模块归属唯一权威来源为 G6 `test_points.analysis_id`、`test_points.module_id` 及其关联的 `requirement_analysis_modules` 记录。
2. 不得从 `current_content.module`、TestPointVersion JSON、Snapshot `content_snapshot.module`、AI 输出、模块名称或其他展示字段推断 `module_id`。
3. G7 创建仍按 D06 / D07 锁定来源 G6 Batch 与 TestPoint。准入时额外校验 TestPoint 的 `analysis_id` 等于来源 G6 Batch 的 `analysis_id`，且模块记录在相同 analysis / organization / project 作用域内。
4. G6 的 TestPoint 模块归属不可变；G7 不重新运行 G5 模块分类，也不重新解释业务规则模块。

### D17：TestPointSnapshot 冻结模块归属

`test_point_snapshots` 新增：

- `analysis_id UUID NOT NULL`
- `module_id UUID NOT NULL`

两字段均由服务端从被锁定的来源 TestPoint 复制；与既有来源 TestPoint ID / Batch ID / Version ID / point_key / content / hash 在同一创建事务内写入。

数据库约束必须证明以下关系：

1. 为 `test_case_generation_batches` 增加候选键 `(id, source_test_point_batch_id, analysis_id, organization_id, project_id)`；Snapshot 通过相同列顺序的复合 FK 引用该候选键，证明其 `analysis_id` 与 G7 Batch 及该 Batch 声明的来源 G6 Batch 一致。
2. Snapshot 的 `source_test_point_id`、`source_test_point_batch_id`、`analysis_id`、`module_id`、`organization_id`、`project_id` 组合必须引用同一条 G6 TestPoint。为此在 G7 前向 Migration 中为 `test_points` 增加对应复合候选键 `(id, generation_batch_id, analysis_id, module_id, organization_id, project_id)`。
3. Snapshot 的 `module_id`、`analysis_id`、`organization_id`、`project_id` 组合必须引用 `requirement_analysis_modules(id, analysis_id, organization_id, project_id)`。
4. Snapshot 增加候选键 `(id, module_id, organization_id, project_id)`，供 Case 证明模块继承。
5. 新建 Snapshot 必须显式写入模块字段；复合 FK 是数据库完整性防线，不依赖数据库触发器猜测模块。

Snapshot 继续执行既有 append-only 规则。模块字段写入后不可更新或删除；不得修改原始 `content_snapshot`、`content_sha256` 或历史来源 Version。

### D18：TestCase 显式继承模块

`test_cases` 新增：

- `module_id UUID NOT NULL`

ResultWriter 创建 Case 时，必须从该 Case 所属的不可变 TestPointSnapshot 复制 `module_id`。不得读取 AI 候选中的模块字段，也不得从内容中的模块名称推导模块 ID。

增加复合外键：

`(test_point_snapshot_id, module_id, organization_id, project_id)`

引用：

`test_point_snapshots(id, module_id, organization_id, project_id)`

该约束保证 Case 模块必然等于其来源 Snapshot 模块。保留 D03 已冻结的 GenerationItem / Snapshot 双重来源关系、同 Batch 约束及 `UNIQUE(generation_item_id, case_key)`。新增索引 `(organization_id, project_id, module_id, status, created_at)`，支持按模块筛选与统计。

### D19：Case 模块不可变与版本语义

1. `test_cases.module_id` 是 Case 的来源身份字段，纳入既有 Case identity trigger 的不可变字段集合；普通编辑、版本追加、软删除均不得改变模块归属。
2. `test_case_versions` 不新增 `module_id`。Version 永远属于一个 TestCase，模块由不可变的 Case 及其 Snapshot 来源关系确定。
3. 不把模块 ID / 名称加入 AI 生成的 TestCase content Schema、`current_content` 或 TestCaseVersion.content；模块元数据作为独立 API 字段返回。
4. 不修改既有 Version 内容、content_sha256、版本号或历史创建记录。

### D20：Migration 与历史数据回填

新增前向 Alembic Migration，预期 revision 为 `0020_test_case_module_inheritance`，`down_revision = 0019_test_point_modules`。实施前仍须核对主线唯一 Alembic head 与依赖图；若 head 已变化，应按真实依赖调整 revision，不得创建第二个 head。

迁移步骤冻结如下：

1. 对 G7 Batch、Snapshot、Item、Case、G6 TestPoint、RequirementAnalysisModule 相关表取得一致的写入保护锁；锁顺序必须在 Migration 测试中固定并记录。
2. 新增 Snapshot / Case 模块列为 nullable，暂不开放新写入。
3. 历史 Snapshot 仅通过 `source_test_point_id` 关联的 G6 TestPoint 回填 `analysis_id/module_id`；同时验证来源 Batch、Analysis、Organization、Project 一致，模块记录唯一且作用域匹配。
4. 历史 Case 仅通过其既有 `test_point_snapshot_id` 回填 `module_id`；不从 Case 内容、Prompt、AI 结果或模块名称推断。
5. 任一 Snapshot 无来源 TestPoint、模块为空、来源 Analysis / Batch / Project 不一致，或任一 Case 无法唯一关联已回填 Snapshot 时，Migration 必须 fail closed 并输出可定位的资源 ID；禁止填入 OTHER、LEGACY_MAIN 或猜测模块。
6. 由于既有 Snapshot append-only trigger 会拒绝 UPDATE，迁移必须在事务内受控地暂时移除 / 禁用该 trigger，完成回填和验证后立即恢复原 append-only trigger。Case identity trigger 在回填前保持原逻辑；回填后更新函数定义，将 `module_id` 加入不可变比较集合。
7. 全量断言 Snapshot / Case 模块列无 NULL，Snapshot 与 TestPoint 模块一致，Case 与 Snapshot 模块一致后，才设为 NOT NULL 并创建候选键、复合 FK、索引和更新后的不可变保护。
8. 不修改 TestCaseVersion、TestPointVersion、G6 context_snapshot、TestPoint 内容或任何历史 JSON / SHA-256。

Migration 测试必须从 `0019_test_point_modules` 升级到新 head；覆盖有效历史 Snapshot / Case 回填、多个模块混合数据、空历史表、来源不一致、缺失模块、Case / Snapshot 不匹配、回填失败事务回滚、约束负向写入，以及 downgrade 仅限无业务数据环境的边界。DB-14 非空迁移矩阵需新增相应正向与负向场景。

### D21：服务端、AI 契约与 API 展示边界

1. Source Admission 的 `EligibleSourceTestPoint` 必须携带数据库读取的 `analysis_id`、`module_id`；如需用于诊断可携带模块 key/name/is_other，但它们只能来自同一模块记录。
2. Snapshot Repository 必须持久化这两个权威 ID；创建后执行快照 hash 的既有逻辑只覆盖原始 TestPoint content，不把模块字段拼入或改写原始 content hash。
3. ResultWriter 从 Snapshot 读取 `module_id` 写入 TestCase；AI 输出如包含 `module_id`、`module_key`、`module_name` 或模块归属字段，必须由严格 Schema / Validator 拒绝，不能覆盖服务端值。
4. Case 列表、详情、版本历史及来源 Snapshot API 返回独立模块元数据：`module_id`、`module_key`、`module_name`、`is_other`。元数据必须关联 `requirement_analysis_modules` 并校验 analysis / organization / project 作用域；不得从 JSON 内容推导。
5. 前端展示“所属模块”，只读；Case 编辑表单不得出现模块编辑控件。版本历史展示所属 Case 的同一模块归属。
6. 不新增模块编辑接口、模块管理页、人工审核或 AI Reviewer；不修改 D08 逐步预期结果契约。

### G7-M01 后续实施验收门槛

- ORM metadata 与 Alembic Migration 完全一致；唯一 head、空库升级、重复 upgrade、alembic check 通过。
- 历史 Snapshot / Case 回填真实 PostgreSQL 矩阵通过，歧义 / 错误来源链 fail closed 且回滚。
- 多模块混合批次中每条 Snapshot = 来源 TestPoint 模块、每条 Case = 来源 Snapshot 模块。
- 伪造 AI 模块字段被拒绝；伪造 Case.module_id 与 Snapshot 不一致被数据库拒绝。
- Case 普通字段编辑、追加 Version、版本历史读取不改变模块。
- API 与前端只读展示正确；组织 / 项目 / Analysis 作用域隔离保持。
- 真实 E2E 使用至少三个模块的来源批次完成数据库逐条审计。
- **实施状态（2026-12-19）**：本节 D16～D21 已完成实施与验收，不再是待实施设计。详见下方“G7-M01～M06 实施状态与阶段关闭”记录。


## G7-M01～M06 实施状态与阶段关闭（2026-12-19）

本节记录 D16～D21 的实际交付状态。它是实施状态补充，不改变 D01～D21 的契约内容，也不把尚未实施的 P1 / 性能专项误记为完成。

| 阶段 | 实施结果 | 交付 / 验收记录 |
|---|---|---|
| G7-M01 | 模块继承契约冻结 | D16～D21；冻结提交 `34db051d9e359e3cb6d94bd96b4dc5766018784c`。 |
| G7-M02 | ORM、Migration、回填、复合约束与不可变保护 | Migration `0020_test_case_module_inheritance`，down_revision `0019_test_point_modules`；提交 `db1c64ad40cf0e7b3ac69cfa886b67f960c96d96`；Backend CI #50487932707、Role Isolation #50487932741、Staging #50487932738、Shell #50487932695 通过。 |
| G7-M03 | Source Admission / Snapshot Repository | **实现并入 M02**：从锁定的来源 TestPoint 读取权威 analysis_id/module_id，完成准入校验并写入 Snapshot；不从内容或 AI 输出推断。 |
| G7-M04 | ResultWriter | **实现并入 M02**：TestCase.module_id 仅从 Snapshot 继承；AI 不可指定模块；数据库 identity 保护模块归属不变。 |
| G7-M05 | API / 前端只读展示 | PR #18 已合并，merge commit `1a8b9c48be118b061166f9c22d8e4442334ada22`；Backend #50498802902、Frontend #50498802914、OpenAPI #50498802870、Staging #50498802881、Shell #50498802889 均通过；用户本地验收通过。 |
| G7-M06 | 自动化与真实端到端验收 | PR #19 已合并，merge commit `3fc94fefdb9a13bed4af4a3409eb23e0ce238165`；Backend CI #50500400745 Success（248 passed、3 skipped，含 DB-14、Docker Worker recovery、G7 PostgreSQL / HTTP 集成）；用户确认真实验收通过。 |

### 实施与数据边界

1. Snapshot 的 analysis_id / module_id 来自 G6 TestPoint 数据库权威字段；Case.module_id 来自 Snapshot。模块字段不进入 AI 生成内容、Case current_content 或 TestCaseVersion.content。
2. M03、M04 是实施阶段拆分，不是独立 PR 的硬性要求；其生产实现已随 M02 提交，不需要重复开发或补造空 PR。
3. M05 按 D21 提供 Case 列表、详情、PATCH 响应、Version History 和来源 Snapshot 的只读模块元数据；没有模块编辑控件或模块管理页。
4. M06 自动化覆盖混合模块批次继承、AI 伪造模块字段拒绝、Case 追加版本后模块不变，以及 PostgreSQL / HTTP API 一致性。
5. 真实验收批次：G7 Batch `b750cdcc-25be-4376-9bea-f1cb59f424b7`，来源 G6 Batch `f76a87cb-1eab-4f45-8672-2c2691e75cb1`；17 Snapshot、21 Case，17 Item 全部 succeeded；Snapshot 分布 M-001=7、M-002=6、M-003=4，Case 分布 M-001=7、M-002=9、M-003=5；逐条模块继承审计通过。
6. PR #18、PR #19 均已合并至 `refactor/v2.0.0-architecture`。PR #19 代码 merge commit 为 `3fc94fefdb9a13bed4af4a3409eb23e0ce238165`；三份文档收尾提交 / 当前主线 HEAD 为 `9317b67892826fe10e2243b34877976567e14b02`。

### 阶段关闭结论

G7-M01～M06 全部完成，PR-07 / G7 本轮模块归属继承扩展正式收尾。TestCaseValidationRun / ValidationRun API 仍为 P1 planned；PERF-01～10 仍是功能冻结后的独立专项 Gate，不属于本轮关闭范围。
