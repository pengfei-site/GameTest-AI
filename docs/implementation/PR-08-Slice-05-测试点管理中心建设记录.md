# PR-08 Slice 05：测试点管理中心建设记录

- 项目：GameTest AI V2.0.0
- 仓库：`pengfei-site/GameTest-AI`
- 基线分支：`refactor/v2.0.0-architecture`
- 审查基线 HEAD：`6c8b6b04119144ba15e96d27ab7ec7a392bd0d17`
- 阶段：PR-08 / G8-05
- 状态：**G8-05 / Slice 05 已完成验收并关闭（2026-12-18）：Backend / Frontend / Staging Compose CI 全部通过；用户已确认第二轮真实浏览器验收通过；G7 下游准入与快照绑定通过 PostgreSQL 集成测试。**
- 前置阶段：PR-08 / Slice 04-D「需求确认工作区」已于 2026-12-18 经用户真实后端双标签页验收确认关闭。
- 工作方式：继续直接在 `refactor/v2.0.0-architecture` 主线上实施，不创建额外功能分支。

## 1. 建设目标与既有范围

建设 React「测试点中心」，围绕项目与测试点生成批次组织资产，使测试人员能够查看、追溯、编辑、查看版本历史和再次生成测试点，并为后续 G8 测试用例中心提供可靠的 TestPoint 来源。

本切片初始业务范围：

1. 测试点生成批次管理：列表、详情、执行状态、来源分析与生成摘要。
2. 批次下测试点列表与单条详情。
3. 测试点到需求业务规则的来源追溯：`requirement_id`、规则 ID、权威规则原文及来源分析。
4. TestPoint 不可变版本历史与版本化编辑。
5. 从已成功需求分析发起生成；再次生成创建新的 Batch，不覆盖既有批次或历史资产。
6. 展示 Python Validator 质量诊断：结果、警告、参数化候选和指标。
7. 不建设人工审核 / AI Reviewer；测试点必须支持授权编辑、不可变版本历史与服务端校验。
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
| GET | `/projects/{project_id}/test-point-generation-batches/{batch_id}/source-context` | 批次冻结业务规则、确认问题与 revision 的只读追溯 DTO |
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

1. `frontend/src/App.tsx` 已开放「测试点中心」导航和 `/test-points` 路由。
2. `frontend/src/TestPointCenterPage.tsx` 已实现项目 / 批次 / 测试点选择、详情、Validator 诊断、来源规则追溯、版本历史与编辑表单。
3. `frontend/src/requirementApi.ts` 与需求页已封装 readiness 和生成 POST；Slice 04-D 的需求确认工作区可以按服务端 readiness 发起生成。
4. 需求页当前生成入口只获得 Batch / Task 标识，不提供完整批次列表、批次详情、TestPoint 资产浏览、来源追溯、版本历史或质量诊断工作区。
5. `frontend/src/testPointApi.ts` 已封装批次、测试点、来源上下文、版本历史和 PATCH API；`App.test.tsx` 已增加中心路由 / 导航测试。

## 4. 新旧能力差异与必须处理的缺口

### 4.1 人工审核：本阶段明确不建设

- **用户已确认的范围决定（2026-12-18）**：G8-05 暂时不添加人工审核功能；不建设 pending / approved / rejected 状态、审核意见、单条 / 批量审核 API、审核统计、审核事件表或审核历史 UI。
- AI Reviewer / AI 自动审核继续关闭；AI 生成与 Python Validator 保留。
- Legacy V1 的人工审核实现仅作为历史参考，不迁移到当前 V2，也不将其作为 G8-05 的隐含验收要求。
- 当前 V2 G7 TestCase 来源准入继续遵循已冻结契约：TestPoint active、当前版本 / hash 一致性及 Python Validator 检查；本阶段不增加 approved 前置条件，不修改 ADR-021 D06 或 G7 P0。
- **明确区分**：不提供人工审核，不代表不允许编辑。测试点编辑是本阶段必须实现的核心功能，详见 4.1.1。

### 4.1.1 编辑能力与下游使用规则

