# PR-08 Slice 05：测试点管理中心建设记录

- 项目：GameTest AI V2.0.0
- 仓库：`pengfei-site/GameTest-AI`
- 基线分支：`refactor/v2.0.0-architecture`
- 审查基线 HEAD：`6c8b6b04119144ba15e96d27ab7ec7a392bd0d17`
- 阶段：PR-08 / G8-05
- 状态：**现有能力盘点与差异审查已完成；实施范围已形成初稿；后端人工审核契约与历史事件模型须先冻结，再进入代码实施。**
- 前置阶段：PR-08 / Slice 04-D「需求确认工作区」已于 2026-12-18 经用户真实后端双标签页验收确认关闭。
- 工作方式：继续直接在 `refactor/v2.0.0-architecture` 主线上实施，不创建额外功能分支。

## 1. 建设目标与既有范围

建设 React「测试点中心」，围绕项目与测试点生成批次组织资产，使测试人员能够查看、追溯、编辑、复核和再次生成测试点，并为后续 G8 测试用例中心提供可靠的 TestPoint 来源。

本切片初始业务范围：

1. 测试点生成批次管理：列表、详情、执行状态、来源分析与生成摘要。
2. 批次下测试点列表与单条详情。
3. 测试点到需求业务规则的来源追溯：`requirement_id`、规则 ID、权威规则原文及来源分析。
4. TestPoint 不可变版本历史与版本化编辑。
5. 从已成功需求分析发起生成；再次生成创建新的 Batch，不覆盖既有批次或历史资产。
6. 展示 Python Validator 质量诊断：结果、警告、参数化候选和指标。
7. AI Reviewer / AI 自动审核保持关闭。是否恢复人工审核及其历史记录能力为待决策项；不将 Legacy V1 功能或先前助手建议自动视为已批准需求。
8. 每个功能均完成 API → PostgreSQL → React 真实交互闭环，并覆盖权限、并发和刷新恢复。

## 2. 当前 V2 后端能力盘点

### 2.1 已有 API

现有路由位于 `backend/app/api/test_points.py`，均为项目范围资源：

| 方法 | 路径（省略 /api/v1 前缀） | 当前能力 |
|---|---|---|
| GET | `/projects/{project_id}/analyses/{analysis_id}/generation-readiness` | 返回生成准入状态、阻断原因和 clarification revision |
| POST | `/projects/{project_id}/analyses/{analysis_id}/test-point-generation-batches` | 通过服务端 P0 Gate 后创建生成批次；要求 Idempotency-Key 和 expected_clarification_revision |
| GET | `/projects/{project_id}/test-point-generation-batches` | 项目下批次列表 |
| GET | `/projects/{project_id}/test-point-generation-batches/{batch_id}` | 批次详情 |
| GET | `/projects/{project_id}/test-point-generation-batches/{batch_id}/test-points` | 批次下 active 测试点列表 |
| GET | `/projects/{project_id}/test-points/{test_point_id}` | 单条测试点当前内容 |
| GET | `/projects/{project_id}/test-points/{test_point_id}/versions` | 不可变版本历史 |
| PATCH | `/projects/{project_id}/test-points/{test_point_id}` | 携带 expected_version_no 的版本化编辑 |

### 2.2 已有领域模型与业务不变量

- `TestPointGenerationBatch` 保存来源 document / document_version / analysis、batch_no、执行状态、clarification_revision、context_schema_version、不可变 context_snapshot、context_sha256、Prompt / Model 引用、请求人和 result_summary。
- Batch 状态：queued / running / succeeded / partial / failed / cancelled。
- `TestPoint` 保存 generation_batch_id、服务端生成的 point_key、current_version_id / current_version_no / current_content、active / deleted 状态及 deleted_at。
- `TestPointVersion` 保存版本内容、规范化 SHA-256、change_source、change_summary、created_by 和 created_at；版本历史通过数据库 append-only 约束保护。
- AI 返回的 `point_id` 是内容标识；`point_key` 是服务端按批次生成的内部身份，二者不可混用。
- 每条测试点内容包含 point_id、requirement_id、category、title、test_objective、coverage_description、priority、source_rule；批次级 module 会写入每条版本内容。
- `requirement_id` 必须匹配冻结 Effective Requirement Context 中的 confirmed business_rules.rule_id；`source_rule` 必须与对应 rule_text 精确一致。needs_confirmation 规则不能作为有效来源。
- 生成服务锁定 RequirementAnalysis，检查 succeeded 状态、expected clarification revision 和全部问题的最新确认事件，再冻结上下文并原子创建 Batch / AITask / Outbox / Event / IdempotencyRecord。
- 再次生成不是覆盖旧批次：再次 POST 应使用新的 Idempotency-Key，创建新的 batch_no 和独立上下文快照；旧 Batch、TestPoint 和 Version 保留。

