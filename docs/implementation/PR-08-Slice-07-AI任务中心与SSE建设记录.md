# PR-08 Slice 07 / G8-07 AI 任务中心与 SSE 建设记录

## 0. 阶段控制台

- **目标分支**：`refactor/v2.0.0-architecture`（直接在主线实施，不创建功能分支）。
- **启动基线 HEAD**：`cd2f3bd088fc5e59b705538668f2bce3783ed4ff`。
- **阶段状态**：G8-07-A「任务中心基础工作区」、G8-07-B「SSE 实时事件」、G8-07-C「状态恢复与操作闭环」已完成实现与自动化验收；G8-07-D「重新发起与异常边界」已完成实现与自动化验收。G8-07-E **有条件完成**：本地真实浏览器已通过 SSE 正常连接 / 事件接收、事件游标过滤；需求分析、测试点生成、测试用例生成三类业务结果深链均能定位到指定记录，刷新后保持定位。SSE 断线与恢复、任务列表多页分页、取消任务、重新发起的真实浏览器验收按用户决定暂缓，均未标记为通过；不为验收制造任务或触发 AI Provider。G8-07-E 保留上述补验项，G8-07 整体仍为进行中，不关闭。
- **前置阶段**：G8-05 测试点管理中心已关闭；G8-06 测试用例中心已于 2026-12-18 正式关闭。不得因 G8-07 工作重新打开前述切片。
- **建设顺序**：G8-07-A REST 基础工作区 → G8-07-B SSE 实时事件 → G8-07-C 状态恢复与操作闭环 → G8-07-D 重新发起与异常边界 → G8-07-E CI 与真实浏览器验收。

## 1. 目标与范围

建设统一 AI 任务中心，使用户能够在项目权限范围内查询任务、理解任务状态、查看 Attempt 执行历史及持久化事件，并在后续切片接入 SSE 实时更新、取消和重新发起入口。

本阶段复用 G5 已交付的 AITask / Attempt / TaskEvent、Outbox、Dispatcher、Worker、自动 Attempt 重试及持久化恢复能力。G8-07 不重建任务状态机，不改变任务事件 append-only 语义，不以 UI 替代后端权限与业务校验。

## 2. 审查依据与当前实现基线

本轮审查核对以下主线文件：
- `docs/V2.0 实际建设总计划与交付管理规范.md`
- `docs/GameTest-AI V2.0 整体架构重建方案.md`
- `docs/V2.0 核心 API 契约与关键业务时序设计.md`
- `docs/V2.0 领域模型与 PostgreSQL 数据库设计.md`
- `docs/openapi-v2.yaml`
- `docs/implementation/PR-05-AI平台与异步任务建设记录.md`
- `docs/implementation/PR-08-前端基础工程与应用壳建设记录.md`
- `frontend/src/App.tsx`、`frontend/src/api.ts`
- `backend/app/ai_platform/models.py`、`backend/app/ai_platform/task_service.py`、`backend/app/api/ai_tasks.py`、`backend/tests/test_ai_tasks.py`

### 2.1 后端现有能力

- AITask、Attempt、TaskEvent 数据模型和 Task Service 已存在。
- Outbox / Dispatcher / Worker、自动 Attempt 重试和持久化恢复已存在。
- 项目任务 REST API 已存在：
  - `GET /projects/{project_id}/tasks?page=&page_size=&status=`
  - `GET /projects/{project_id}/tasks/{task_id}`
  - `GET /projects/{project_id}/tasks/{task_id}/attempts`
  - `GET /projects/{project_id}/tasks/{task_id}/events?after_sequence=&limit=`
  - `POST /projects/{project_id}/tasks/{task_id}/cancel`
- SSE API 已存在：`GET /projects/{project_id}/tasks/{task_id}/events/stream`，支持 Last-Event-ID / after_sequence、持久化事件序号、keep-alive 和终态事件排空。
- 项目任务接口在服务端执行项目与 `ai_task.read` / `ai_task.cancel` 权限校验。
- 当前任务状态包含 queued、running、succeeded、partial、failed、cancel_requested、cancelled。
- 自动 Attempt 重试是 Worker 执行机制，不等于用户主动重新发起业务任务。

### 2.2 前端现状

- AI 任务中心已接入真实导航与 `/tasks` 路由。
- 任务 API Client 复用现有 `apiRequest` 认证、刷新与错误处理。
- 任务中心已实现项目选择、状态筛选、任务列表、详情、Attempt 执行历史和 TaskEvent 时间线。
- SSE Client 与断线续传已完成 G8-07-B；REST 快照协调、事件缺口补读、取消操作与终态反馈已在 G8-07-C 第一轮实现。