- 用户要求测试点生成后可以由授权用户编辑修改。
- 编辑必须走现有版本化 PATCH：提交 `expected_version_no`，成功后追加不可变 TestPointVersion 并更新当前版本投影；旧版本保留可追溯。
- 编辑接口必须在服务端执行与生成结果一致的结构 / 规则来源校验；不能仅依赖 React 表单校验，也不能让前端自行改写 `source_rule`。
- 编辑后的当前版本只有通过服务端 Validator、来源规则一致性和版本完整性检查，才能继续满足 V2 G7 当前的 TestCase 来源准入；不引入人工 approved 状态。
- 编辑与生成并发必须通过 expected_version_no / 409 处理；冲突后刷新当前版本，禁止静默覆盖。
- 编辑历史属于 TestPointVersion 版本历史与版本变更元数据，不得误称为人工审核历史。

### 4.2 来源规则追溯：可关联，但批次快照未由 API 直接返回

- TestPoint content 中的 `requirement_id` / `source_rule` 与不可变 Analysis 的 `analysis_result.business_rules[].rule_id / rule_text` 可建立精确关联。
- Batch API 已返回 analysis_id、document_id、document_version_id、clarification_revision、context_schema_version 和 context_sha256。
- Requirement Analysis API 返回不可变 analysis_result；Questions / Resolution Events API 可读取问题及历史事件。若展示确认上下文，必须按 Batch.clarification_revision 截断事件历史，不能用当前最新确认状态冒充生成时快照。
- **已实现**：新增 `GET /projects/{project_id}/test-point-generation-batches/{batch_id}/source-context`，仅返回冻结的业务规则、已确认问题、来源版本 hash 和 clarification revision；不直接暴露完整内部 context_snapshot。
- 前端按该 DTO 展示权威规则原文，并明确使用生成时冻结的来源，不读取后来更新的确认状态冒充历史输入。

### 4.3 编辑校验与版本历史

- 现有 PATCH 会锁定 TestPoint、比较 expected_version_no、追加 TestPointVersion 并更新 current-version 投影；冲突返回 409 RESOURCE_VERSION_CONFLICT。
- **已实现**：`TestPointAssetService.update_point()` 在追加版本前读取来源 Batch 的冻结 `context_snapshot`，重建整个批次的 TestPointCollection 并执行 `TestPointContentValidator`；校验失败返回 422 `TEST_POINT_CONTENT_VALIDATION_FAILED`，不写入版本。
- **已实现**：服务端拒绝修改 `point_id`（`TEST_POINT_ID_IMMUTABLE`）和批次级 `module`（`TEST_POINT_MODULE_IMMUTABLE`）；前端编辑表单只开放标题、目标、覆盖描述、类别和优先级。
- 现有版本历史可支持版本对比和回滚前查看，但没有审核历史。
- 用户已确认不建设人工审核，因此不存在审核状态重置逻辑。编辑已复用服务端 P0 Validator / 权威来源规则校验；若 Validator 或来源校验失败，拒绝创建新版本。前端表单校验仅用于交互提示，不替代服务端验证。

### 4.4 API / OpenAPI 及查询能力

- **列表排序修复（2026-12-18）**：批次下 active TestPoint 列表由 `TestPointAssetService.list_points()` 在 SQL 查询层按服务端 `point_key ASC` 排序；不依赖 `created_at`、UUID 或 React 页面排序。`point_key` 是服务端生成的稳定批次内身份，当前格式为固定宽度编号（如 `TP-0001`），字典序与编号升序一致。列表查询先执行数据库排序，再将结果返回 API；当前接口尚未实现分页，因此不存在页面内排序导致跨页顺序不一致的问题。后续引入分页时必须保持 SQL `ORDER BY point_key ASC` 位于数据库分页之前，并增加跨页顺序集成测试。

