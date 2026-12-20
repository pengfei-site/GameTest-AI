# PR-08 Slice 08 / G8-08-C 项目级工作台建设记录

- 仓库：`pengfei-site/GameTest-AI`；分支：`refactor/v2.0.0-architecture`
- 状态：**C-00～C-05 全部完成并正式关闭；G8-08-C 阶段交付完成**
- 设计契约：[G8-08-A](PR-08-Slice-08-G8-08-A-工作台基础设计与数据契约.md)
- 实施计划：[G8-08-C](PR-08-Slice-08-G8-08-C-项目级工作台实施计划.md)
- 上位规范：[V2.0 总计划](../V2.0%20实际建设总计划与交付管理规范.md)

## 0. 阶段控制台

- C-00 冻结的 API、权限、统计口径和路由契约继续有效。
- C-01 只交付后端 Schema / 只读聚合 API；不包含 C-02 的完整数据、安全、性能验收，也不包含前端工作台。
- 用户明确授权 C-01 实施；未创建新分支，直接在 `refactor/v2.0.0-architecture` 实施。
- 未修改数据库结构、Migration、Prompt、AI Provider、Worker、任务状态机、SSE 协议或既有业务写 API。
- 未创建 AI 任务、未调用 AI Provider。

## 1. C-01 实施范围

- 新增 `backend/app/workbench/__init__.py`、`schemas.py`、`service.py`。
- 在 `backend/app/api/projects.py` 注册 `GET /api/v1/projects/{project_id}/workbench/summary`。
- 新增 `backend/tests/test_workbench_summary.py`。
- Schema 定义项目、需求、测试点、测试用例、AI 任务和 Envelope 响应结构；状态字典完整，缺失状态补零。
- API 复用项目 `project.read` 授权检查；对 `requirement.read`、`test_point.read`、`test_case.read`、`ai_task.read` 独立检查权限。
- Service 使用只读聚合 SQL 读取真实业务数据；无区域权限返回 `{"available": false}`；项目归档状态允许读取；排除软删除项目。
- 需求最新版本查询限定未删除文档，避免软删除文档影响最新版本统计。
- AI 任务仅聚合项目级 AITask 当前持久化状态；不读取 Attempt、TaskEvent、Outbox，不解析 result_resource，不建立 SSE。

## 2. 代码与自动化证据

- 实施提交：`a6519195f00d5754f55a51ed72bb610365367df3`。
- GitHub Backend CI：Run ID `50640794903`，用户确认最终通过。
- 用户本机执行后端门禁，全部通过：
  - `python -m ruff format --check app tests`
  - `python -m ruff check app tests`
  - `python -m mypy app`：69 source files，no issues found。
  - `python -m pytest tests/test_workbench_summary.py -q`：3 passed。
- OpenAPI 检查：Summary 路径已注册，方法为 GET。FastAPI 顶层 `app.routes` 未扁平列出该路径，但 OpenAPI 路由注册结果为 True；该现象与当前延迟解析 IncludedRouter 行为一致，不构成失败。
- E2E 环境切换成功：数据库 preflight、Alembic migration、runtime ACL / catalog verification、API / Worker 启动和 Worker heartbeat 均通过。环境启动不替代真实 API 权限验收。

## 3. 真实 API 验收证据

- 未携带认证访问 `/api/v1/me` 与 Summary 路径，均返回 HTTP 401，错误码 `UNAUTHENTICATED`。
- 浏览器登录会话恢复 `POST /api/v1/auth/refresh`：HTTP 200。
- 浏览器组织列表 `GET /api/v1/me/organizations`：HTTP 200。
- 组织项目列表 `GET /api/v1/organizations/{organization_id}/projects?page=1&page_size=20`：HTTP 200。
- 真实项目：`测试项目`，Key `TEST-PROJECT-01`，项目 ID `4d2b38be-adf4-401b-b8f5-ea0f356a852f`，状态 `active`。
- 真实 Summary API 成功返回 `{data, meta}` Envelope，包含 `project`、`requirements`、`test_points`、`test_cases`、`ai_tasks`、`generated_at` 和 `meta.request_id`。
- 本次样本数据：需求文档 2 份、待确认问题 6 项、active 测试点 118、active Case 236、AI 任务 succeeded 17 / failed 7。以上是验收时实际返回值，不是固定业务预期值。

