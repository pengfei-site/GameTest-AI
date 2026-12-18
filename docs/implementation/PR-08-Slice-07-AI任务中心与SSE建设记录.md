# PR-08 Slice 07 / G8-07 AI 任务中心与 SSE 建设记录

## 0. 阶段控制台

- **目标分支**：`refactor/v2.0.0-architecture`（直接在主线实施，不创建功能分支）。
- **启动基线 HEAD**：`cd2f3bd088fc5e59b705538668f2bce3783ed4ff`。
- **阶段状态**：G8-07 需求与实现审查已完成；G8-07-A「任务中心基础工作区」实施中。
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
  - `GET /projects/{project_id}/tasks?page=&page_size=`
  - `GET /projects/{project_id}/tasks/{task_id}`
  - `GET /projects/{project_id}/tasks/{task_id}/events?after_sequence=&limit=`
  - `POST /projects/{project_id}/tasks/{task_id}/cancel`
- SSE API 已存在：`GET /projects/{project_id}/tasks/{task_id}/events/stream`，支持 Last-Event-ID / after_sequence、持久化事件序号、keep-alive 和终态事件排空。
- 项目任务接口在服务端执行项目与 `ai_task.read` / `ai_task.cancel` 权限校验。
- 当前任务状态包含 queued、running、succeeded、partial、failed、cancel_requested、cancelled。
- 自动 Attempt 重试是 Worker 执行机制，不等于用户主动重新发起业务任务。

### 2.2 前端现状

- `App.tsx` 已有 React Router、应用壳、组织切换、登录态与错误边界；AI 任务中心仍为“建设中”占位，没有实际路由。
- `api.ts` 已有通用 JSON API Client、Bearer Token 注入、Cookie refresh 和 401 后重试；尚无任务 API 模块或 SSE Client。
- 浏览器原生 EventSource 不支持自定义 Authorization header，不能直接用原生 EventSource 访问当前受 Bearer 认证保护的 SSE API。
- 任务列表、筛选、分页、详情、Attempt / 事件时间线、取消操作和任务结果导航尚未形成前端工作区。

## 3. 差异清单

| 编号 | 缺口 | 优先级 | 归属 |
|---|---|---:|---|
| G807-01 | 任务中心页面、导航和路由 | P0 | 前端 |
| G807-02 | 任务列表、筛选、分页 | P0 | 前端 / API Client |
| G807-03 | 任务详情、执行历史、事件时间线 | P0 | 前端 |
| G807-04 | SSE Client、认证与连接生命周期 | P0 | 前端基础设施 |
| G807-05 | Last-Event-ID 断线续传、事件去重 | P0 | 前端实时交互 |
| G807-06 | 任务快照与事件恢复同步 | P0 | 前后端联动 |
| G807-07 | 取消任务与终态反馈 | P0 | 前端 |
| G807-08 | 失败任务重新发起入口 | P1 | 复用既有业务创建 API，需明确业务语义 |
| G807-09 | 任务与业务结果跳转 | P1 | 前端 |
| G807-10 | SSE cursor 过期处理 | 待论证 | 服务端契约 / 前端恢复 |
| G807-11 | 页面离开、切换组织、登出时连接清理 | P0 | 前端 |
| G807-12 | 完整进度事件 | 后续 | 以业务真实进度来源为前提 |

## 4. 实施切片与顺序

### G8-07-A：任务中心基础工作区（当前）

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
- 页面离开、任务切换、组织切换、登出时释放请求与流连接。

### G8-07-D：重新发起与异常边界

- 明确用户主动重新发起的语义：通过对应业务创建 API 创建新任务，保留原任务和历史；不得将旧任务直接重置为 queued。
- 覆盖认证过期、权限错误、网络中断、终态任务和恢复失败等边界。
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

### 6.3 G8-07-D / E 验收

- 用户主动重新发起会创建新的业务任务并保留原任务历史；不重置旧任务状态。
- 权限、认证、网络、终态和恢复异常有可理解反馈。
- 自动化 CI 与真实浏览器验收分别记录，不混淆 mock、smoke、真实业务 E2E。
- 建设记录列明验收 commit SHA、环境、命令 / workflow、通过数量、未覆盖范围和用户真实浏览器确认结果。
- 只有全部约定门槛完成后才关闭 G8-07；未完成事项明确保留，不提前宣称完成。

## 7. 当前结论与下一步

G8-07 的后端任务查询、事件历史与 SSE 服务端基础能力已经存在，主要差异集中在前端工作区、认证兼容 SSE 客户端、事件恢复和业务操作体验。当前进入 G8-07-A：先实现基于 REST 的任务列表、筛选分页、详情、Attempt 与事件历史，再按顺序接入 SSE。