- 当前 Batch 序列化返回 result_summary，但 OpenAPI 的 Batch 响应仍使用 GenericSingleEnvelope / GenericListEnvelope，没有完整显式 TestPointGenerationBatch Schema。
- OpenAPI 已新增严格 `TestPointContent` Schema，并将 TestPoint、Version 和 VersionedContentUpdate 的 content 绑定到该 Schema；change_summary 限制为 500 字符。
- 当前批次列表无分页 / 筛选参数；批次下 TestPoint 列表无分页 / 搜索 / 类别 / 优先级筛选；没有跨批次的项目级 TestPoint 列表。
- 当前模型含 TestPoint.status=deleted 与 deleted_at，但没有删除 / 恢复 API。不得仅因数据库存在字段就自行开放删除按钮或推断恢复语义。
- 编辑请求 / 响应、422 校验错误与冻结来源上下文 DTO 已写入 OpenAPI；批次 / 测试点列表分页和筛选仍是后续缺口。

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
- 本阶段不新增 `test_point.review` 权限码；编辑继续使用现有 `test_point.update` 权限。
- 编辑权限 `test_point.update` 与审核权限应分离，不能默认让所有可编辑角色都拥有审核权。

## 6. G8-05 初始验收矩阵

| 编号 | 场景 | 通过标准 |
|---|---|---|
| TP-01 | 测试点中心入口 | 登录后导航可用；页面按当前项目上下文加载；项目切换后数据正确刷新 |
| TP-02 | 批次列表 | 显示 batch_no、状态、来源分析 / 需求版本、生成时间、测试点数量和可用质量摘要 |
| TP-03 | 批次详情 | 显示来源、执行状态、context revision / hash、Task 关联和 result_summary |
| TP-04 | 测试点列表 / 详情 | 按 `point_key` 编号升序展示；展示 point_key、AI point_id、类别、标题、目标、覆盖、优先级和当前版本 |
| TP-05 | 需求规则追溯 | requirement_id 精确映射 business_rules.rule_id；source_rule 展示权威 rule_text；显示来源分析与冻结 revision，不使用后续变更覆盖历史 |
| TP-06 | 质量诊断 | 展示 Validator 名称 / 版本 / 结果、warning、parameterized_candidates、metrics 和生成数量；失败批次显示真实错误摘要 |
| TP-07 | 版本历史 | 显示每个不可变版本的内容、hash、change_source、change_summary、操作者与时间 |
| TP-08 | 版本化编辑 | 提交 expected_version_no；成功追加新版本；旧版本不变；409 后刷新当前版本，不静默覆盖 |
| TP-09 | 生成 / 再生成 | readiness 未放行时禁止提交；放行后使用最新 clarification revision 与 Idempotency-Key；再生成创建新 Batch，不覆盖历史 |
| TP-10 | 编辑校验 | 服务端校验结构、权威来源规则和 Validator；非法内容返回明确错误，不创建版本 |
| TP-11 | 编辑版本历史 | 编辑追加不可变版本；旧版本保留；展示操作者、时间、变更摘要和内容 |
| TP-12 | 并发编辑 | expected_version_no 过期返回 409；刷新后展示服务端当前版本，不静默覆盖 |
| TP-13 | 编辑后下游准入 | 编辑后的当前版本通过服务端 Validator / 来源规则校验后，继续满足现有 G7 来源准入；不要求人工 approved |
| TP-14 | RBAC / 租户隔离 | Owner / Admin / Test Lead 按授权读写；Tester / Viewer 只读；跨项目 / 跨组织返回 404 |
| TP-15 | 异常与并发 | 加载、空数据、网络失败、401 / 403 / 404 / 409 / 422 均有明确反馈；版本并发不覆盖 |
| TP-16 | 真实闭环 | 真实 API + PostgreSQL + Worker + React 浏览器完成生成、查看、追溯、编辑、版本历史和刷新恢复；不包含人工审核 |
| TP-17 | 禁止 AI Reviewer | 不引入 AI Reviewer、AI 审核状态或 AI 自动批准 / 驳回 |
| TP-18 | P1 边界 | 不把 test_point_validation_runs 持久化伪装成 P0；若确需纳入，先单独评估范围和 ADR |

以上矩阵是本轮基于现有 V2 API、冻结领域模型和用户已确认范围形成的实施基线；本阶段不新增人工审核数据模型或 API。

## 7. 实施顺序