## 4. 权限验收边界与遗留项

| 项目 | 结果 | 说明 |
|---|---|---|
| 已认证且有 `project.read` | 已通过 | 真实项目 Summary 返回成功 |
| 未认证访问 | 已通过 | `/api/v1/me` 与 Summary 均返回 401 / UNAUTHENTICATED |
| 无 `project.read` 真实账号 | 暂缓验证 | 当前没有可用的真实无权限账号；不创建额外账号，不把假项目 ID 当作权限验证 |
| 四个业务区域独立权限 | 自动化测试通过；真实账号 / 浏览器暂缓 | 专项测试验证独立权限传递；真实逐区域权限隔离仍未由浏览器账号验证 |

两项真实权限场景明确标记为未验证，不等同于通过。当前环境缺少合适账号，不作为 C-01 关闭阻塞项；后续如获得适用测试账号，可补充验收。

## 5. C-01 关闭结论

**C-01 正式关闭。** 代码实现、GitHub Backend CI、用户本机后端门禁、OpenAPI 注册、未认证拦截、登录会话恢复、组织 / 项目列表读取和真实项目 Summary API 读取均通过。

关闭范围不扩展为 C-02 的统计口径、租户隔离、归档 / 软删除、空数据、N+1 和 SQL 查询计划完整验收；这些仍属于 C-02。

## 6. 下一步唯一入口

进入 **G8-08-C-02：后端数据与安全验收**。先复核真实数据统计口径、组织与项目隔离、区域权限数据不泄露、归档 / 软删除、空数据和查询复杂度；按计划执行真实 PostgreSQL EXPLAIN (ANALYZE, BUFFERS)。不新增索引 Migration，除非实测证明必要并另行取得授权。

## 7. 新会话启动指令

继续项目先读 `docs/implementation/README.md`、V2.0 总计划、G8-08-A 契约、G8-08-C 实施计划与本建设记录；重新核对目标分支 HEAD、工作区和 CI。G8-08-B 已关闭，G8-08-C-01 已关闭；下一步唯一入口为 C-02 后端数据与安全验收。C-01 两项真实权限场景因缺少测试账号暂缓，不能标记为通过。不得创建新分支、擅自合并、改变冻结范围、创建 AI 任务或调用 Provider。

## 8. C-02 后端数据与安全验收及关闭（2026-12-20）

### 8.1 验收结论

**C-02 后端数据与安全技术验收通过并正式关闭，附明确暂缓项。** 本阶段完成 Workbench 统计口径、租户 / 项目隔离、数据库约束、真实关联数据、查询复杂度、PostgreSQL 查询计划及 Service 空数据行为检查。未把无法执行的真实账号 / 项目状态场景冒充通过。

### 8.2 数据与安全证据

- 统计口径复核：需求最新版本、当前分析、每题最新确认事件；测试点 / Case active 资产和批次；项目级 AITask 当前持久化状态，均与 G8-08-A 冻结契约一致。
- 数据库约束目录查询共 85 条约束，全部 validated。真实关联数据审计中，requirement_analyses 与 ai_tasks 关联组织 / 项目不匹配为 0；requirement_documents、ai_tasks、test_point_generation_batches、test_case_generation_batches 的组织 / 项目不匹配计数均为 0。
- 当前项目真实样本：需求文档 2、版本 2、分析 11（当前 2）、问题 21、确认事件 15、active 测试点 118、测试点批次 6、active Case 236、Case 批次 7、AI 任务 24。
- 需求待确认复杂 SQL 统计为 6，与 C-01 Summary API 返回的 pending_confirmation_count=6 一致。
- EXPLAIN (ANALYZE, BUFFERS) A-F 已执行：AI 任务聚合约 0.180 ms；测试点 active 计数约 0.316 ms；Case active 计数约 2.310 ms；测试点最新批次约 0.170 ms；Case 最新批次约 0.088 ms；需求待确认复杂查询约 0.648 ms。当前 E2E 数据规模下未发现性能问题或典型 N+1；不将小样本结论外推到生产规模。
- 当前无新增索引 / Migration 的依据，因此未修改数据库结构。

### 8.3 自动化测试与工程门禁