## 8. 实施与验收日志

| 日期 | 切片 | 变更 / 结果 | Commit / CI / 验收 |
|---|---|---|---|
| 2026-12-18 | 启动审查 | 核对主线文档、App 路由、API Client 与后端任务 API；形成差异清单和 A-E 顺序 | 基线 HEAD `cd2f3bd088fc5e59b705538668f2bce3783ed4ff`。\n| 2026-12-18 | G8-07-A 首轮实现 | 新增 `taskApi.ts`、`TaskCenterPage.tsx`、路由测试；接入 `/tasks` 与导航；实现项目选择、任务状态筛选（当前加载页内筛选）、分页、任务详情和事件历史。复用 `apiRequest`，未改后端、OpenAPI 或数据库。 | 代码提交已进入主线；Frontend CI #50291095377 的 lint / typecheck / tests 通过，但 formatter 步骤失败；Frontend CI #50291102559 的测试通过，但 `npm run format` 失败。G8-07-A 尚未验收。\n| 2026-12-18 | G8-07-A 待补缺口 | 现有项目任务 API 不支持服务端 status filter，当前状态筛选只作用于当前分页结果；现有任务详情 DTO 不包含 Attempt 集合，当前页面仅展示 TaskEvent 时间线，尚未实现 Attempt 明细历史。需在后续实现前审查是否需要最小后端只读 API / 契约扩展，并补充相应测试。 | 不得将事件时间线称为 Attempt 历史；需完成格式门禁修复和真实数据验收后再关闭 A。


### 2026-12-18 G8-07-A 状态筛选与 Attempt 只读契约补齐

#### 契约审查结论

- `AITaskAttempt` 已是 G5 持久化模型，具备 attempt_no、status、started_at、finished_at、error_code、error_message 等字段；无需新增表或迁移。
- 项目任务列表原先只支持 page / page_size；增加可选 status 查询参数，并在 SQL 查询与 total 统计中共同应用筛选条件，保证服务端筛选后分页正确。
- 新增项目范围只读接口 `GET /projects/{project_id}/tasks/{task_id}/attempts`，按 attempt_no 升序返回 Attempt 历史。
- Attempt DTO 仅暴露 id、task_id、attempt_no、status、started_at、finished_at、error_code、error_message；不暴露 worker_id、heartbeat_at、lease_until 等 Worker 内部租约信息。
- OpenAPI 已同步新增 status 参数、TaskAttempt / TaskAttemptListEnvelope schema 与 attempts 路径。
- 前端任务中心已改用服务端 status filter，Attempt 历史与 TaskEvent 事件时间线分区展示；API Client 增加对应类型和查询方法。

#### 代码变更

- `backend/app/api/ai_tasks.py`
- `backend/tests/test_ai_tasks.py`（OpenAPI 路由与 status 参数契约断言）
- `docs/openapi-v2.yaml`
- `frontend/src/taskApi.ts`
- `frontend/src/taskApi.test.ts`
- `frontend/src/TaskCenterPage.tsx`
- `frontend/src/TaskCenterPage.test.tsx`、`frontend/src/styles.css`（CI Prettier 自动格式化）

#### CI 当前观测

- 前端 CI Run #50291901026：Lint、TypeScript、Vitest、Prettier check、生产构建、Vite smoke 均已报告 Success；Chromium 安装 / authentication lifecycle smoke 在最后一次检查时仍处于执行中，不能提前记为完整通过。
- Staging Compose Validation Run #50291901035：Compose / Caddy 配置与 Backend / Web 镜像构建已报告 Success；PostgreSQL migrations / ACL、备份恢复和 hardened Web smoke 在最后一次检查时仍处于执行中。
- Shell Script Line Endings Run #50291901084：Success。
- CI 自动格式化提交：`a7d945bd37727d6922667a0b0e75a56c36ec8116`。该提交由 Frontend CI 自动格式化步骤产生；主线继续保持单分支工作流。

#### 尚未完成的验收

- 需要等待上述两个 workflow 终态并核对完整日志。
- 目前没有证据证明 backend API 的数据库集成测试已执行；现有新增后端断言仅验证 OpenAPI 路由和查询参数契约。应补充针对 status 过滤分页总数、Attempt 顺序与项目权限隔离的 PostgreSQL HTTP 集成测试并实际执行。
- 当前自动化 Chromium smoke 只验证现有 authentication lifecycle，不等于 AI 任务中心真实业务浏览器验收。
- 真实业务浏览器验收尚未执行；必须在可访问的已部署 / 本地运行环境中，以真实项目和任务验证列表筛选、跨页总数、Attempt 历史、事件历史及项目切换隔离。
- 因此 G8-07-A 仍为实施中，不得关闭。

