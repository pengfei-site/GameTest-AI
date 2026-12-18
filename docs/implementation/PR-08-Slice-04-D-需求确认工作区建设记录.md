# PR-08 Slice 04-D：需求分析确认工作区建设记录

- 项目：GameTest AI V2.0.0
- 仓库：`pengfei-site/GameTest-AI`
- 基线分支：`refactor/v2.0.0-architecture`
- 工作方式：直接在 `refactor/v2.0.0-architecture` 主线提交，不另建功能分支。
- 阶段：PR-08 / Slice 04-D
- 状态：**已完成并通过验收**。前端自动化 / Mock 浏览器验收、隔离环境真实 DeepSeek Provider + PostgreSQL E2E、用户本机真实后端双标签页浏览器验收均已通过；本切片关闭。
- 范围原则：不改造 Prompt；不启用 AI Review / Reviewer；不重建已经存在的后端澄清事件和测试点生成准入机制。

## 1. 本轮基线核对结论

已直接检查目标分支中的前后端目录、关键源码和 PR-04 / PR-06 实施记录。

### 1.1 后端已存在的能力

1. PR-04 已建立 `RequirementQuestion` 与追加式 `QuestionResolutionEvent`。
2. `backend/app/api/requirements.py` 已提供：
   - 查询分析的问题列表；
   - 查询单个问题的澄清事件历史；
   - 追加 `resolved / revised / reopened` 事件；
   - 通过 `expected_clarification_revision` 处理并发冲突。
3. PR-06 已实现测试点生成 readiness 与服务端 P0 Gate：
   - 从数据库读取问题及其最新澄清事件；
   - 只有最新事件为 `resolved` 或 `revised` 且存在非空 `resolution_text` 才视为已解决；
   - 缺少有效确认、最新事件为 `reopened` 或确认文本为空时，拒绝生成并返回 `409 UNRESOLVED_QUESTIONS`；
   - 生成服务在事务内锁定 Analysis 并校验 clarification revision，避免只依赖前端 readiness 结果；
   - 门禁失败不得创建 Batch、AITask、OutboxEvent 或 IdempotencyRecord。
4. 本切片不重复实现上述后端领域模型、事件 API 或 P0 Gate；仅在前端联调和测试暴露真实缺陷时做最小修复。

### 1.2 OpenAPI 契约核对与修正

只读对照后端序列化结果后，发现 OpenAPI 的 Question / ResolutionEvent 契约有字段偏差，已在本轮同步修正：

1. Question 实际响应包含 `question_no`、可空的 `question_key`、`question_text`、可空的 `source_text`、`current_status` 和 `latest_event`；旧契约错误地要求不存在的 `content` 字段，并漏掉 `question_no`。
2. ResolutionEvent 实际响应包含 `resolution_text`、`comment`、`actor_user_id` 和 `created_at`；旧契约漏掉 `comment`，且没有将必返的 `actor_user_id` 列为 required。
3. Readiness blockers 目前只会返回 `ANALYSIS_NOT_READY` 或 `UNRESOLVED_QUESTIONS`，后者可带 `question_ids`；契约现已给出明确结构，不再使用任意对象。

本次仅修正 OpenAPI 描述，不改变后端响应或业务行为。前端 TypeScript DTO 必须以修正后的契约和真实 API 响应为准。

### 1.3 当前前端缺口

1. `frontend/src/RequirementsPage.tsx` 已支持需求文档、版本、文件上传、AI 配置选择、发起需求分析、分析任务状态刷新和分析结果展示。
2. `frontend/src/requirementApi.ts` 已增加 Questions、Resolution Events、Readiness 和 TestPoint Generation Batch 请求封装。
3. `RequirementClarificationWorkspace` 已接入已完成的分析详情，提供问题列表、来源原文、确认 / 修订 / 重新打开、事件历史和 409 刷新。
4. 已接入服务端 readiness、最新 clarification revision 和测试点生成幂等请求；测试点中心和任务中心仍属于后续 Slice。