## 3. 差异清单

| 编号 | 缺口 | 优先级 | 归属 |
|---|---|---:|---|
| G807-01 | 任务中心页面、导航和路由 | P0 | 前端 |
| G807-02 | 任务列表、筛选、分页 | P0 | 前端 / API Client |
| G807-03 | 任务详情、执行历史、事件时间线 | P0 | 前端 |
| G807-04 | SSE Client、认证与连接生命周期 | P0 | 前端基础设施 |
| G807-05 | Last-Event-ID 断线续传、事件去重 | P0 | 前端实时交互 |
| G807-06 | 任务快照与事件恢复同步 | P0 | 前后端联动（代码与自动化验收完成；本轮浏览器验证 SSE 正常连接 / 事件接收及游标过滤通过，断线后的事件补发与重连连续性未实测） |
| G807-07 | 取消任务与终态反馈 | P0 | 前端（代码审查与自动化验收完成；真实业务浏览器实测暂缓，当前无运行中任务） |
| G807-08 | 失败任务重新发起入口 | P1 | 已完成：仅允许 failed / partial / cancelled 且存在真实业务资源的任务，复用业务创建 API 生成新任务 |
| G807-09 | 任务与业务结果跳转 | P1 | 已完成：服务端校验三类业务资源关联并返回前端深链；测试用例批次深链已通过本地真实浏览器及刷新恢复验收 |
| G807-10 | SSE cursor 过期处理 | 待论证 | 服务端契约 / 前端恢复 |
| G807-11 | 页面离开、切换组织、登出时连接清理 | P0 | 前端 |
| G807-12 | 完整进度事件 | 后续 | 以业务真实进度来源为前提 |

## 4. 实施切片与顺序

### G8-07-A：任务中心基础工作区

- 新增任务 API Client，复用现有 `apiRequest` 认证、刷新与错误处理。
- 新增任务中心页面和真实导航 / 路由。
- 支持当前项目范围的任务列表、状态筛选、分页和加载 / 空 / 错误状态。
- 支持任务详情、Attempt 执行历史和持久化 TaskEvent 历史展示；事件历史按服务端分页契约读取。
- 本切片以 REST 查询为基础，不依赖 SSE；不在页面中伪造进度或执行事件。

### G8-07-B：SSE 实时事件

- 使用 `fetch + ReadableStream` 实现 SSE，以便复用 Bearer Token、Cookie refresh 和现有 API 认证逻辑。
- 正确解析 SSE event / id / data / 注释心跳及流结束。
- 实现 Last-Event-ID 续传、事件序号去重和断线重连。
- 不把 access token 放入 URL query 参数；不使用无法注入 Authorization header 的原生 EventSource。

### G8-07-C：状态恢复与操作闭环

- 将 REST 任务快照与 SSE 事件流协调，处理首次连接、断线恢复和任务终态。
- 实现取消任务、cancel_requested / cancelled / 不可取消状态的明确反馈。
- 展示 Attempt 历史、失败信息和业务结果导航所需的真实关联数据。
- 从 `AITask.business_type / business_id` 追溯真实业务记录，校验资源的 `ai_task_id`、组织和项目范围后生成 `result_resource`；需求分析任务定位 `RequirementAnalysis`，测试点生成任务定位 `TestPointGenerationBatch`。无真实匹配记录时返回 `null`，不构造猜测链接。
- `result_resource` 统一包含 `type`、`id`、`href`；需求分析深链携带项目、需求文档、不可变版本和分析 ID，测试点生成深链携带项目和生成批次 ID。任务中心详情提供可点击入口，需求中心 / 测试点中心从 URL 查询参数恢复对应业务上下文。
- 页面离开、任务切换、组织切换、登出时释放请求与流连接。
- **第一轮已实现**：每次 SSE 成功连接 / 重连后刷新 REST 任务详情、Attempt 和任务列表；检测事件序号缺口时按 `after_sequence` 分页补读；补读不完整时不推进 SSE 确认游标；完整事件历史按 100 条分页读取；接入项目级取消 API，并以服务端响应更新详情和列表；明确呈现全部任务状态与失败信息。
- **结果资源契约已补齐**：除需求分析与测试点生成外，G8-07-E 前置修复已将 `test_case_generation` 纳入真实资源关联校验；三类任务均按持久化业务记录及 task_id / organization_id / project_id 校验后生成深链。测试用例批次深链已由本地真实浏览器验证指定批次选择及刷新恢复。

### G8-07-D：重新发起与异常边界