### 2.3 现有质量诊断与任务状态

- `TestPointTaskResultWriter` 将生成结果的 Validator 摘要写入 Batch.result_summary.validation：validator_name、validator_version、result、total、error_count、warning_count、warnings、parameterized_candidates、metrics。
- Batch.result_summary 同时保存 generated_count、context_sha256、Provider usage / request id、generation_attempts 等执行诊断。
- 失败 / 取消批次保留 error_code、generated_count 和 context_sha256；不创建测试点资产。
- Batch 暴露 ai_task_id；已有项目任务 API 可查询 Task 详情、事件及 SSE。TestPoint 中心可按需复用，不在本切片提前重建全局 AI Task Center。
- P1 `test_point_validation_runs` 版本绑定 Validator 历史表尚未实现。P0 生成 Validator 结果保存在 Batch.result_summary；不得把 P1 ValidationRun 误报为已有功能或未经决策扩大到本切片。

## 3. 当前 V2 前端基线

1. `frontend/src/App.tsx` 已预留「测试点中心」导航，但当前为不可点击的「建设中」占位。
2. React Router 当前没有测试点中心页面路由。
3. `frontend/src/requirementApi.ts` 与需求页已封装 readiness 和生成 POST；Slice 04-D 的需求确认工作区可以按服务端 readiness 发起生成。
4. 需求页当前生成入口只获得 Batch / Task 标识，不提供完整批次列表、批次详情、TestPoint 资产浏览、来源追溯、版本历史或质量诊断工作区。
5. 当前 `frontend/src` 没有 TestPoint API Client、TestPoint 管理页面或对应组件测试。

## 4. 新旧能力差异与必须处理的缺口

### 4.1 人工审核：产品范围待确认，V2 尚无契约

目前可确认的用户约束是关闭 AI Reviewer、保留 AI 生成与 Python Validator；没有找到用户明确批准在 V2 恢复人工审核的决定。不得将历史 Legacy V1 功能或先前助手建议当作用户确认。

Legacy V1 相关代码包含单条审核、批量审核、审核统计、单条 / 批次历史查询。以下仅作为可选恢复时的行为参考，不代表已批准纳入 G8-05：

### 4.1.1 人工审核是否作为 TestCase 生成准入门槛：跨阶段待决策

- **Legacy V1**：`legacy-v1/core/testcase_generation_service.py` 在创建用例前显式查询 `manual_review_status="approved"` 的测试点；无 approved 点时拒绝生成。
- **V2 当前行为**：`backend/app/test_cases/service.py` 的来源准入只检查 TestPoint.active、当前版本 / hash 一致性和冻结 G6 Validator；没有人工审核状态，也不要求 approved。
- 因此，若恢复人工审核并沿用 Legacy V1 的下游规则，就必须同步评估 G7 TestCaseGenerationService、ADR-021 D06、来源准入测试和 API 错误语义。这会触及已关闭的 G7 P0 契约，不能只在 G8-05 页面层增加审核按钮。
- 若继续保持人工审核关闭，则不新增审核状态 / 事件表，也不改变 G7 当前的 active + Validator 来源准入语义。
- **必须由用户明确选择**：是否恢复人工审核，以及是否要求 TestCase 生成只消费 approved TestPoint。

- 状态：pending / approved / rejected。
- 单条通过：意见可选；单条驳回：原因必填。
- 批量审核：所选测试点必须属于同一批次；操作整体事务化；驳回原因必填；不允许重复 ID 或包含已删除资产。
- 编辑后审核状态回到 pending；旧审核事件不能被覆盖。
- 历史记录按时间顺序保留创建、编辑、审核等操作；批次视图可查看统计和历史。