- 在 backend/tests/test_workbench_summary.py 新增 5 项 Service 层空数据 / 边界测试，覆盖无需求数据、无确认事件问题的待确认查询条件、无测试点 / 批次、无 Case / 批次、无 AI 任务状态补零。
- 用户本机同步至提交 cc2152ff8b8edc28a820f28b0cb0690a24cee386；backend 虚拟环境 Python 3.12.10。
- Ruff format --check 通过；Ruff check 通过；专项 pytest：8 passed。
- 用户确认 GitHub CI 通过。
- 新增测试是 Service 层自动化测试 / SQL 结构断言，不是完整真实 PostgreSQL 空项目集成测试。

### 8.4 暂缓项与风险

| 项目 | 状态 | 说明 |
|---|---|---|
| 区域权限真实账号隔离 | 暂缓，未验证 | 缺少不同区域权限的真实测试账号；不以代码审查 / 单测替代浏览器验证 |
| project.read 无权真实账号统一 404 | 暂缓，未验证 | 延续 C-01 暂缓项，当前无合适账号 |
| archived 项目真实读取 | 暂缓，未验证 | E2E 所有 6 个项目均 active / 未软删除 |
| 软删除项目真实隐藏 | 暂缓，未验证 | E2E 无软删除项目 |
| 真实空数据项目 | 暂缓，未验证 | E2E 无空数据项目；Service 单测覆盖零值行为 |
| analyses → ai_tasks 复合范围外键 | 结构性待评估 | 当前只有 ai_task_id 单列外键；现有数据无不匹配，本阶段不改 Migration |

### 8.5 范围边界与下一步

- 未修改业务 Service / API、数据库结构、Migration、Prompt、Provider、Worker、任务状态机或 SSE。
- 未创建 AI 任务、未调用 AI Provider。
- **C-02 正式关闭。下一步唯一入口：G8-08-C-03 前端工作台。**


## 9. C-03 前端工作台实施与关闭（2026-12-21）

### 实施内容

- 新增 `frontend/src/workbenchApi.ts`：Summary API Client 与 TypeScript 类型。
- 新增 `frontend/src/ProjectWorkbenchPage.tsx`：只读展示项目、需求、测试点、测试用例和 AI 任务摘要；覆盖加载、失败 / 手动重试、区域不可用、真实零数据、latest_batch=null、归档只读和组织归属校验。
- 新增 `frontend/src/ProjectWorkbenchPage.test.tsx`，新增页面测试 7 项；`frontend/src/styles.css` 增加局部样式并复用既有主题变量。
- C-03 未提前修改 App 路由、组织首页、项目列表或 TaskCenter；这些集成工作严格留在 C-04。

### 验收证据

- 实施 / 修正提交：`c52e56160781297d0fe6e426fc07d28c66d264b0`、`fcc4b6c45cdfea1ba51266bcd4e79f90f50a45f9`、`b02e6ce39edcac4c36e4f621b9593dfb3fc3e4a1`。
- 初次 CI 的两项测试暴露自动 Query retry 导致的时序不稳定；修正为工作台 Query `retry:false` 后，Frontend CI Run `50648728108`、Staging Compose Validation `50648728070`、Shell Script Line Endings `50648728112` 均 Success。
- 用户本机在 `f03a19b72b699fae031431801b5903a44f670095` 执行 format / lint / typecheck / test / build 全部通过；13 个测试文件、83 / 83 tests；lint 0 errors、6 条既有 warnings。
- 工作台在 C-03 完成后尚未接入正式路由，因此不把单页测试当作浏览器验收；真实路由浏览器验收由 C-04 完成。

**结论：C-03 正式关闭。**

## 10. C-04 路由、导航与只读边界实施与关闭（2026-12-21）

### 实施内容

- 新增 `/projects/:projectId/workbench`；保留原 `/projects/:projectId` 项目管理详情路由，不重定向。
- 组织首页、项目中心正常项目入口指向工作台；工作台导航到需求、测试点、测试用例、AI 任务中心时传递 `projectId`。
- TaskCenter 兼容 `projectId` 查询参数，处理项目列表加载竞态与组织归属校验；既有 G8-07 任务 / 批次深链格式保持不变。
- 归档项目隐藏业务操作导航与项目管理写入口；正常项目工作台显示“项目管理”入口，返回原管理详情页。项目编辑能力未删除，入口可发现性已修复。
- 用户决定全站功能完成后再统一做页面视觉 / 交互改造，本阶段不做视觉重构。