- 明确用户主动重新发起的语义：通过对应业务创建 API 创建新任务，保留原任务和历史；不得将旧任务直接重置为 queued。
- 仅允许具有真实 `result_resource` 的 `failed` / `partial` / `cancelled` 终态任务重新发起；`queued` / `running` / `cancel_requested` / `succeeded` 不显示重新发起入口。
- 需求分析沿用原文档不可变版本、模型配置、Prompt 版本和分析 Schema 版本，调用现有 analysis-tasks API 创建新的分析修订与 AITask。
- 测试点生成沿用原 `generation_profile` / `options`，读取当前分析的最新 `clarification_revision`，调用现有批次创建 API；服务端再次执行分析成功态、澄清确认和生成 Gate 校验，不绕过未确认问题门禁。
- Task DTO 仅在可重新发起且业务资源真实存在时返回最小 `relaunch` 上下文；不向前端暴露完整 `execution_snapshot`、Provider 配置或 Secret。
- 每次用户意图使用新的 Idempotency-Key；网络结果不确定时保留并复用该 key，成功后清空。重新发起始终创建新业务资源和新任务，旧任务、Attempt、TaskEvent 不修改。
- 覆盖认证过期、权限错误、业务资源缺失、状态 / 澄清修订冲突、配置失效、限流、服务错误、网络中断和 SSE 异步事件恢复失败等边界。致命 4xx 不做无意义自动重试；网络恢复后允许用户显式重试。事件回调未完成时不推进 SSE cursor，重连重放同一事件。
- 未新增数据库表或 Migration；OpenAPI Task DTO 增加可空 `relaunch` 联合结构。
- 只有在现有事件保留策略证明存在真实需求后，才讨论 cursor 过期契约；不得臆造过期响应。
- 任务结果导航仅使用服务端实际返回的资源关联，不猜测资源 ID 或路由。

### G8-07-E：CI 与真实浏览器验收

- 前端测试覆盖 API DTO、分页筛选、列表 / 详情、事件历史、SSE 解析与重连、去重、清理、取消和重新发起。
- 运行 Frontend CI、适用的 Backend / OpenAPI / Staging Compose CI，并记录实际 workflow 与 commit SHA。
- 真实浏览器验收覆盖真实后端任务列表与详情、事件追踪、实时更新、断线恢复、取消及重新发起。
- 仅记录实际执行并通过的范围；CI smoke、mock 测试不得描述为真实业务浏览器 E2E。

## 5. 范围边界与技术约束

1. 不重建 G5 任务状态机、Outbox、Dispatcher、Worker、自动 Attempt retry。
2. 不把自动 Attempt retry 当成用户主动重试；不允许把终态任务直接重置为 queued。
3. 不把 access token 放进 URL query 参数。
4. 不伪造 task.progress 或业务进度；没有真实事件时如实呈现任务状态。
5. 不在本阶段默认引入 SSE 最大连接时长、连接数配额、全局容量限制、Prometheus 生产联调或 Soak Test；这些属于 G5 后续生产增强边界。
6. 不新增历史事件清理、保留策略或 cursor expired 契约，除非审查证明现有契约无法满足恢复且先完成正式设计。
7. 不插入人工审核、AI Reviewer、审核状态、审核 API 或审核权限。
8. 不修改 G8-05 / G8-06 已关闭范围，不借任务中心引入导出、手工新建测试用例等功能。

## 6. 验收标准

### 6.1 G8-07-A 验收

- 登录用户可从真实导航进入 AI 任务中心。
- 在当前选定项目范围内读取任务列表；支持状态筛选与服务端分页，项目切换后查询范围正确更新。
- 可打开任务详情，查看状态、任务类型、创建 / 更新时间、Attempt 执行记录及事件历史（字段以实际 DTO 为准）。
- 正确呈现加载、空列表、无事件、API 错误、无权限 / 资源不存在等状态；不展示虚构统计或伪造进度。
- API Client 复用现有认证刷新逻辑，不在业务模块复制 token 管理。
- 单元 / 组件测试覆盖正常流程、筛选分页、空状态、错误状态和项目切换；所有新增 / 修改测试函数具备中文 docstring。
- Frontend CI 的 Lint、TypeScript、Vitest、Prettier、生产构建及 smoke 按仓库现有门禁通过。

### 6.2 G8-07-B / C 验收

- SSE 请求携带 Bearer Authorization，不携带 URL token。
- 流解析正确处理多行 data、event、id、注释心跳、chunk 边界和结束。
- 断线后从最后确认的事件序号恢复；重复事件不会重复呈现；事件遗漏时通过 REST 快照 / 历史重新同步。
- 任务终态后停止无意义重连；任务切换、页面卸载、组织切换和登出释放连接。
- 取消操作呈现服务端真实状态与错误；不在客户端自行推断取消成功。
- 任务结果资源必须来自已持久化业务关联并通过组织 / 项目 / task_id 校验；需求分析、测试点生成与测试用例生成任务均可从任务详情直达正确业务工作区。