注意：Legacy V1 当前 `testpoint_review_service.py` 的 `MANUAL_REVIEW_ENABLED` 常量为 False，表示该旧服务入口在当前代码中被暂时关闭；但页面、Repository、测试和用户既有产品要求仍明确保留人工审核能力。V2 不能把“AI Reviewer 关闭”错误解释为“人工审核不需要”。

**V2 现状**：当前 TestPoint / TestPointVersion 模型没有 manual_review_status、reviewed_at、reviewer、审核意见或审核事件表；没有单条 / 批量审核 API、统计 API 或审核历史 API。Legacy V1 的人工审核服务开关当前为 False。若用户决定恢复，必须通过 ADR 与前向 Migration 建立 V2 契约；仅靠前端无法安全实现。

**如决定恢复，实施前必须冻结 ADR 与前向 Migration**：明确审核状态投影、append-only 审核事件、审核权限、单条 / 批量事务语义、编辑后重置 pending 的行为及历史查询 DTO。不得修改已交付的 `0013_test_points` Migration；如需扩展，新增前向 Migration。

### 4.2 来源规则追溯：可关联，但批次快照未由 API 直接返回

- TestPoint content 中的 `requirement_id` / `source_rule` 与不可变 Analysis 的 `analysis_result.business_rules[].rule_id / rule_text` 可建立精确关联。
- Batch API 已返回 analysis_id、document_id、document_version_id、clarification_revision、context_schema_version 和 context_sha256。
- Requirement Analysis API 返回不可变 analysis_result；Questions / Resolution Events API 可读取问题及历史事件。若展示确认上下文，必须按 Batch.clarification_revision 截断事件历史，不能用当前最新确认状态冒充生成时快照。
- **缺口**：Batch ORM 保存 context_snapshot，但当前 `_batch()` 响应没有返回 context_snapshot 或专用 source traceability DTO。需要在 API 设计中明确历史追溯读取方式，避免页面错误地使用后来修订的确认事件。
- 建议优先增加最小、只读、项目范围的来源追溯 DTO / endpoint，返回该 Batch 冻结的业务规则与确认问题摘要；不要把任意内部执行快照无差别暴露给浏览器。

### 4.3 编辑校验与版本历史

- 现有 PATCH 会锁定 TestPoint、比较 expected_version_no、追加 TestPointVersion 并更新 current-version 投影；冲突返回 409 RESOURCE_VERSION_CONFLICT。
- 当前 `TestPointAssetService.update_point()` 没有调用 `TestPointContentValidator`，也没有对编辑内容执行同等结构 / 规则追溯校验。
- 当前 PATCH 将请求 content 原样写入新版本，没有像 Legacy V1 那样强制保留原 point_id；这可能破坏 AI point_id 在版本间的稳定引用。G8-05 必须冻结 point_id 是否不可编辑，并在服务端执行，不能只在表单中禁用输入。
- 现有版本历史可支持版本对比和回滚前查看，但没有审核历史。
- 实施前应明确：编辑是否必须复用 P0 Validator；若 Validator 失败，是否拒绝创建版本；编辑后的人工审核状态是否重置为 pending。不得仅靠前端校验代替服务端校验。

### 4.4 API / OpenAPI 及查询能力

- 当前 Batch 序列化返回 result_summary，但 OpenAPI 的 Batch 响应仍使用 GenericSingleEnvelope / GenericListEnvelope，没有完整显式 TestPointGenerationBatch Schema。
- TestPoint.content 在 OpenAPI 中为通用 object；核心 API 文档列出了冻结字段，但没有完整、可复用的 TestPointContent Schema。
- 当前批次列表无分页 / 筛选参数；批次下 TestPoint 列表无分页 / 搜索 / 类别 / 优先级筛选；没有跨批次的项目级 TestPoint 列表。
- 当前模型含 TestPoint.status=deleted 与 deleted_at，但没有删除 / 恢复 API。不得仅因数据库存在字段就自行开放删除按钮或推断恢复语义。
- API 需补齐真实 DTO、错误码、分页策略及人工审核事件契约，再生成 / 更新前端类型；不能由前端猜测字段。

### 4.5 已知生成质量差异，不得伪装成 UI 已解决

