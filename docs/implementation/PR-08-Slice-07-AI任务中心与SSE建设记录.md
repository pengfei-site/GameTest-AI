# PR-08 Slice 07 / G8-07 AI 任务中心与 SSE 建设记录

## 0. 阶段控制台

- **目标分支**：`refactor/v2.0.0-architecture`（直接在主线实施，不创建功能分支）。
- **启动基线 HEAD**：`cd2f3bd088fc5e59b705538668f2bce3783ed4ff`。
- **阶段状态**：G8-07-A「任务中心基础工作区」已完成验收并关闭；真实 PostgreSQL HTTP API 集成测试、Frontend CI、Backend CI、Staging Compose Validation、Shell Script Line Endings 与用户本地浏览器验收均有通过证据。下一阶段进入 G8-07-B「SSE 实时事件」。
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
- SSE Client、断线续传和实时恢复仍属于后续 G8-07-B / C 工作。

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

G8-07-A 已完成并关闭。G8-07-B「SSE 实时事件」前端实现与自动化验证已完成：fetch + ReadableStream 复用 Bearer / Cookie refresh；解析 event / id / 多行 data / 注释 / retry / chunk 边界；基于 REST 事件历史最大 sequence_no 建立订阅，断线后通过 Last-Event-ID 续传并去重；任务详情实时追加事件并刷新任务 / Attempt 快照；任务切换与组件卸载时中止连接。最终代码提交 3c2c18fa3b29178ab9360d5fabead76f5c2eade4 的 Frontend CI #720（12 个测试文件 / 59 项测试）、Staging Compose Validation #899、Shell Script Line Endings #1884 均 Success。真实业务浏览器中的 SSE 实时事件展示与断线恢复尚未由用户验收，按既定路线保留到 G8-07-E；下一阶段进入 G8-07-C「状态恢复与操作闭环」。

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

### 当前未完成事项

- 分页多页数据连续性因当前无下一页数据而暂缓，后续补测。
- 当前真实浏览器验收已覆盖 G8-07-A REST 工作区；G8-07-B SSE 实时更新、断线恢复尚未由用户在真实业务浏览器点验，按既定顺序在 G8-07-E 完成；取消 / 状态恢复归 G8-07-C，重新发起与异常边界归 G8-07-D。
- **G8-07-A 已完成并关闭；G8-07-B 前端实现与自动化 CI 已完成**。下一步进入 G8-07-C「状态恢复与操作闭环」；不回头扩展 G8-05 / G8-06，不插入人工审核功能。