1. [x] 核对当前主线 HEAD、Slice 04-D 关闭证据和前端导航基线。
2. [x] 审查 TestPoint API、Asset Service、Generation Service、ORM / Migration、Validator、ResultWriter、OpenAPI、核心 API 契约、字段字典、RBAC 和现有集成测试。
3. [x] 对照 Legacy V1 审查历史能力，确认本阶段仅迁移版本编辑 / 历史所需行为，不迁移人工审核。
4. [x] 确认本阶段不建设人工审核；保留编辑、版本历史和服务端校验能力，不新增审核 Migration / API / RBAC。
5. [x] 新增冻结来源追溯 DTO；补齐 `TestPointContent` / 编辑请求 / 响应 / 422 校验错误 OpenAPI 契约。
6. [ ] 不新增人工审核 Migration / Service / API；仅在现有编辑模型无法满足版本 / 校验要求时评估最小必要的前向 Migration。
7. [x] 新增 TestPoint API Client、`/test-points` 路由和首轮测试点中心工作区。
8. [~] 已实现批次、测试点、来源追溯、诊断、版本历史和可编辑工作区；搜索 / 组合筛选、来源诊断和失败重试已通过用户真实浏览器验收；版本历史完整展示、编辑成功 / 422 / 409、RBAC 和 G7 下游准入自动化验收正在补齐；不实现人工审核。
9. [~] Frontend CI #50279243419 Success：lint / typecheck / 46 tests / format / build / Vite smoke / Chromium auth smoke 全通过；Backend CI #50279415319 的 Ruff / Mypy / Alembic / Unit + PostgreSQL HTTP 集成 / DB-14 已通过，Docker Worker Recovery E2E 仍在执行；Staging Compose Validation #50279415401 Success。
10. [~] 用户已完成管理工作区第一轮真实浏览器验收；第二轮编辑 / 冲突 / 权限 / 下游准入的 CI 与真实浏览器验收尚未完成，全部证据齐备后再关闭 Slice 05。

## 8. 本轮审查结论