2026-12-17 的三阶段执行闭环审计指出：当前 G6 Validator 要求模型输出的 source_rule 与冻结原文完全一致，但尚未恢复 Legacy V1 中依据 requirement_id 由 Python 自动回填权威 source_rule 的行为；模型轻微改写原文可能导致校验失败和纠错重试。该问题属于 G6 生成 / Validator 执行契约，不是展示层问题。

本切片必须展示真实 Validator 诊断和权威规则映射，不得在前端静默改写生成内容。是否恢复 Python 权威 source_rule 回填，应作为独立 G6 执行链路修复评估，不与 UI 建设混为一谈。当前没有连接运行数据库核对实际启用 PromptVersion，因此不得宣称当前线上 Prompt 已完整继承 Legacy V1 的全部规则。

## 5. 权限基线

当前 Migration `0003_org_access` 已定义：

| 角色 | TestPoint 权限 |
|---|---|
| Owner | read / generate / update |
| Admin | read / generate / update |
| Test Lead | read / generate / update |
| Tester | read |
| Viewer | read |

- 所有现有 TestPoint API 均从服务端 Project 解析 organization_id，并执行权限校验；跨项目 / 跨组织资源查询应继续 fail closed，统一避免泄露资源存在性。
- 若用户批准恢复人工审核，建议新增独立 `test_point.review` 权限，默认授予 Owner / Admin / Test Lead；Tester / Viewer 保持只读。未获批准前不新增权限码或 Migration。
- 编辑权限 `test_point.update` 与审核权限应分离，不能默认让所有可编辑角色都拥有审核权。

## 6. G8-05 初始验收矩阵

| 编号 | 场景 | 通过标准 |
|---|---|---|
| TP-01 | 测试点中心入口 | 登录后导航可用；页面按当前项目上下文加载；项目切换后数据正确刷新 |
| TP-02 | 批次列表 | 显示 batch_no、状态、来源分析 / 需求版本、生成时间、测试点数量和可用质量摘要 |
| TP-03 | 批次详情 | 显示来源、执行状态、context revision / hash、Task 关联和 result_summary |
| TP-04 | 测试点列表 / 详情 | 展示 point_key、AI point_id、类别、标题、目标、覆盖、优先级和当前版本 |
| TP-05 | 需求规则追溯 | requirement_id 精确映射 business_rules.rule_id；source_rule 展示权威 rule_text；显示来源分析与冻结 revision，不使用后续变更覆盖历史 |
| TP-06 | 质量诊断 | 展示 Validator 名称 / 版本 / 结果、warning、parameterized_candidates、metrics 和生成数量；失败批次显示真实错误摘要 |
| TP-07 | 版本历史 | 显示每个不可变版本的内容、hash、change_source、change_summary、操作者与时间 |
| TP-08 | 版本化编辑 | 提交 expected_version_no；成功追加新版本；旧版本不变；409 后刷新当前版本，不静默覆盖 |
| TP-09 | 生成 / 再生成 | readiness 未放行时禁止提交；放行后使用最新 clarification revision 与 Idempotency-Key；再生成创建新 Batch，不覆盖历史 |
| TP-10 | 单条人工审核（待范围确认） | 若纳入：通过意见可选；驳回原因必填；审核事件持久化并可追溯 |
| TP-11 | 批量人工审核（待范围确认） | 若纳入：仅允许同一 Batch 的有效待审核资产；整批原子成功或失败；驳回原因必填 |
| TP-12 | 编辑与审核关系（待范围确认） | 若纳入：编辑创建新版本后按冻结规则重置为 pending；旧审核事件保留 |
| TP-13 | 历史记录 / 统计（待范围确认） | 若纳入人工审核：单条与批次历史可查询；审核状态统计与真实数据库一致；刷新后恢复 |
| TP-14 | RBAC / 租户隔离 | Owner / Admin / Test Lead 按授权读写；Tester / Viewer 只读；跨项目 / 跨组织返回 404 |
| TP-15 | 异常与并发 | 加载、空数据、网络失败、401 / 403 / 404 / 409 / 422 均有明确反馈；版本并发不覆盖 |
| TP-16 | 真实闭环 | 真实 API + PostgreSQL + Worker + React 浏览器完成生成、查看、追溯、编辑、人工审核和刷新恢复 |
| TP-17 | 禁止 AI Reviewer | 不引入 AI Reviewer、AI 审核状态或 AI 自动批准 / 驳回 |
| TP-18 | P1 边界 | 不把 test_point_validation_runs 持久化伪装成 P0；若确需纳入，先单独评估范围和 ADR |