## 2. 本切片目标

在现有需求分析结果页面中补齐可持久化的需求澄清工作区，并将其与既有测试点生成 readiness / P0 Gate 接通。

业务流程：

`需求分析完成 → 查看待确认问题 → 逐项确认 / 修订 / 重新打开 → 刷新后恢复确认记录 → 查询生成准入状态 → 允许发起测试点生成或明确阻断`

## 3. 实施范围

### 3.1 前端 API

在 `frontend/src/requirementApi.ts` 增加与现有 OpenAPI / 后端路由一致的类型和请求函数：

- [x] 查询 Analysis 的 Questions；
- [x] 查询单个 Question 的 Resolution Events；
- [x] 追加 Resolution Event；
- [x] 查询 Analysis 的 TestPoint Generation Readiness；
- [x] 在 readiness 允许时创建 TestPoint Generation Batch。

不得在前端自行推断“已确认”；必须以服务端返回的最新事件和 readiness 为准。

### 3.2 需求确认工作区

在 `RequirementsPage` 的已完成分析详情区域中增加：

- [x] 分析结果与待确认问题分区；
- [x] 问题文本、来源文本、当前确认状态、最新确认说明；
- [x] 逐项填写确认说明并提交；
- [x] 支持按现有 API 契约执行 `resolved`、`revised`、`reopened`；
- [x] 展示历史事件和 revision；
- [x] 提交成功后重新读取 Questions、Events、Analysis 与 Readiness；
- [x] 处理 409 revision conflict：提示数据已变化并刷新服务端状态，不静默覆盖。

确认记录必须由后端持久化。刷新页面、切换项目或重新进入分析时，页面必须重新读取服务端状态。

### 3.3 测试点生成准入联动

- [x] 页面展示服务端 readiness 的状态和阻断原因；
- [x] 存在未确认问题时禁用生成入口，并列出阻断问题；
- [x] readiness 允许时开放生成入口；
- [x] 发起生成时传入 readiness 返回的最新 `expected_clarification_revision` 和幂等键；
- [x] 即使前端状态过期，仍由后端 P0 Gate 做最终裁决；
- 不创建或引入 AI Reviewer、人工审核状态或审核记录。

## 4. 验收矩阵

| 编号 | 场景 | 通过标准 |
|---|---|---|
| CLAR-01 | 分析完成且存在待确认问题 | 页面加载问题列表并显示未确认状态 |
| CLAR-02 | 提交 resolved | 事件持久化；重新查询后状态和确认文本一致 |
| CLAR-03 | 提交 revised | 事件持久化；最新事件生效 |
| CLAR-04 | reopened | 最新事件变为 reopened，readiness 重新阻断 |
| CLAR-05 | 页面刷新 / 重新进入 | 从 API 恢复问题与事件历史，不依赖前端内存 |
| CLAR-06 | revision 冲突 | 返回 409 后刷新状态并提示用户，不覆盖其他人的确认 |
| GATE-01 | 存在 pending / rejected / deferred / needs-more-information 或无有效确认事件 | readiness 阻断；生成 API 返回 409；无生成副作用 |
| GATE-02 | 所有问题均有效确认 | readiness 允许；可创建生成批次 |
| GATE-03 | readiness 查询后问题被 reopened | 旧 revision 生成请求被拒绝，不绕过服务端 Gate |
| GATE-04 | 无待确认问题 | 按后端既有规则允许生成 |
| UX-01 | 无问题、加载中、请求失败、无权限 | 页面状态明确，不展示虚构成功状态 |

## 5. 非目标

- Prompt / Schema 改造或迁移。
- AI Review、AI Reviewer、人工审核工作流。
- 重建 RequirementQuestion / QuestionResolutionEvent 数据模型或迁移。
- 重写 TestPointGenerationService 的 P0 Gate。
- PR-07 测试用例生成。
- 任务中心 / SSE、Staging VPS / HTTPS 发布。
- 任何不必要的架构重构。