### 6.3 G8-07-D / E 验收

- 用户主动重新发起会创建新的业务任务并保留原任务历史；不重置旧任务状态。
- 仅允许 failed / partial / cancelled 且具备真实业务资源的任务重新发起；排队、执行、取消请求和成功任务不可重新发起。
- 需求分析和测试点生成分别复用既有业务创建 API；测试点重新发起使用最新澄清修订并由服务端重新执行 P0 确认 Gate。
- 网络中断后的重复点击复用同一幂等 key；认证、权限、业务资源缺失、状态冲突、配置错误和限流均有明确反馈。
- SSE 异步事件处理失败时不推进 cursor，重连可重放未确认事件。
- 权限、认证、网络、终态和恢复异常有可理解反馈。
- 自动化 CI 与真实浏览器验收分别记录，不混淆 mock、smoke、真实业务 E2E。
- 建设记录列明验收 commit SHA、环境、命令 / workflow、通过数量、未覆盖范围和用户真实浏览器确认结果。
- 只有全部约定门槛完成后才关闭 G8-07；未完成事项明确保留，不提前宣称完成。

## 7. 当前结论与下一步

G8-07-A、G8-07-B、G8-07-C 已完成实现与自动化验收；G8-07-D「重新发起与异常边界」已完成实现与自动化验收。G8-07-C 结果资源契约覆盖三类业务任务：`requirement_analysis` 通过 `RequirementAnalysis.ai_task_id` 关联真实分析记录；`test_point_generation` 通过 `TestPointGenerationBatch.ai_task_id` 关联真实测试点生成批次；`test_case_generation` 通过 `TestCaseGenerationBatch.ai_task_id` 关联真实测试用例生成批次。任务 DTO 校验业务资源 ID、task_id、organization_id、project_id；匹配成功返回 `{type, id, href}`，不匹配返回 null。需求分析深链携带 projectId / documentId / versionId / analysisId；测试点与测试用例生成深链分别携带 projectId / batchId。任务中心详情提供三类可点击结果入口，需求中心、测试点中心和测试用例中心按 URL 参数恢复上下文。

G8-07-D 新增 Task DTO `relaunch` 最小上下文：仅对存在真实业务资源的 failed / partial / cancelled 任务返回；需求分析保留原文档版本、模型 / Prompt / Schema 配置并创建新分析修订；测试点生成保留原 generation_profile / options，并读取最新澄清修订后调用既有批次创建 API，服务端重新执行确认 Gate。每次用户意图生成新的幂等 key，网络异常重试复用同一 key；旧任务、Attempt 和事件历史保持不变。认证 / 权限 / 资源缺失 / 状态冲突 / 配置 / 限流 / 服务与网络错误均有反馈；致命 4xx 不自动重试；SSE 异步事件处理失败时不推进 cursor。