- V2 已有完整的生成基础和核心资产 API，不应重写 TestPointGenerationService、Worker、ResultWriter 或 0013 Migration。
- G8-05 的主要工作是建立 React 管理工作区，并补齐批次 / 内容 / 来源追溯契约、服务端编辑校验和版本历史能力；人工审核明确不在范围内。
- 用户已明确决定暂不建设人工审核；不新增审核状态、事件、权限、API 或 Migration，也不改变 G7 当前来源准入规则。
- 当前 P0 Validator 结果已在 Batch.result_summary；P1 ValidationRun 仍保持 P1。
- 生成批次的 context_snapshot 已冻结；只读 source-context DTO 已实现，避免使用当前最新澄清状态冒充历史生成输入。
- 编辑 API 已复用 TestPointContentValidator，并以整个批次为校验单位，覆盖来源规则精确匹配、字段结构和批次内 point_id 唯一性。
- 本轮已完成首轮业务实现，修改范围为 Asset Service、TestPoint API、相关测试、OpenAPI 和 React 工作区；未修改 ORM / Migration，不新增审核数据模型。CI 证据：Backend [#50270378898](https://github.com/pengfei-site/GameTest-AI/actions/runs/50270378898)、Frontend [#50271540705](https://github.com/pengfei-site/GameTest-AI/actions/runs/50271540705)、OpenAPI [#50269928297](https://github.com/pengfei-site/GameTest-AI/actions/runs/50269928297)、Staging Compose [#50271540745](https://github.com/pengfei-site/GameTest-AI/actions/runs/50271540745)、Shell [#50271540740](https://github.com/pengfei-site/GameTest-AI/actions/runs/50271540740) 均 Success。真实用户浏览器验收尚未执行，不宣称 Slice 05 已关闭。

## 9. 本轮增量修复记录（2026-12-18）

### 测试点列表按编号升序

- 现象：用户提供的批次列表 API 响应中，`data` 数组的 `point_key` 顺序为 `TP-0025`、`TP-0015`、`TP-0016` 等，确认乱序发生在服务端返回数据，而非 React 渲染阶段。
- 根因：`backend/app/test_points/assets.py` 的 `TestPointAssetService.list_points()` 原先按 `created_at, id` 排序，生成写入时间相同或不代表业务编号顺序时，不能保证编号升序。
- 修复：查询改为 `.order_by(TestPoint.point_key.asc())`，由 PostgreSQL 在返回 API 前排序；未改动 `point_key`、AI `point_id`、版本内容、生成数据或前端排序逻辑。`point_key` 是服务端身份，不与内容字段 `point_id` 混用。
- 回归测试：在 `backend/tests/test_test_point_assets.py` 增加 SQL 查询契约测试，检查列表 SQL 明确包含 `ORDER BY test_points.point_key ASC`，并拒绝旧的 `created_at` 排序。该测试验证数据库查询层承担排序，不以模拟数据的返回顺序冒充数据库执行结果。
- 数据库 / API 影响：无 Schema、Migration、响应字段或路由变化；无分页参数，当前列表在单条 SQL 中完整排序后返回。
- 验收状态：Backend CI 已由用户确认通过；用户已在本机完成 API 重建与真实浏览器刷新验收，确认测试点列表按 `TP-0001` 至 `TP-0029` 升序显示，数量与编号保持不变，编辑保存及刷新后排序稳定。该验收仅关闭本节排序修复，不代表 G8-05 整体关闭。

## 10. 关键源码与正式契约

- API：`backend/app/api/test_points.py`
- React 页面：`frontend/src/TestPointCenterPage.tsx`
- React API Client：`frontend/src/testPointApi.ts`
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


## 11. 本机排序验收补记（2026-12-18）

- 用户已确认本机验收通过：拉取主线最新提交、仅重建 API 服务后，真实浏览器刷新原批次，测试点按服务端 `point_key ASC` 顺序展示。
- 验收覆盖：编号升序、数量不变、编号不变、编辑保存后位置不变、刷新后仍保持升序。
- 本次只验收测试点列表排序修复；G8-05 仍需继续完成管理工作区异常交互、筛选能力及完整验收矩阵，不提前关闭 Slice 05。
- 下一步实施：先保留现有服务端编辑校验与不可变版本逻辑，避免重复重写；继续补齐工作区批次 / 测试点筛选、详情诊断信息及来源 / 版本加载异常反馈，并增加对应前端交互测试。


## 12. 管理工作区缺口补齐（2026-12-18）

### 本轮实现范围

- 测试点列表新增关键词搜索，覆盖服务端编号 `point_key`、内容标识 `point_id`、标题、模块、需求规则 ID 和测试目标。
- 新增测试类别与优先级组合筛选，显示当前匹配数 / 批次总数；无匹配结果时显示明确空态，并可一键清除筛选。
- 筛选仅作用于当前已加载批次数据，不改变服务端数据、测试点编号、排序或 API 请求契约。项目与生成批次仍通过既有选择器切换。
- 新增批次冻结来源诊断区，展示分析、需求文档与版本、澄清修订号、上下文结构版本、需求版本 SHA-256、冻结上下文 SHA-256，以及本批次已确认问题和结论。
- 来源上下文和版本历史加载失败时分别展示错误原因与独立重试入口；来源查询成功但未找到当前测试点关联规则时，明确提示规则缺失，不伪造来源匹配。
- 保留原有编辑服务端校验、乐观版本号、冲突后刷新、不可变版本追加机制；本轮没有改变编辑 API、后端校验或数据库结构。

### 自动化测试

- 新增 `frontend/src/TestPointCenterPage.test.tsx`：
  - 关键词、测试类别、优先级组合筛选与清除筛选。
  - 来源上下文失败后的独立重试与确认问题详情恢复。
  - 版本历史失败后的独立重试与历史版本恢复。
- 本轮验证状态：源码、样式、测试和本文档已提交；Vitest、TypeScript、ESLint、Prettier、Vite build 及 GitHub Frontend CI 结果待本轮 CI 回报，不提前标记通过。
- 本轮不涉及 API / OpenAPI / Migration 变更，不需要数据库迁移。

### 验收边界

- 关键词筛选针对当前批次已加载数据执行；当前列表接口未分页，因此不会出现跨页遗漏。未来若引入服务端分页，需将筛选条件纳入查询契约，并增加跨页一致性测试。
- 真实浏览器需验收：切换项目 / 批次后筛选仍可正常使用；搜索和类别 / 优先级组合结果正确；无结果时可清除；来源与版本接口失败时重试可恢复；筛选切换不改变服务端编号与顺序。
- G8-05 尚未整体关闭，仍需完成真实浏览器回归和剩余验收矩阵。


### CI 验证补记（2026-12-18）

- Frontend CI：[#50276935051](https://github.com/pengfei-site/GameTest-AI/actions/runs/50276935051) Success。
- 检查结果：ESLint、TypeScript typecheck、Vitest（8 个测试文件 / 43 个测试全部通过）、Prettier format、Vite production build、开发服务器 smoke test、Chromium 认证生命周期 smoke 全部通过。
- CI 自动格式化提交：`d545ffe06fd915e67448c3e5c75d7465b440dd19`（`style: format frontend sources`），已进入当前主线。
- Staging Compose Validation：[#50276934938](https://github.com/pengfei-site/GameTest-AI/actions/runs/50276934938) 在本补记时已通过 Compose / Caddy 验证及后端、生产 Web 镜像构建，PostgreSQL 角色 / Migration / ACL 验证仍在执行；不将其提前记为 Success。


## 13. 第一轮管理工作区真实验收与版本历史补齐（2026-12-18）

### 13.1 用户真实浏览器验收

用户已明确确认本轮本地验收通过，覆盖此前交付的管理工作区能力：

- 搜索测试点并按测试类别、优先级组合筛选。
- 清除筛选后恢复完整列表。
- 查看批次冻结来源诊断和已确认需求问题。
- 来源上下文请求失败后可独立重试并恢复。
- 版本历史请求失败后可独立重试并恢复。
- 筛选仅改变可见集合，不改变服务端 `point_key` 编号及排序。

本次验收只确认上述第一轮范围，不代表 TP-01 至 TP-18 全部完成，也不代表 G8-05 已关闭。

### 13.2 后续代码审查发现的版本历史展示缺口

对照 TP-07 / TP-11，发现原版本详情虽显示版本号、标题、测试目标和 SHA-256，但未完整呈现不可变版本内容，也未展示创建者标识、变更来源和修改说明的完整元数据。因此仅能确认“存在版本记录”，还不足以让测试人员独立审阅历史版本。

本次补齐：

- 版本列表明确标识当前版本，避免将当前投影与历史版本混淆。
- 选中版本后展示完整不可变内容：module、point_id、requirement_id、category、title、test_objective、coverage_description、priority、source_rule。
- 展示版本来源、created_by（以创建者 ID 原样呈现，不伪造用户显示名）、change_summary、created_at 和 content_sha256。
- 历史版本只读展示，不提供覆盖旧版本或回写历史的入口。
- 新增页面回归测试，覆盖创建者 ID、来源规则原文、覆盖描述、版本摘要和当前版本标记。

本次只涉及 React 展示、样式和前端测试，不修改 API、数据库 Schema、Migration、版本存储或服务端编辑校验；未引入人工审核功能。

### 13.3 当前验证边界

- 第一轮搜索 / 筛选 / 来源诊断 / 重试：用户真实浏览器验收通过。
- 版本历史完整展示：代码与自动化测试已补齐，等待 Frontend CI 结果及用户本地回归。
- 编辑成功、服务端 422 拒绝、409 并发冲突恢复、RBAC / 租户隔离、编辑后 G7 下游准入和完整 API + PostgreSQL + Worker 闭环：仍按 TP-08 至 TP-16 逐项验收，不提前标记通过。
- Staging Compose Validation run `50276934938` 后续已结束，结论为 Success；该结果不替代用户本机真实浏览器验收。


## 14. 编辑、冲突恢复、RBAC 与 G7 下游准入补齐（2026-12-18）

### 14.1 编辑冲突恢复的前端缺口与修复

复核发现 PATCH 返回 409 后，页面虽然会 invalidate 测试点与版本历史查询，但 `point` 对象刷新会触发编辑初始化 effect，覆盖用户尚未提交的草稿并关闭编辑器。因此旧实现实际上没有提供可用的冲突恢复体验。

本次修复：

- 409 到达时先标记冲突，再刷新服务端测试点当前版本与版本历史。
- 冲突期间保留用户草稿和修改说明，不自动覆盖。
- 明确展示服务器最新版本号及最新标题，供用户比较。
- 提供“放弃草稿并载入最新版本”和“保留草稿并基于最新版本重试”两个明确动作。
- 用户选择保留草稿后，下一次 PATCH 使用刷新后的 `current_version_no`，仍由服务端 Validator 再次校验；不自动重放请求，也不静默覆盖。

### 14.2 前端编辑交互自动化覆盖

新增页面测试覆盖：

- 合法编辑成功：请求携带当前 `expected_version_no`、编辑内容与修改说明；成功后详情更新并展示新的 user_edit 当前版本。
- 422 服务端校验拒绝：显示服务端错误，保留用户输入，版本历史不重新加载，不产生新版本。
- 409 并发冲突：模拟服务端当前版本已前进；页面保留草稿、展示新版本，用户明确选择后以新版本号重试；成功追加下一版本。

### 14.3 PostgreSQL HTTP 集成与服务端权限

扩展 `test_test_point_api_http_readiness_generation_and_versioned_edit_flow`：

- 增加空标题结构校验失败的 HTTP 422 场景，断言返回 Validator 失败报告，且版本仍只有 V1。
- 并发编辑继续通过两个独立 HTTP PATCH 竞争同一 `expected_version_no`，必须恰好一个 200、一个 409；冲突返回服务端当前版本号，历史只追加一个新版本。
- 增加只读成员的 TestPoint GET / versions 成功与 PATCH 失败验证；被拒绝的编辑不能追加版本。
- 直接核验 Migration 0003 的系统角色权限矩阵：Owner / Admin / Test Lead 拥有 `test_point.read` 与 `test_point.update`；Tester / Viewer 仅拥有 `test_point.read`。
- 保持跨项目 / 跨组织资源访问 404 的既有集成覆盖。

### 14.4 编辑后 G7 下游准入

增加真实 PostgreSQL G7 服务层闭环：

1. 通过 TestPoint HTTP PATCH 完成并发编辑，当前投影指向 V2。
2. 对编辑后当前版本执行真实 `TestCaseGenerationService.inspect_source()`，断言它通过冻结需求规则 Validator、版本号 / 内容投影一致性及 SHA-256 检查。
3. 在同一 PostgreSQL 事务中使用 G7 `create_snapshots()` 创建不可变来源快照；集成测试使用独立测试批次 ID / 高位批次号，不消耗后续既有 G7 Batch 编号分配用例。
4. 重新读取 PostgreSQL，断言 G7 Snapshot 的 `source_test_point_version_id`、`content_snapshot` 和 `content_sha256` 均绑定编辑后的当前版本，而不是旧 V1。
5. 将集成测试种子 V1 的内容哈希改为真实规范化 SHA-256，避免使用伪造哈希作为 G7 准入输入。

该验收遵循既有 G7 契约：active TestPoint、当前版本 ID / 版本号 / 内容投影一致、不可变版本哈希正确、冻结需求来源通过 Python Validator。没有增加人工 approved 状态，也没有修改 ADR-021 D06 / G7 P0。

### 14.5 当前验收边界

- 已通过：第一轮管理工作区真实浏览器验收（搜索、组合筛选、来源诊断、失败重试）。
- 已通过 Frontend CI #50279243419：版本历史完整展示与前端 200 / 422 / 409 交互测试（8 files / 46 tests）。
- Backend CI #50279415319：**Success**。Ruff / Mypy / Alembic / Unit + PostgreSQL HTTP 集成 / DB-14 全部通过；包含 PostgreSQL HTTP 422、并发 200 / 409、只读 RBAC、系统角色权限矩阵、编辑后 G7 Snapshot 准入，以及 Docker Worker container restart recovery E2E（Success）。
- Staging Compose Validation #50279415401 已通过（Compose / Caddy / 镜像构建 / PostgreSQL ACL / 备份恢复 / Web smoke）。
- 用户已确认第二轮真实浏览器验收通过：编辑成功、服务端 422 错误提示与草稿保留、409 冲突后草稿保留 / 服务端最新版本刷新 / 用户明确选择基于新版本重试。
- RBAC 验收边界：CI 已验证系统角色权限矩阵、只读用户 GET / versions 可读与 PATCH 被拒绝；本次用户浏览器验收不等同于生产环境五种角色账号逐一登录演练，后者不列为 G8-05 关闭阻断项。
- 未修改 API 路由契约、数据库 Schema、Migration、数据卷或人工审核范围。


## 15. 最终验收与关闭记录（2026-12-18）

### 15.1 最终 CI 结果

以下均为 GitHub Actions 实际最终状态，三个 workflow 的相关 job 均为 completed / success：

- **Backend CI** [#50279415319](https://github.com/pengfei-site/GameTest-AI/actions/runs/50279415319)：Success。Ruff format、Ruff、Mypy、Alembic 空库升级、Unit / API smoke、PostgreSQL HTTP 集成、DB-14 非空 PostgreSQL migration matrix，以及 Docker Worker container restart recovery E2E 全部通过；其中 Worker restart recovery E2E 不再处于执行中。
- **Frontend CI** [#50279243419](https://github.com/pengfei-site/GameTest-AI/actions/runs/50279243419)：Success。8 个测试文件 / 46 个测试通过；ESLint、TypeScript typecheck、Prettier、Vite production build、开发服务器 smoke 与 Chromium authentication lifecycle smoke 全部通过。
- **Staging Compose Validation** [#50279415401](https://github.com/pengfei-site/GameTest-AI/actions/runs/50279415401)：Success。Docker Compose / Caddy 配置验证、Backend / Web 镜像构建、PostgreSQL roles / migrations / ACL、备份与隔离恢复、hardened Web smoke 全部通过。该 workflow 是 CI 环境验证，不代表真实 VPS 已部署或生产 RPO / RTO 演练已完成。

### 15.2 第二轮用户真实浏览器验收

用户已明确确认第二轮本地浏览器验收通过，覆盖：

- 正常编辑并保存，创建新版本；旧版本继续保留且可查看。
- 输入服务端不接受的内容，收到 422 错误反馈；编辑草稿保留，历史版本不产生错误追加。
- 两个浏览器标签页基于同一旧版本并发编辑：先提交的一方成功；后提交的一方收到 409。
- 409 后页面刷新服务端最新版本，同时保留本地草稿；用户可以明确选择放弃草稿，或保留草稿并基于最新版本号重试；没有静默覆盖或自动重放。

该用户验收与 Frontend CI 页面自动化测试相互补充；PostgreSQL HTTP 集成测试则验证服务端版本并发、422 和 RBAC 行为。

### 15.3 G7 下游准入验证边界

- Backend CI 中的 PostgreSQL 集成测试真实调用 G7 `TestCaseGenerationService.inspect_source()`，确认编辑后的当前 TestPoint 版本通过来源规则、当前版本投影与 SHA-256 准入校验。
- 测试进一步调用 `create_snapshots()` 创建来源快照，并重新从 PostgreSQL 读取，核对快照绑定编辑后的版本 ID、内容和 hash。
- 这验证的是 G7 下游来源准入和不可变快照绑定，不代表本项测试调用了 AI 模型完成实际用例生成；G7 前端生成工作区中的快照可视化验收仍属于后续工作范围。

### 15.4 Slice 05 关闭结论

G8-05 / PR-08 Slice 05 的本轮交付范围、自动化验证和用户浏览器验收均已完成，**本切片正式关闭**。后续不回头扩展本切片，也不增加人工审核 / AI Reviewer / approved 状态。

未纳入本次关闭结论的事项保持原边界：真实 VPS 部署与生产 HTTPS 联合验收、生产账号逐角色登录演练、G7 前端生成工作区中的实际生成及快照展示，均由各自后续阶段或既有实施记录跟踪。本次未修改 API 路由契约、数据库 Schema、Migration、数据卷或 ADR-021 D06 / G7 P0。