## 6. 实施顺序

1. [x] 对照后端序列化结果修正 `docs/openapi-v2.yaml`，冻结 Question / ResolutionEvent / Readiness DTO 字段。
2. 实现前端 API 封装及单元测试。
3. 实现问题列表、确认编辑、事件历史和冲突处理。
4. 接入 readiness 展示与测试点生成请求。
5. 增加前端组件 / API 测试，覆盖 CLAR-01～UX-01。
6. [x] 执行 Frontend lint、typecheck、test、format、build 和 Chromium 浏览器 Mock API 验收。
7. [x] 执行后端澄清 / readiness / 生成 Gate 现有回归；Backend CI 通过；隔离 E2E 环境真实 DeepSeek Provider、PostgreSQL 持久化及 API / Worker 验收通过。
8. [x] 更新本记录、PR-08 实施记录和总计划状态；真实后端双浏览器会话验收通过后，Slice 04-D 正式关闭。

## 7. 当前进度

- [x] 只读核对后端澄清事件 API 与测试点生成 Gate 已存在。
- [x] 只读核对前端需求分析页面缺少澄清与 readiness 联动。
- [x] 在主线建立本实施记录；后续代码与文档均直接提交到 `refactor/v2.0.0-architecture`。
- [x] 核对并修正 OpenAPI DTO / API 响应字段。
- [x] 实现前端 API 封装与组件测试（11 项组件测试；Frontend 总计 38 项通过）。
- [x] 实现需求确认工作区并接入需求分析详情。
- [x] 接入 readiness 与测试点生成入口。
- [x] 前端 lint / typecheck / test / format / build / Chromium Mock API 浏览器 smoke。
- [x] 主线 Backend CI、PostgreSQL Role Isolation Drill、Frontend CI、Staging Compose Validation、Shell Script Line Endings 均通过。
- [x] 隔离 E2E 环境真实后端数据库 / Worker 联调及真实双标签页浏览器验收。
- [x] 无待确认问题、分析未成功、403 权限拒绝、确认提交 401 / 404 / 422、生成 409 等边界测试。
- [ ] 后续增强（非 04-D 关闭门槛）：Readiness 查询失败、网络断连、事件历史加载失败 / 重试等故障注入测试。
- [x] 04-D 全量验收及阶段交接。

## 9. 当前验收证据与未关闭范围

### 9.1 已通过的实现与 CI