G8-07-C 代码提交 `008d788`、`434d81a`、`2978ea0`、`57efc7b`、`5edef27`、`e7535ad`、`ef9638b`；Frontend CI [#734](https://github.com/pengfei-site/GameTest-AI/actions/runs/50320547902) Success（12 files / 66 tests）；Backend CI [#1861](https://github.com/pengfei-site/GameTest-AI/actions/runs/50321376277) Success（207 passed / 2 skipped，含 Docker Worker restart recovery E2E）；Staging Compose [#919](https://github.com/pengfei-site/GameTest-AI/actions/runs/50321376157)、Shell Script Line Endings [#1907](https://github.com/pengfei-site/GameTest-AI/actions/runs/50321376293)、OpenAPI Contract CI [#426](https://github.com/pengfei-site/GameTest-AI/actions/runs/50319953477) Success。

G8-07-D 代码提交：`1256528`、`4a9c2fd`、`4244e93`、`817811e`、`67e2e22`、`fb974cd`。Frontend CI [#739](https://github.com/pengfei-site/GameTest-AI/actions/runs/50324700303) Success（12 个测试文件 / 71 项测试；Lint、TypeScript、Vitest、Prettier、Vite Build、Development Server Smoke、Chromium Authentication Lifecycle Smoke 全通过）。Backend CI [#1865](https://github.com/pengfei-site/GameTest-AI/actions/runs/50324700201) Success（208 passed、2 skipped；Ruff format / Ruff / Mypy、Alembic 空库迁移、Unit / API、DB-14 非空迁移矩阵、Docker Worker restart recovery E2E 均通过）。Staging Compose Validation [#925](https://github.com/pengfei-site/GameTest-AI/actions/runs/50324700192) Success；Shell Script Line Endings [#1914](https://github.com/pengfei-site/GameTest-AI/actions/runs/50324700326) Success。OpenAPI Contract CI [#427](https://github.com/pengfei-site/GameTest-AI/actions/runs/50323587953) Success（验证新增 Task.relaunch 契约）。无数据库迁移。

G8-07-E 本轮本地真实浏览器验收（环境：用户本机 `http://localhost:5173`；不是 VPS / HTTPS Staging）已确认：

- **SSE**：正常连接、历史事件接收与事件游标过滤通过。
- **测试用例生成深链**：Task `3f742822-d883-4f52-a367-732394ad013a` → Batch `b750cdcc-25be-4376-9bea-f1cb59f424b7`；进入目标批次并刷新后仍定位到同一批次，用户确认通过。
- **测试点生成深链**：Task `da449b41-bc19-4c3d-8c4d-ac747523ab92` → Batch `f76a87cb-1eab-4f45-8672-2c2691e75cb1`；进入目标批次并刷新后仍定位到同一批次，用户确认通过。
- **需求分析深链**：Task `8436cac6-95c1-4986-8790-3ca841984336` → Analysis `4627bd83-d819-4e77-be2a-db771ff9f5d7`；进入对应项目 / 需求文档 / 分析记录，刷新后仍定位到同一分析，用户确认通过。

以下项目由用户明确决定暂缓，均为**未验证 / 不计通过**：SSE 断线、重连与事件补发；任务列表多页分页交互（当前数据量不足）；取消任务（当前无运行中任务，不创建任务模拟）；重新发起（不触发 AI Provider，不额外消耗 Token）。本轮没有创建任务、取消任务、重新发起任务或调用 AI Provider，也没有执行 VPS / HTTPS Staging 浏览器验收。Frontend CI Chromium 仍仅为认证生命周期 smoke，不代表真实业务 SSE / 取消 / 重新发起 E2E。

**阶段判断**：G8-07-E 已完成本轮约定的实际验收并明确记录剩余暂缓项；由于上述 E 项未验证，G8-07 整体保持进行中，不标记关闭。

## 8. 实施与验收日志

| 日期 | 切片 | 变更 / 结果 | Commit / CI / 验收 |
|---|---|---|---|
| 2026-12-18 | G8-07-A 首轮实现 | 新增任务 API Client、任务中心页面、路由及导航；实现项目选择、任务状态筛选、分页、任务详情和事件历史。 | 代码已进入主线。 |
| 2026-12-18 | G8-07-A 状态筛选与 Attempt 契约补齐 | 任务列表增加服务端 status filter；新增 Attempt 只读查询接口；同步 OpenAPI 与前端，详情分别展示 Attempt 历史和 TaskEvent 时间线。无数据库表或迁移变更。 | Frontend CI #50291901026：11 个测试文件 / 53 个测试通过，Lint、TypeScript、Prettier、构建及 smoke 通过。Staging Compose Validation #50291901035：Success。Shell Script Line Endings #50291901084：Success。Backend CI #50291883950 因 CI formatter 自动提交发生 non-fast-forward 失败，不能记为后端测试通过，需重新验证。 |
| 2026-12-18 | G8-07-A 真实浏览器验收（用户口述确认） | 用户在本地 `http://localhost:5173/tasks` 验收：任务中心页面可打开；项目选择器和任务列表加载正常（当前显示 17 条）；服务端状态筛选符合预期；任务详情切换正常；Attempt 执行历史独立展示且状态 / 时间符合预期；切换任务后 TaskEvent 时间线同步更新，事件顺序与内容符合预期。 | 用户逐项确认符合预期。当前验收基于用户本地浏览器实际操作与口述结果，未声称助手直接连接 localhost。 |
| 2026-12-18 | G8-07-A 分页连续性 | 当前任务数据不足以在浏览器中点验下一页。随后新增真实 PostgreSQL HTTP 集成测试，使用 page_size=1 验证筛选后的 meta.total=2、第二页返回另一条记录。 | **API 分页契约已验证；浏览器多页交互点验暂缓**，后续数据量充足时补测，不阻断 A 切片关闭。 |
| 2026-12-18 | Backend CI 格式化门禁修复 | 移除 Backend CI 中会自动修改并提交 lockfile / Python 文件的 formatter 写入步骤，保留依赖锁一致性、ruff format --check 与 ruff check，避免并发 CI 自动提交造成 non-fast-forward。 | 提交 94654e0699fa4f082d11ec3a106a2da712dc356c；Backend CI #1851 [Success](https://github.com/pengfei-site/GameTest-AI/actions/runs/50295314837)，Shell Script Line Endings #1873 [Success](https://github.com/pengfei-site/GameTest-AI/actions/runs/50295320917)。 |
| 2026-12-18 | G8-07-A 真实 API 集成测试与最终 CI | 新增 test_project_task_api_filters_attempt_order_and_project_scope，通过真实 PostgreSQL、FastAPI ASGITransport 和 Bearer 登录请求验证：状态筛选实际结果、筛选后 total、第二页结果、Attempt 按 attempt_no 升序，以及跨项目任务详情 / Attempt 返回 404、正确项目路径仍可访问。 | 最终代码提交 d28ffa0fbc00978e02193c0546555fed06f0c926；Backend CI #1853 [Success](https://github.com/pengfei-site/GameTest-AI/actions/runs/50308451871)：207 passed、2 skipped；Ruff format / Ruff / Mypy、Alembic 空库迁移、Unit / API、DB-14 非空迁移矩阵、Docker Worker restart recovery E2E（1 passed）均通过。Staging Compose Validation #893 [Success](https://github.com/pengfei-site/GameTest-AI/actions/runs/50308451954)；Shell Script Line Endings #1875 [Success](https://github.com/pengfei-site/GameTest-AI/actions/runs/50308451909)。首次提交 cc689d6 仅因 Ruff 格式检查失败，未执行测试；格式修正后以 d28ffa0 完整通过。 |

| 2026-12-18 | G8-07-B SSE 实时事件客户端与自动化验证 | 新增 apiStreamRequest，复用内存 Bearer Token、Cookie refresh 与统一 API 错误处理；新增 taskEventStream.ts，使用 fetch + ReadableStream 解析 SSE event / id / 多行 data / 注释心跳 / retry / chunk 边界，按 Last-Event-ID 续传、按 sequence_no 去重并采用退避重连。任务详情在 REST 事件历史加载后以最大 sequence_no 建立订阅，实时追加事件并刷新任务详情、Attempt 与列表；组件清理时 AbortController 中止连接。未使用原生 EventSource，未将 Token 放入 URL，未伪造 task.progress。 | 实现提交 131479d，认证 / retry 修正 3c4b9aa，认证测试 c0acef0，续传测试 17dec9b，测试夹具修正 32ce405，CI 自动格式化提交 d791946，最终修正服务端 retry 间隔与重连测试 3c2c18f。最终 Frontend CI [#720](https://github.com/pengfei-site/GameTest-AI/actions/runs/50312869474) Success（12 个测试文件 / 59 项测试；Lint、TypeScript、Vitest、Prettier、Vite Build、Development Server Smoke、Chromium Authentication Lifecycle Smoke 全通过）；Staging Compose Validation [#899](https://github.com/pengfei-site/GameTest-AI/actions/runs/50312869505) Success；Shell Script Line Endings [#1884](https://github.com/pengfei-site/GameTest-AI/actions/runs/50312869518) Success。此前 #718 / #897 因续传测试夹具缺少导入与辅助函数导致 TypeScript / 镜像构建失败，已在 32ce405 修正并由 #719 / #898 完整通过。

| 2026-12-18 | G8-07-C 第一轮：REST / SSE 状态恢复与取消操作闭环 | SSE 每次成功连接 / 重连后触发 REST 任务详情、Attempt 和列表快照刷新；事件序号发现缺口时调用 `after_sequence` REST 历史接口分页补读，并将 SSE `onEvent` 改为可等待回调，只有补读完整后才推进 Last-Event-ID cursor；事件历史按 100 条分页完整加载，覆盖终态任务超过 100 条事件的情况。新增项目级取消 API Client 与任务详情取消入口：queued 以服务端 cancelled 响应更新；running 显示 cancel_requested 并等待 Worker 终态；409 状态竞争后重新同步服务端快照。任务列表 / 详情、Attempt、事件历史与状态说明同步。未改后端状态机、数据库或 OpenAPI。 | 代码提交 `74c885d`、`f89ad46`、`2093f76`、`b8159b9`、`2b1856d`、`f78cac0`、`29c387a`、`eb10deb`、`861c2c6`、`a07b842`；CI Prettier 自动格式化提交 `87bdad1`。Frontend CI [#730](https://github.com/pengfei-site/GameTest-AI/actions/runs/50318174581) Success（12 个测试文件 / 64 项测试）；Staging Compose Validation [#909](https://github.com/pengfei-site/GameTest-AI/actions/runs/50318174698) Success；Shell Script Line Endings [#1895](https://github.com/pengfei-site/GameTest-AI/actions/runs/50318174666) Success。Frontend CI Chromium 仅为认证生命周期 smoke，不代表真实业务 SSE / 取消 E2E。此前 #721–#729 的中间提交分别暴露格式、类型与组件测试断言问题，均已修正；最终 #730 全部通过。

| 2026-12-18 | G8-07-C 第二轮：真实业务结果资源契约与深链 | 确认需求分析任务 `business_id = RequirementAnalysis.id` 且 `RequirementAnalysis.ai_task_id = AITask.id`；测试点生成任务 `business_id = TestPointGenerationBatch.id` 且 `TestPointGenerationBatch.ai_task_id = AITask.id`。任务 DTO 查询真实业务记录，并校验业务 ID、task_id、organization_id、project_id；返回 `result_resource={type,id,href}`，未关联资源返回 null。需求分析 href 包含 projectId / documentId / versionId / analysisId；测试点生成 href 包含 projectId / batchId。TaskCenterPage 显示可点击结果入口；RequirementsPage / TestPointCenterPage 从 URL 查询参数恢复上下文。OpenAPI 更新，无数据库迁移。 | 代码提交 `008d788`、`434d81a`、`2978ea0`、`57efc7b`、`5edef27`、`e7535ad`、`ef9638b`。Frontend CI [#734](https://github.com/pengfei-site/GameTest-AI/actions/runs/50320547902) Success（12 files / 66 tests）；Backend CI [#1861](https://github.com/pengfei-site/GameTest-AI/actions/runs/50321376277) Success（207 passed / 2 skipped，含 Docker Worker restart recovery E2E 1 passed）；Staging Compose [#919](https://github.com/pengfei-site/GameTest-AI/actions/runs/50321376157) Success；Shell Script Line Endings [#1907](https://github.com/pengfei-site/GameTest-AI/actions/runs/50321376293) Success；OpenAPI Contract CI [#426](https://github.com/pengfei-site/GameTest-AI/actions/runs/50319953477) Success。

| 2026-12-18 | G8-07-D：重新发起与异常边界 | 任务 DTO 增加可空 `relaunch` 上下文，仅为具备真实业务资源的 failed / partial / cancelled 任务开放。需求分析复用原文档不可变版本、模型 / Prompt / Schema 配置创建新分析修订；测试点生成复用冻结 generation_profile / options，读取最新 clarification_revision 并调用原批次创建 API，服务端重新校验确认 Gate。重新发起创建新业务资源 / 新 AITask，旧任务、Attempt、TaskEvent 不修改。网络失败重试复用原 Idempotency-Key；认证 / 权限 / 资源缺失 / 状态冲突 / 配置 / 限流 / 服务错误有明确反馈；致命 4xx 停止自动重试；异步 SSE 事件回调失败不推进 cursor。未新增数据库迁移。 | 提交 `1256528`、`4a9c2fd`、`4244e93`、`817811e`、`67e2e22`、`fb974cd`。Frontend CI [#739](https://github.com/pengfei-site/GameTest-AI/actions/runs/50324700303) Success（12 files / 71 tests）；Backend CI [#1865](https://github.com/pengfei-site/GameTest-AI/actions/runs/50324700201) Success（208 passed / 2 skipped，Docker Worker restart recovery E2E 通过）；Staging Compose [#925](https://github.com/pengfei-site/GameTest-AI/actions/runs/50324700192)、Shell Script Line Endings [#1914](https://github.com/pengfei-site/GameTest-AI/actions/runs/50324700326)、OpenAPI Contract CI [#427](https://github.com/pengfei-site/GameTest-AI/actions/runs/50323587953) Success。真实业务浏览器重新发起 / SSE / 取消 / 深链验收留待 G8-07-E。|

| 2026-12-18 | G8-07-E 前置修复：补齐测试用例生成批次结果深链 | E 阶段验收准备时发现 G8-07-C 的 `result_resource` 只覆盖需求分析和测试点生成，遗漏已存在的 `test_case_generation` 任务。后端新增 `TestCaseGenerationBatch` 真实关联查询，并校验 batch id、ai_task_id、organization_id、project_id；匹配后返回 `/test-cases?projectId=...&batchId=...`，不匹配仍返回 null。任务中心增加“打开测试用例生成批次”入口；测试用例中心从 URL 恢复项目与批次，目标批次不在当前列表页时仍直接按 ID 加载详情。新增后端资源关联测试与前端深链测试，无数据库迁移，不重新打开 G8-06。 | 提交 `e035760`、`caebd4e`、`b5b0455`、`5663e9b`、`5eba46e`、`5ab22e1`。Frontend CI [#742](https://github.com/pengfei-site/GameTest-AI/actions/runs/50327831657) Success（12 个测试文件 / 72 项测试；Lint、TypeScript、Vitest、Prettier、Vite Build、Development Server Smoke、Chromium Authentication Lifecycle Smoke 全通过）；Backend CI [#1869](https://github.com/pengfei-site/GameTest-AI/actions/runs/50328135488) Success（209 passed、2 skipped；Ruff format / Ruff / Mypy、Alembic 空库迁移、Unit / API、DB-14 非空迁移矩阵、Docker Worker restart recovery E2E 均通过，额外 Docker Worker 恢复集成用例 4 passed + 1 passed）；Staging Compose Validation [#931](https://github.com/pengfei-site/GameTest-AI/actions/runs/50328135520) Success；Shell Script Line Endings [#1922](https://github.com/pengfei-site/GameTest-AI/actions/runs/50328135487) Success。CI 中间曾发现并修正前端测试断言、Python 格式与 import 排序问题，以上为最终通过结果。真实业务浏览器验收仍待用户本机部署更新后继续执行。 |

| 2026-12-19 | G8-07-E 本地真实浏览器验收与阶段记录整理 | 验收环境为用户本机 `http://localhost:5173`，本次结果不代表 VPS / HTTPS Staging 验收。SSE 正常连接与事件接收通过；事件游标过滤通过。测试用例生成批次深链使用项目 `4d2b38be-adf4-401b-b8f5-ea0f356a852f`、批次 `b7c5bd25-2110-4e08-8898-b018a3eb9e40` 验证：页面选中 URL 指定批次，按 F5 刷新后仍选中同一批次。 | **真实浏览器通过**：SSE 正常连接 / 事件接收、事件游标过滤、测试用例批次深链与刷新恢复。**未实测**：SSE 断线后的事件补发、重连后序号连续 / 无重复；本轮不再进行真实断线测试。**代码审查通过、浏览器实测暂缓**：取消操作（当前无运行中任务，不创建任务模拟）；重新发起（不触发 AI Provider，不产生额外 Token 消耗，留待后续有合适历史任务时统一验证）。本轮没有执行 VPS / HTTPS Staging 浏览器验收。 |


| 2026-12-19 | G8-07-E 本地真实浏览器验收补充 | 在用户本机 `http://localhost:5173` 完成三类业务结果深链验收：测试用例生成 Task `3f742822-d883-4f52-a367-732394ad013a` → Batch `b750cdcc-25be-4376-9bea-f1cb59f424b7`；测试点生成 Task `da449b41-bc19-4c3d-8c4d-ac747523ab92` → Batch `f76a87cb-1eab-4f45-8672-2c2691e75cb1`；需求分析 Task `8436cac6-95c1-4986-8790-3ca841984336` → Analysis `4627bd83-d819-4e77-be2a-db771ff9f5d7`。三项均确认跳转到指定业务记录，刷新后保持定位。 | 用户逐项确认验收通过。任务列表分页、取消任务、重新发起、SSE 断线恢复均按用户决定暂缓，未标记通过；没有创建 / 取消 / 重新发起 AI 任务，没有调用 Provider 或产生额外 Token 消耗。未执行 VPS / HTTPS Staging 浏览器验收。 |

### 当前未完成事项

- **SSE 断线与恢复**：未进行真实浏览器断线、重连、事件补发、序号连续性与去重验证；按用户决定暂缓。
- **任务列表分页**：REST API 分页契约已由 PostgreSQL HTTP 集成测试验证；当前真实数据量不足以进行有意义的多页浏览器点验，按用户决定暂缓。
- **取消任务**：当前没有运行中任务；不制造任务模拟，真实浏览器操作暂缓。
- **重新发起**：保留 G8-07-D 的代码与自动化验收结论；本轮不实际触发重新发起，不调用 AI Provider、不消耗额外 Token，真实浏览器操作暂缓。
- 上述四项均为未验证，不计入 G8-07-E 通过项。后续仅在自然出现合适任务数据或用户明确安排专项验收时补测；不得为制造场景而额外创建 AI 任务。
- G8-07-A～D 的实现与自动化验收状态不变；G8-07-E **有条件完成**：已通过 SSE 正常连接 / 事件接收 / 游标过滤及三类业务结果深链（均含刷新恢复）；断线恢复、多页分页、取消和重新发起的真实浏览器验收继续暂缓且未验证。G8-07 整体保持进行中、不关闭。G8-05 / G8-06 继续保持关闭状态，不插入人工审核功能。