### 验收证据

- 主要提交：`e04c263e2ccfbe96162db65d62150d2c86406da0`、`b9a12a9973fe8870cc966adfb1a5ee2af89e3176`、`30fd958120aecec7a5dd52c4f702779997f25e69`；项目管理入口修复：`3692de68b3151ba72428f2b33bfd2d3400b43ed9`、`ffc43b29180a7bb9b7e2b572e2809efccc8d314c`；自动格式化提交：`dce140622782520306ea0a15ec2a1b7f4223f1f4`。
- 最终功能修复提交 `ffc43b2` 对应 Frontend CI Run `50651547469`、Staging Compose Validation Run `50651547634`、Shell Script Line Endings Run `50651547428` 均 Success。后续 `dce1406` 仅格式化项目管理入口 JSX，不改变功能。
- 用户本机在 `dce140622782520306ea0a15ec2a1b7f4223f1f4` 执行 format / lint / typecheck / test / build 全部通过；13 个测试文件、86 / 86 tests；lint 0 errors、6 条既有 warnings。
- 用户于 2026-12-21 明确确认真实浏览器验收通过，覆盖：正常项目工作台的项目管理入口及编辑功能、归档项目只读入口、G8-07 历史深链兼容、组织切换上下文隔离。未提供截图，不声称存在截图证据。

**结论：C-04 正式关闭。**

## 11. C-05 整体验收与交接（已关闭）

- C-00～C-04 均已完成并正式关闭；C-05 负责最后一次整体状态复核、文档 / 索引一致性和交接。
- C-01 真实无 `project.read` 账号统一 404、四个业务区域真实账号隔离，以及 C-02 archived / 软删除 / 真实空项目场景仍为原记录中的暂缓项，不能写成已通过；不阻塞 C-03 / C-04 关闭。
- 本阶段未修改后端、数据库 / Migration、Prompt、Provider、Worker、任务状态机或 SSE；未创建 AI 任务或调用 Provider。
- C-05 不包含页面视觉改造；统一 UI/UX 梳理留待全站功能完成后的独立阶段。G8-08-D SQL 分页优化不属于 C-05。


## 12. G8-08-C-05 最终交接与阶段关闭（2026-12-21）

### 最终复核

- 用户本机执行 `git pull --ff-only origin refactor/v2.0.0-architecture`，从 `dce140622782520306ea0a15ec2a1b7f4223f1f4` 快进至 `5bce6ab6520d2a9d14663223cbdbba34f717968e`。
- 用户提供的最终状态为 HEAD `5bce6ab6520d2a9d14663223cbdbba34f717968e`，分支 `refactor/v2.0.0-architecture...origin/refactor/v2.0.0-architecture`，工作区干净。
- 已核对 G8-08-C 实施计划、建设记录、`docs/implementation/README.md` 与 V2.0 总计划的状态、交付证据、暂缓项和下一步描述；C-03 / C-04 已关闭且证据一致。
- C-01 的无 `project.read` 真实账号统一 404、四个业务区域真实账号隔离，以及 C-02 archived / 软删除 / 真实空项目场景仍明确为暂缓、未验证；未将它们写成通过。
- C-05 为整体验收和文档交接，不新增业务代码；代码、CI、本机门禁和浏览器验收证据引用各子阶段记录，不以文档复核替代技术验收。

### 阶段关闭结论

**G8-08-C-05 正式关闭；G8-08-C（C-00～C-05）整体正式完成。**

- 项目级只读工作台 API、前端页面、路由导航、归档只读边界及项目管理入口均已交付。
- C 阶段文档与实施索引完成交接。
- 未新增数据库结构 / Migration，未修改 Prompt、Provider、Worker、任务状态机或 SSE；未创建 AI 任务、未调用 Provider。
- 页面视觉 / 交互统一改造按用户决定留待全站功能完成后的独立 UI/UX 阶段。

### 下一阶段入口

- 下一步唯一入口：**G8-08-D 组织项目列表 SQL 分页优化只读实施准备**。
- 本记录不构成 D 的代码实施授权；D 需先完成只读基线、查询路径和性能 / 分页契约复核，再单独确认实施范围。