- 前端代码：`requirementApi.ts`、`RequirementClarificationWorkspace.tsx`、`RequirementsPage.tsx` 和配套 CSS 已提交主线。
- 组件测试：RequirementClarificationWorkspace 共 11 项；覆盖待确认阻断、确认后生成、确认事件 409、重新打开、无问题生成、403 权限拒绝、生成 409、分析状态，以及确认提交 401 / 404 / 422。
- Frontend CI：[50248361533](https://github.com/pengfei-site/GameTest-AI/actions/runs/50248361533) Success：6 个测试文件 / 38 tests passed；lint、typecheck、format、build、Vite smoke 均通过。
- Chromium 浏览器 smoke（同一 Frontend CI）：模拟 409 并发冲突，验证页面刷新最新 revision、二次修订、生成请求携带最新 revision 与 Idempotency-Key、刷新后历史事件恢复。
- Backend CI：[50250456477](https://github.com/pengfei-site/GameTest-AI/actions/runs/50250456477) Success：203 passed、2 skipped；DB-14 migration matrix、Docker Worker Recovery、G7 指定任务崩溃 / 恢复、本地 E2E 脚本语法检查和 3 项脚本 helper 单测均通过。
- PostgreSQL 16.16 Role Isolation Drill：[50250456331](https://github.com/pengfei-site/GameTest-AI/actions/runs/50250456331) Success。
- Staging Compose Validation：[50249620382](https://github.com/pengfei-site/GameTest-AI/actions/runs/50249620382) Success；Shell Script Line Endings：[50250456419](https://github.com/pengfei-site/GameTest-AI/actions/runs/50250456419) Success。

### 9.2 验收边界

Chromium smoke 使用 Playwright route mock，仅作为自动化 UI 回归证据；真实后端验收已另行完成：用户在本机隔离 E2E 环境运行真实 DeepSeek Provider / PostgreSQL / API / Worker 流程，并明确确认 React 真实后端双标签页浏览器验收通过。Staging Compose Validation 仍只代表 Compose 配置验证，不代表 VPS / Staging 已部署；Staging 部署不属于本 Slice 04-D 关闭条件。

### 9.3 最终验收结论与后续边界

1. **真实 Provider / Worker / PostgreSQL 验收已完成**：用户本机运行 `python scripts/local_provider_e2e.py`，真实 DeepSeek 分析任务最终 `succeeded`；生成 1 条待确认问题；确认事件写入 PostgreSQL；revision 从 0 增至 1；旧 revision 写入返回 409；readiness 阻断解除；AITask / Attempt / Outbox / IdempotencyRecord 一致。
2. **真实后端浏览器验收已完成**：用户明确确认本节第 6.1 节的浏览器验收通过。覆盖初始确认历史与 revision 恢复、两个独立标签页同时读取 revision 1、标签页 A 修订后 revision 变为 2、标签页 B 的旧 revision 写入收到 409 并刷新为 revision 2、历史持久化及 readiness / 生成入口一致性。
3. readiness 查询失败、网络断连、事件历史加载失败 / 重试等故障注入场景未作为本次用户确认的验收项执行；保留为后续韧性测试增强项，不阻止本切片按既定业务验收矩阵关闭。
4. 生成任务创建后的完整任务追踪属于后续 AI Task Center / TestPoint Batch 页面范围；本切片只负责生成准入与发起，不提前建设任务中心。

## 8. 重要业务不变量

1. 只有最新有效事件为 `resolved` 或 `revised` 且确认文本非空，问题才满足当前生成 Gate。
2. `reopened` 会使问题重新成为阻断项。
3. 每次追加事件都必须携带当前 `expected_clarification_revision`；409 后重新读取，不自动重放旧写入。
4. readiness 仅用于前端展示和提前反馈；创建生成批次时后端 P0 Gate 是唯一最终裁决。
5. 不将 AI Review 作为确认问题或测试点生成的前置条件。

### 9.4 2026-12-18 Slice 04-D 最终关闭记录

- **用户验收确认**：用户明确回复“验收通过”，确认本地真实后端双标签页浏览器验收通过。
- **真实 Provider E2E**：DeepSeek 分析任务 `b9ab880a-acf7-4e43-a193-610c5756e960` 最终状态 `succeeded`；Questions 数量 1；确认事件数量 1；PostgreSQL 中 clarification_revision=1。脚本验证事件持久化、revision 递增、旧 revision 返回 409、readiness 阻断解除和 AITask / Attempt / Outbox / IdempotencyRecord 一致；日志未发现 DeepSeek API Key。
- **验收数据**：Project `dad955eb-86f9-4e20-91c9-fb7d7e03a6a2`；Document `40af6719-d39d-4ce3-b22b-fc398ca973d6`；Analysis `0187d18f-c862-4a95-967e-c2c9579b82ba`；Question `754f5ae2-82bd-4f05-aab7-3ca116329f43`。
- **浏览器并发验收**：用户确认按本记录第 6.1 节完成双标签页 revision 1 → 2、旧 revision 409、服务端状态刷新、历史刷新恢复及 readiness / 生成入口一致性验证。
- **关闭结论**：PR-08 / Slice 04-D「需求确认工作区」正式关闭。该结论不代表 PR-08 / G8 整体完成，也不代表 Staging / VPS 部署验收完成。
- **下一阶段入口**：按既定顺序进入 G8-05「测试点管理中心」；开始前先核对当前主线 HEAD、Slice 04-D 交付边界及测试点 API / OpenAPI 契约，不另建功能分支。