以上矩阵是本轮基于现有 V2 API、冻结领域模型、Legacy V1 行为和用户既有产品要求形成的实施基线；新增审核数据模型与 API 必须先经 ADR 冻结。

## 7. 实施顺序

1. [x] 核对当前主线 HEAD、Slice 04-D 关闭证据和前端导航基线。
2. [x] 审查 TestPoint API、Asset Service、Generation Service、ORM / Migration、Validator、ResultWriter、OpenAPI、核心 API 契约、字段字典、RBAC 和现有集成测试。
3. [x] 对照 Legacy V1 审查人工审核、批量审核、版本编辑与历史记录行为。
4. [ ] 编写并冻结人工审核 / 历史事件 ADR；明确审核状态、事件、权限、批量事务和编辑重置规则。
5. [ ] 修订 TestPoint Batch / Content / Traceability / Review DTO 与 OpenAPI；必要时新增只读来源追溯接口。
6. [ ] 新增前向 Migration、审核 Service / API、审核历史与统计查询；不修改既有 Migration。
7. [ ] 新增 TestPoint API Client、页面路由和测试点中心工作区。
8. [ ] 实现批次、测试点、来源追溯、诊断、版本历史、编辑、人工审核与历史报告。
9. [ ] 执行 Backend 单测 / PostgreSQL HTTP 集成 / RBAC / 并发测试和 Frontend lint / typecheck / test / build。
10. [ ] 用户本机真实后端浏览器验收；更新本记录、PR-08 总记录与总计划，确认 CI 后再关闭 Slice 05。

## 8. 本轮审查结论

- V2 已有完整的生成基础和核心资产 API，不应重写 TestPointGenerationService、Worker、ResultWriter 或 0013 Migration。
- G8-05 的主要工作是建立 React 管理工作区，并补齐支撑管理中心的审核 / 历史 / 来源追溯 API 契约。
- V2 当前没有人工审核状态、审核事件、权限或 API；Legacy V1 曾有该流程，但其服务开关当前为 False。用户已明确要求关闭 AI Reviewer，但是否恢复人工审核及其是否作为 G7 用例生成门槛尚待确认；不得自行扩大范围。
- 当前 P0 Validator 结果已在 Batch.result_summary；P1 ValidationRun 仍保持 P1。
- 生成批次的 context_snapshot 已冻结但未直接暴露；必须设计可审计的只读追溯 DTO，避免使用当前最新澄清状态冒充历史生成输入。
- 编辑 API 当前不复用 TestPointContentValidator；必须在实施前冻结服务端编辑校验规则。
- 本轮为代码 / 契约静态审查与交付范围定义；尚未修改任何业务代码、ORM、Migration 或 OpenAPI，也未声称 G8-05 已开始功能实现。

## 9. 关键源码与正式契约

- API：`backend/app/api/test_points.py`
- Asset Service：`backend/app/test_points/assets.py`
- Generation Service：`backend/app/test_points/service.py`
- ORM：`backend/app/test_points/models.py`
- Validator：`backend/app/test_points/validator.py`
- ResultWriter：`backend/app/test_points/result_writer.py`
- HTTP / PostgreSQL 集成：`backend/tests/test_test_point_api_integration.py`
- Asset Service 测试：`backend/tests/test_test_point_assets.py`
- OpenAPI：`docs/openapi-v2.yaml`
- 正式字段字典：`docs/V2.0 字段级数据字典冻结.md`
- 核心 API 契约：`docs/V2.0 核心 API 契约与关键业务时序设计.md`
- G6 交付记录：`docs/implementation/PR-06-测试点生成与质量校验建设记录.md`
- Legacy V1 人工审核：`legacy-v1/core/testpoint_review_service.py`、`legacy-v1/database/repositories/test_point_repository.py`、`legacy-v1/tests/test_test_point_management_page.py`、`legacy-v1/tests/test_test_point_batch_history_page.py`
- 三阶段质量差异审计：`docs/audits/需求分析-测试点-测试用例生成链路新旧版本执行闭环审计.md`
