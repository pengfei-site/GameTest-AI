# PR-08 Slice 08 / G8-08-C 项目级工作台实施计划

- 状态：**C-00～C-05 全部完成并正式关闭；G8-08-C 阶段交付完成**
- 版本：V1.0
- 计划基线：2026-12-20
- 目标分支：`refactor/v2.0.0-architecture`
- 只读基线 HEAD：`b3514a6f684b94e113082ec232335d167203c484`
- 上位规范：[V2.0 总计划](../V2.0%20实际建设总计划与交付管理规范.md)
- 冻结设计：[G8-08-A 工作台基础设计与数据契约](PR-08-Slice-08-G8-08-A-工作台基础设计与数据契约.md)
- 前置阶段：[G8-08-B 实施计划](PR-08-Slice-08-G8-08-B-组织级首页实施计划.md) · [G8-08-B 建设记录](PR-08-Slice-08-G8-08-B-组织级首页建设记录.md)
- 前置业务能力：[G8-07 AI 任务中心与 SSE 建设记录](PR-08-Slice-07-AI任务中心与SSE建设记录.md)

## 1. 文档职责与准入

本文规定 G8-08-C 的实施拆分、文件范围、依赖、风险和验收矩阵。G8-08-A 是产品/API/权限/统计/SQL 契约的权威来源；本文不得覆盖或自行改变其冻结字段、状态枚举和统计口径。实际执行证据写入 G8-08-C 建设记录。

G8-08-B 已正式关闭，允许进入 C 的计划冻结与后续实施准备。**本文的建立不等于代码实施授权。** C-01～C-05 只有在用户明确授权后才能开始。

### 1.1 本阶段目标

为每个项目提供只读工作台，聚合展示：
1. 项目基本信息；
2. 需求文档、最新版本解析状态、当前分析状态和待确认问题；
3. 测试点资产数量及生成批次状态；
4. 测试用例资产数量及生成批次状态；
5. 当前项目 AI 任务状态。

工作台提供进入现有业务中心的导航，不复制业务中心的创建、编辑、确认、生成、取消或重新发起操作。

### 1.2 明确不包含

- 不重建项目、需求、测试点、测试用例或 AI 任务中心。
- 不新增组织级聚合 API；不实施 G8-08-D 的组织项目列表 SQL 分页优化。
- 不新增表、Migration 或索引；索引仅能在真实 PostgreSQL 查询计划证明必要后另行评估。
- 不修改 Prompt、Schema、AI Provider、Worker、AITask 状态机、Attempt、TaskEvent、Outbox 或 SSE 协议。
- 不新增人工审核、AI Reviewer、模块编辑或模块管理页。
- 不展示最近活动时间线、组织级待办或未经数据库证实的指标。
- 不为验收创建 AI 任务、不调用 AI Provider、不制造 Token 消耗。
- 不把 G8-07 暂缓或未验证的断线恢复、任务分页、取消、重新发起重新标记为通过。

## 2. 已确认的路由决策

本决策经用户明确确认，作为 C 阶段路由实施基线：

| 路由 | C 阶段职责 | 兼容要求 |
|---|---|---|
| `/projects/:projectId` | 保留现有项目管理详情页 | 原有项目详情、编辑、归档/恢复、软删除能力和既有深链继续有效 |
| `/projects/:projectId/workbench` | 新增项目级只读工作台 | 新增路由，不替换旧详情路由 |
| `/` 组织首页项目入口 | 指向项目工作台 | 保留现有组织隔离和项目列表语义 |
| `/projects` 项目列表正常项目入口 | 指向项目工作台 | 项目管理列表、创建和已删除项目恢复职责不变 |

导航规则：
- 组织首页和项目列表中的正常项目入口统一导航至 `/projects/:projectId/workbench`。
- 工作台提供返回项目中心/项目管理详情的导航；项目管理入口是否显示必须依据项目状态及相应权限。
- archived 项目允许读取 summary；工作台不显示创建、编辑、生成等写操作入口。
- 旧路由不重定向到工作台，避免破坏现有项目管理深链。
- 不以隐藏前端按钮代替后端权限；所有写操作仍由既有 API 的服务端授权和业务状态校验保护。

## 3. 当前代码基线与复用点

只读核对基线为 HEAD `b3514a6f684b94e113082ec232335d167203c484`。

### 3.1 后端

| 文件 | 当前职责 / C 阶段决策 |
|---|---|
| `backend/app/api/projects.py` | 现有项目 API；复用 `_require_project_permission()` 的项目归属与 `project.read` 检查模式；新增 summary 路由应保持现有 Envelope |
| `backend/app/projects/service.py` | 现有项目 Repository / Service；可复用项目读取语义，不把组织列表 Python 分页带入 C |
| `backend/app/projects/models.py` | Project 状态含 active / archived，软删除由 `deleted_at` 表示；summary 排除软删除项目，允许 archived |
| `backend/app/requirements/models.py` | 需求文档、版本、分析、问题和确认事件的持久化模型；统计必须严格遵循 A 契约的最新版本 / 当前分析 / 最新事件口径 |
| `backend/app/requirements/service.py` | 现有需求业务服务；summary 不循环调用文档、分析或问题列表 API |
| `backend/app/test_points/models.py` | 测试点及生成批次模型；只做 COUNT / GROUP BY / 最新批次投影 |
| `backend/app/test_points/service.py` | 现有测试点业务服务；不加载正文、版本和逐条模块投影 |
| `backend/app/test_cases/models.py` | 测试用例及生成批次模型；只做 COUNT / GROUP BY / 最新批次投影 |
| `backend/app/test_cases/service.py` | 现有测试用例业务服务；不加载 Case Steps / Snapshot / Version History |
| `backend/app/ai_platform/models.py` | 包含 AI 任务持久化模型；仅按当前 AITask 状态聚合项目任务 |
| `backend/app/api/requirements.py`, `test_points.py`, `test_cases.py`, `ai_tasks.py` | 现有业务路由和权限常量参考；summary 不通过 HTTP 内部循环调用这些 API |

建议新增后端模块（最终命名以实施前复核的现有目录规范为准）：
- `backend/app/workbench/__init__.py`
- `backend/app/workbench/schemas.py`：summary 响应模型和区域可用性模型。
- `backend/app/workbench/service.py`：项目授权后的只读聚合 Service / Repository 查询编排。
- 在现有 API 路由注册处新增 `GET /projects/{project_id}/workbench/summary`（外部完整路径以应用 API prefix 为准，对应 A 契约 `/api/v1/projects/{project_id}/workbench/summary`）。
- 新增聚合 Service、路由和权限测试；不修改既有业务写 API。

### 3.2 前端

| 文件 | C 阶段动作 |
|---|---|
| `frontend/src/App.tsx` | 新增 workbench 路由；保留原 `ProjectDetailPage` 路由；更新页面标题 / 面包屑 |
| `frontend/src/ProjectsPage.tsx` | 保留项目管理列表和详情管理能力；将正常项目入口目标改为工作台路由 |
| `frontend/src/projectApi.ts` | 原项目管理 API 保持不变；summary API 独立放入新 Client |
| `frontend/src/ProjectWorkbenchPage.tsx` | 新增项目工作台页面 |
| `frontend/src/workbenchApi.ts` | 新增 summary GET Client 和类型引用 |
| `frontend/src/App.test.tsx` | 覆盖新增路由、旧路由兼容、页面标题 / 导航 |
| `frontend/src/ProjectsPage.test.tsx` | 覆盖项目列表入口指向 workbench、管理能力仍保留 |
| `frontend/src/ProjectWorkbenchPage.test.tsx` | 新增工作台数据、权限、空态、错误、归档只读、导航测试 |
| `frontend/src/styles.css` | 仅新增工作台所需局部样式，复用现有主题变量和响应式规范 |
| `frontend/README.md` | 同步项目工作台路由和页面职责 |
| `docs/implementation/README.md` | 阶段状态与唯一入口同步 |
| 本计划及 C 建设记录 | 记录实际变更、门禁、CI、浏览器证据和未验证项 |

Query Key 必须同时包含组织与项目上下文，例如：
`["project-workbench-summary", organizationId, projectId]`。
组织或项目上下文变化时不得短暂呈现上一项目摘要；无有效组织 / 项目时禁用请求。项目摘要响应中的 `organization_id` 必须与当前组织上下文一致，否则不得展示。

## 4. API Schema、权限和数据口径

本节仅摘要引用 G8-08-A；实施时以 A 文档完整 Schema、字段和状态枚举为准。

### 4.1 Endpoint

`GET /api/v1/projects/{project_id}/workbench/summary`

- UUID path 参数；无分页 Query。
- 只读、无副作用，成功响应使用现有 `{data, meta}` Envelope。
- 项目不存在、已软删除、跨组织或无 `project.read`：统一 404。
- archived 项目允许只读摘要。
- 无权限业务区域仅返回 `{ "available": false }`，不得泄露该区域计数、批次 ID、名称或时间。

### 4.2 区域权限矩阵

| 区域 | 权限 | 权限不足 |
|---|---|---|
| 项目基本信息 | `project.read` | 整个接口 404 |
| 需求 | `requirement.read` | 仅该区域 `available=false` |
| 测试点 | `test_point.read` | 仅该区域 `available=false` |
| 测试用例 | `test_case.read` | 仅该区域 `available=false` |
| AI 任务 | `ai_task.read` | 仅该区域 `available=false` |

授权依据必须来自当前登录 Principal 和数据库中的项目组织归属，不接受客户端传入 organization_id 作为授权事实。每条聚合 SQL 都限定已验证的 organization_id 与 project_id，并核验关联资源范围。

### 4.3 顶层 Schema

成功响应包含 `data.project`、`data.requirements`、`data.test_points`、`data.test_cases`、`data.ai_tasks`、`data.generated_at` 和 `meta.request_id`。

- `project`：id、organization_id、name、key、description、status、created_at、updated_at。
- `requirements`：available、document_count、documents_without_version_count、latest_version_parse_status_counts、current_analysis_status_counts、documents_without_current_analysis_count、pending_confirmation_count。
- `test_points` / `test_cases`：available、active_count、generation_batch_status_counts、latest_batch。
- `ai_tasks`：available、status_counts。
- `latest_batch`：id、batch_no、status、created_at、finished_at；无批次为 null。

所有状态计数字典必须返回 A 契约定义的完整状态键，缺少的状态补 0，不得省略。具体状态键和类型直接以 A 文档第 3 节为准，不在本文复制第二份可漂移定义。

### 4.4 统计口径要点

- 需求文档：排除软删除，包含 active / archived。
- 最新版本：每份文档按 `version_no DESC, id DESC` 唯一选取；无版本文档单独计数。
- 当前分析：只关联最新版本的 `is_current=true` 分析。
- 待确认问题：只统计当前分析 succeeded 的问题；每个问题取最新确认事件，无事件或最新动作 reopened 计 pending，resolved / revised 不计 pending；按问题 ID 计数。
- 测试点 / Case：只统计 active 资产，排除 deleted；批次按状态分组，最新批次按 `created_at DESC, id DESC`。
- AI 任务：只统计 `AITask.project_id = 当前项目`，按持久化当前状态分组；不统计 project_id 为空的组织级任务。
- 不查询 Attempt、TaskEvent、Outbox，不解析 result_resource，不在工作台建立 SSE 连接。

## 5. SQL 查询与性能策略

固定数量集合查询，允许将相关统计合并；逻辑统计单元及详细 SQL 模式以 A 文档第 6 节为准。禁止循环逐文档、逐问题、逐批次、逐测试点或逐 Case 查询；禁止加载完整实体集合后在 Python 中 len()；禁止读取大字段正文 / JSONB。

优先使用：
- CTE / window function 或 PostgreSQL DISTINCT ON 选最新版本和最新确认事件；
- COUNT(*)、GROUP BY status；
- ORDER BY created_at DESC, id DESC LIMIT 1 选最新批次；
- Service 层补齐状态零值；
- 查询只选择必要列。

性能验收：
- 用真实 PostgreSQL 数据执行 EXPLAIN (ANALYZE, BUFFERS)，记录代表性数据量、查询计划、扫描行数、Buffers 和执行时间。
- 不因候选索引直接新增 Migration；只有实测证明必要，另行提出变更并获得授权。
- C 不实现组织项目列表 SQL 分页；该项属于 G8-08-D。
- 不宣称设计阶段已完成性能验证。

## 6. 实施步骤与依赖

| 步骤 | 工作范围 | 主要文件 / 交付 | 依赖与退出条件 |
|---|---|---|---|
| C-00 只读准备 | 核对 A 契约、目标 HEAD、项目 API / 权限、模型、路由、G8-07 复用边界；确认路由方案 | 本计划、只读审查结论 | 已完成；不改业务代码 |
| C-01 后端 Schema / 聚合 API | 定义响应模型；新增只读 Repository / Service；新增 summary GET；按区域权限返回数据或不可用 | 新增 `backend/app/workbench/*`、API 路由注册及后端测试 | **已关闭**：代码、CI、本机后端门禁、OpenAPI 注册、未认证拦截及真实项目 Summary 读取通过；真实无 project.read 账号与区域权限浏览器验证暂缓，详见 C 建设记录 |
| C-02 后端数据与安全验收 | 验证统计口径、租户隔离、区域权限、归档 / 软删除、空数据、N+1 和查询计划 | 后端单元 / PostgreSQL 集成测试、EXPLAIN 记录 | C-01 完成；真实 PostgreSQL 可用；不新增索引 Migration |
| C-03 前端工作台 | 新增页面、API Client、类型、加载 / 错误 / 无权限 / 零数据状态和区域摘要 | `ProjectWorkbenchPage.tsx`、`workbenchApi.ts`、对应测试 / CSS | **已关闭**：13 files / 83 tests，本机五项门禁与 Frontend CI 通过；路由浏览器验收由 C-04 承接 |
| C-04 路由、导航与只读边界 | 新增 workbench 子路由；保留管理详情旧路由；组织首页 / 项目列表入口改指工作台；归档只读；复用业务中心导航和 G8-07 深链 | `App.tsx`、`ProjectsPage.tsx`、路由与页面测试 | **已关闭**：CI、本机 86 tests 与五项门禁、项目管理入口修复、真实浏览器验收通过 |
| C-05 整体验收与交接 | 质量门禁、CI、真实浏览器、文档和阶段记录同步 | C 建设记录、README、实施索引、总计划 | C-01～C-04 完成；用户本机和浏览器验收明确确认 |

## 7. 验收矩阵

### 7.1 API / 数据验收

| ID | 验收项 | 通过标准 |
|---|---|---|
| C-API-001 | API 契约 | 路径、Envelope、Schema 与 G8-08-A 一致；GET 无副作用 |
| C-API-002 | 项目授权 | project.read 通过才返回摘要；不存在 / 软删除 / 跨组织 / 无权均为 404 |
| C-API-003 | 区域权限 | 四个业务区域独立授权；无权区域只有 available=false |
| C-API-004 | 组织与项目隔离 | 所有统计限定验证后的 organization_id + project_id |
| C-API-005 | 需求最新版本 | 每文档唯一最新版本；无版本计数准确 |
| C-API-006 | 当前分析 | 只统计最新版本 is_current 分析 |
| C-API-007 | 待确认问题 | 最新事件口径正确，按 question 唯一计数 |
| C-API-008 | 测试点 | active 数量与批次状态分布准确，排除 deleted |
| C-API-009 | 测试用例 | active 数量与批次状态分布准确，排除 deleted |
| C-API-010 | AI 任务 | 仅项目级 AITask 当前状态；不混入组织级任务 |
| C-API-011 | 状态字典 | 所有状态键完整；无记录状态为 0 |
| C-API-012 | 空数据 | 零计数、完整状态键、latest_batch=null |
| C-API-013 | archived 项目 | 可以读取摘要；写操作仍由既有 API 状态校验 |
| C-API-014 | 查询复杂度 | 无 N+1；查询次数不随项目资源数量线性增长 |
| C-API-015 | SQL 性能 | 真实 PostgreSQL EXPLAIN ANALYZE / BUFFERS 有记录；不虚报通过 |
| C-API-016 | 只读性 | summary 请求不写库、不创建任务、不触发 Provider / Worker |

### 7.2 前端 / 浏览器验收

| ID | 验收项 | 通过标准 |
|---|---|---|
| C-UI-001 | 组织首页入口 | 项目卡片进入正确项目 workbench |
| C-UI-002 | 项目列表入口 | 正常项目入口进入 workbench；创建 / 恢复等管理能力仍在项目中心 |
| C-UI-003 | 旧管理路由兼容 | `/projects/:projectId` 仍打开原管理详情，不发生重定向或功能丢失 |
| C-UI-004 | 工作台路由刷新 | 直接访问 / 刷新 workbench URL 可恢复正确项目 |
| C-UI-005 | 项目上下文隔离 | 切换组织 / 项目后不闪现旧摘要；响应归属校验正确 |
| C-UI-006 | 项目基本信息 | 与项目 API 一致，显示 active / archived 状态 |
| C-UI-007 | 需求区域 | 展示文档、解析、分析和待确认真实统计 |
| C-UI-008 | 测试点区域 | 展示 active 数量、批次状态和最新批次 |
| C-UI-009 | 测试用例区域 | 展示 active 数量、批次状态和最新批次 |
| C-UI-010 | AI 任务区域 | 展示持久化任务状态统计，不自行推断状态 |
| C-UI-011 | 区域无权限 | 显示无权限，不伪装成零数据 |
| C-UI-012 | 真实零数据 | 显示零数据空态，状态字典完整 |
| C-UI-013 | 请求失败 | 显示错误和重试，不显示为零 |
| C-UI-014 | 归档项目 | 工作台可读；不出现创建 / 编辑 / 生成入口 |
| C-UI-015 | 业务导航 | 跳转既有业务中心，G8-07 三类 result_resource 深链格式不变 |
| C-UI-016 | 响应式 / 主题 | 320 / 768 / 1280 / 1440px；Light / Dark；无整体横向溢出 |
| C-UI-017 | 可访问性 | 键盘可操作、focus-visible、语义标签和现有前端规范符合 |
| C-UI-018 | 不触发 AI | 验收全过程不创建任务、不调用 AI Provider |

### 7.3 工程门禁

沿用前端现有门禁：
`npm.cmd run format`、`npm.cmd run lint`、`npm.cmd run typecheck`、`npm.cmd run test`、`npm.cmd run build`。

后端按现有 CI 约定执行 Ruff、Mypy、pytest、OpenAPI Contract、PostgreSQL 集成测试和适用的迁移检查。CI 成功不能替代用户本机门禁与真实浏览器验收；用户实际执行结果和确认应单独记录。

## 8. 风险与控制

| 风险 | 控制 |
|---|---|
| 需求待确认数把历史分析问题重复计数 | 仅最新版本、当前分析 succeeded、每题最新确认事件；建立边界数据测试 |
| 区域权限不足泄露资源存在性 | 无权区域严格只返回 available=false；权限测试断言响应无额外字段 |
| 组织 / 项目 ID 过滤遗漏 | 每条 SQL 使用已验证的双重范围；跨组织、同组织跨项目测试 |
| 项目旧路由被替换导致管理深链失效 | 保留 `/projects/:projectId` 原职责，新增 workbench 子路由 |
| 归档项目出现写操作入口 | UI 只读状态与入口双重测试；后端原 API 授权 / 状态校验不变 |
| 聚合查询加载大量正文或产生 N+1 | 仅投影必要列、COUNT / GROUP BY、窗口函数；SQL 查询数测试 |
| 缓存跨组织或跨项目展示旧数据 | Query Key 包含 organizationId + projectId；响应归属校验；切换测试 |
| 过早新增索引或进入 D | 只记录 EXPLAIN 证据；任何 Migration / 分页优化另行授权 |
| G8-07 未验收项被误记为通过 | 复用已有契约，不扩大本阶段验收范围 |

## 9. 当前状态与下一步

- C-00：只读实施准备完成；用户确认项目路由决策。
- C-01：后端 Schema / 聚合 API 已实施并正式关闭。代码、CI、本机后端门禁、OpenAPI 路由注册、未认证拦截、登录会话恢复、组织 / 项目列表读取及真实项目 Summary API 读取均已验证。
- C-01 权限遗留：当前没有无 `project.read` 权限的真实账号，因此真实账号统一 404 场景暂缓；四个业务区域独立权限已有后端专项自动化测试，但真实账号 / 浏览器隔离验证暂缓。两项均明确保留为未验证，不阻塞 C-01 关闭。
- C-02：后端数据与安全技术验收已完成并正式关闭；验收范围、证据、暂缓项和结构性风险见第 11 节及 G8-08-C 建设记录。
- C-03：前端工作台已实施并正式关闭；页面专项测试 7 项，C-03 总体验收由 C-04 路由接入后完成浏览器验收。
- C-04：路由、导航、归档只读边界和项目管理入口修复已实施并正式关闭；最终 CI、本机门禁和真实浏览器验收通过。
- C-05：已完成最终状态复核、文档 / 索引一致性核对与用户本机同步确认，正式关闭。
- G8-08-D：尚未开始；组织项目列表 SQL 分页优化仍属于 D。
- G8-08-C：C-00～C-05 全部正式关闭，阶段交付完成。下一步唯一入口为 G8-08-D 只读实施准备；不代表已授权 D 代码实施。页面视觉改造留待全站功能完成后的独立 UI/UX 阶段。


## 10. C-01 后端 Schema / 聚合 API 实施与关闭（2026-12-20）

### 实施范围

- 新增 `backend/app/workbench/schemas.py` 与 `service.py`，并在 `backend/app/api/projects.py` 注册只读 GET `/api/v1/projects/{project_id}/workbench/summary`。
- 新增 `backend/tests/test_workbench_summary.py`，覆盖状态字典零值填充、区域权限独立传递、缺少 `project.read` 时统一 404。
- Service 聚合真实项目、需求、测试点、测试用例和项目级 AITask 持久化数据；无区域权限返回 `available=false`；不查询 Attempt / TaskEvent / Outbox，不触发 SSE。
- 未修改数据库结构、Migration、Prompt、AI Provider、Worker、任务状态机或既有业务写 API；未创建 AI 任务、未调用 Provider。

### 代码与自动化证据

- 实施提交：`a6519195f00d5754f55a51ed72bb610365367df3`，分支 `refactor/v2.0.0-architecture`。
- GitHub Backend CI：Run ID `50640794903`，用户确认最终通过。
- 用户本机后端门禁通过：Ruff format check、Ruff check、Mypy（69 source files，no issues）、专项 pytest（3 passed）。
- OpenAPI 检查确认路径 `/api/v1/projects/{project_id}/workbench/summary` 已注册且包含 GET。
- E2E 环境切换成功；PostgreSQL preflight、migration、runtime ACL / catalog verification、API / Worker 启动和 Worker heartbeat 均通过。该环境启动证据不替代下列 API 权限验收。

### 真实 API 验收

- 未携带认证访问 `/api/v1/me` 与 Summary 路径均返回 HTTP 401、`UNAUTHENTICATED`。
- 浏览器 `POST /api/v1/auth/refresh` 与 `GET /api/v1/me/organizations` 均返回 HTTP 200；组织项目列表 GET 返回 HTTP 200。
- 真实项目 `4d2b38be-adf4-401b-b8f5-ea0f356a852f` 的 Summary API 返回成功 Envelope，包含 `project`、`requirements`、`test_points`、`test_cases`、`ai_tasks`、`generated_at` 和 `meta.request_id`。真实返回包含需求 2 份、待确认 6 项、active 测试点 118、active Case 236、AI 任务 succeeded 17 / failed 7；这些值仅作为本次验收样本，不构成固定预期值。
- 用户未提供真实无 `project.read` 权限账号，因此真实账号统一 404 场景暂缓；四个业务区域独立权限已有专项自动化测试，但真实账号 / 浏览器逐区域隔离尚未验证。不得将两项暂缓项记为真实验收通过。

### 关闭结论

- **C-01 正式关闭**：实现、GitHub Backend CI、用户本机后端门禁、OpenAPI 注册、未认证拦截和真实项目 Summary 读取均通过。
- 两项真实权限场景因当前缺少合适测试账号暂缓，作为 C 阶段后续补充验收项保留；不为此创建额外账号或扩大本阶段范围。
- 下一步唯一入口：C-02 后端数据与安全验收。C-02 仍须按计划核查统计口径、租户隔离、归档 / 软删除、空数据、N+1 和真实 PostgreSQL 查询计划；不得把 C-01 的专项测试代替 C-02 验收。


## 11. C-02 后端数据与安全验收及关闭（2026-12-20）

### 验收范围与证据

- 只读审查 Workbench Schema、Service、API 权限入口及关联业务模型；统计口径与 G8-08-A 冻结契约一致，查询按已验证的 organization_id + project_id 限定范围。
- 数据库约束目录检查共 85 条约束，全部 validated；真实关联数据审计未发现组织 / 项目范围不匹配。
- 真实 PostgreSQL EXPLAIN (ANALYZE, BUFFERS) 覆盖 AI 任务聚合、测试点 / Case active 资产计数、两类最新批次及需求待确认复杂查询（A-F）。当前 E2E 样本下各查询执行时间均低于 3 ms；需求待确认 SQL 结果为 6，与 Summary API 返回的 6 一致。结论仅适用于当前 E2E 数据规模，不外推生产规模。
- 查询复杂度审查未发现典型 N+1；当前数据量下 Seq Scan / Top-N Sort 成本可接受。未新增索引或 Migration。
- 新增 5 项 Service 层空数据 / 边界测试后，用户本机在 backend 虚拟环境执行 Ruff format --check、Ruff check 均通过，专项 pytest 8/8 通过；用户确认 GitHub CI 通过。最终验收提交：cc2152ff8b8edc28a820f28b0cb0690a24cee386。

### 暂缓项与结构性风险

- 当前 E2E 数据库没有 archived 项目、软删除项目或空数据项目；因此这些状态的真实 PostgreSQL / API 场景未验证。Service 空数据单测通过不等于真实数据库空项目验收通过。
- 当前没有不同区域权限的真实测试账号；四个业务区域真实账号 / 浏览器隔离验证仍暂缓。既有 project.read 无权真实账号统一 404 验证也继续暂缓。自动化测试和代码审查不冒充真实账号验证。
- requirement_analyses.ai_task_id 当前只有单列外键，没有组织 / 项目复合外键；现有数据未发现关联不匹配，记录为结构性待评估项。本阶段不修改 Migration。

### 关闭结论

**C-02 后端数据与安全技术验收通过并正式关闭（附明确暂缓项）。** 已完成的代码审查、数据库约束与关联数据审计、真实 PostgreSQL 查询计划、统计一致性和自动化测试均达到本阶段技术验收要求。上述真实权限账号、archived / soft-delete / 空项目场景保留为后续可用测试数据和账号具备后的补充验证，不记录为通过，也不阻塞本阶段关闭。

未修改业务 Service / API、数据库结构、Migration、Prompt、Provider、Worker、任务状态机或 SSE；未创建 AI 任务、未调用 Provider。


## 12. G8-08-C-03 前端工作台实施与验收关闭（2026-12-21）

### 实施范围与交付

- 新增 `frontend/src/workbenchApi.ts`：项目 Summary GET Client 与 TypeScript 响应类型。
- 新增 `frontend/src/ProjectWorkbenchPage.tsx`：只读工作台，展示项目、需求、测试点、测试用例和 AI 任务摘要；覆盖加载、错误 / 手动重试、区域不可用、零数据、latest_batch=null、归档只读及组织归属校验。
- 新增 `frontend/src/ProjectWorkbenchPage.test.tsx`：7 项页面测试，覆盖主要状态与权限边界。
- `frontend/src/styles.css` 增加局部工作台样式，复用现有主题变量与响应式体系。
- C-03 严格未修改 `App.tsx`、组织首页、项目列表和 TaskCenter；路由及导航集成留在 C-04。

### 代码、CI 与本机门禁

- 实现与修正提交：`c52e56160781297d0fe6e426fc07d28c66d264b0`、`fcc4b6c45cdfea1ba51266bcd4e79f90f50a45f9`、`b02e6ce39edcac4c36e4f621b9593dfb3fc3e4a1`。
- 初次 Frontend CI 的两项测试曾因 Query 自动重试时序失败；将工作台 Query 设为 `retry:false` 后修正。最终 Frontend CI Run `50648728108`、Staging Compose Validation `50648728070`、Shell Script Line Endings `50648728112` 均成功。
- 用户本机在 HEAD `f03a19b72b699fae031431801b5903a44f670095` 执行 format、lint、typecheck、test、build 全部通过；Vitest 13 files / 83 tests passed，lint 0 errors、6 条既有 warnings。
- C-03 页面未在本步骤单独进行真实路由浏览器验收；页面接入正式路由后与 C-04 一并验收。

### 关闭结论

**C-03 正式关闭。** 页面实现、专项自动化、GitHub CI 和用户本机质量门禁通过；路由集成及真实浏览器验收由 C-04 承接并已完成。未扩大为 UI/UX 重构。

## 13. G8-08-C-04 路由、导航与只读边界实施及验收关闭（2026-12-21）

### 实施范围与交付

- 新增 `/projects/:projectId/workbench` 路由，保留 `/projects/:projectId` 原项目管理详情页及其生命周期操作，不重定向旧路由。
- 组织首页和项目中心正常项目入口统一指向工作台；工作台业务中心导航携带 `projectId`。
- TaskCenter 增加兼容 `projectId` 查询参数的项目上下文初始化与组织归属校验；保留原 G8-07 任务详情 / 批次深链格式。
- 归档项目隐藏需求、测试点、测试用例、AI 任务中心业务导航及项目管理写入口；正常项目显示“项目管理”入口，跳转原管理详情页，恢复编辑功能可发现性。
- 新增路由、旧路由兼容、项目入口、深链上下文、归档只读及项目管理入口测试。
- 按用户决定，本阶段不开展页面视觉重构；全站功能完成后统一进行 UI/UX 梳理。

### 代码、CI 与本机门禁

- 主要实施提交：`e04c263e2ccfbe96162db65d62150d2c86406da0`、`b9a12a9973fe8870cc966adfb1a5ee2af89e3176`、`30fd958120aecec7a5dd52c4f702779997f25e69`；后续项目管理入口修复：`3692de68b3151ba72428f2b33bfd2d3400b43ed9`、`ffc43b29180a7bb9b7e2b572e2809efccc8d314c`；GitHub 自动格式化提交：`dce140622782520306ea0a15ec2a1b7f4223f1f4`。
- 最终修复提交 `ffc43b2` 对应 Frontend CI Run `50651547469`、Staging Compose Validation Run `50651547634`、Shell Script Line Endings Run `50651547428` 均成功。CI 直接验证 SHA 为 `ffc43b2`；随后 `dce1406` 仅为 Prettier 排版提交，不改变功能。
- 用户本机在 HEAD `dce140622782520306ea0a15ec2a1b7f4223f1f4` 执行 format、lint、typecheck、test、build 全部通过；Vitest 13 files / 86 tests passed，lint 0 errors、6 条既有 warnings。
- 用户于 2026-12-21 明确确认真实浏览器验收通过，覆盖正常项目管理入口与编辑功能、归档项目只读边界、G8-07 历史深链兼容和组织切换上下文隔离。未提供截图，不声称存在截图证据。

### 关闭结论

**C-04 正式关闭。** 路由兼容、导航、归档只读边界、项目管理入口恢复、GitHub CI、用户本机质量门禁和真实浏览器验收均完成。没有修改后端、数据库 / Migration、Prompt、Provider、Worker、任务状态机或 SSE；没有创建 AI 任务或调用 Provider。

## 14. C-05 整体验收与交接关闭

- C-00～C-04 已分别完成并关闭；C-05 完成最后一次整体验收与交接复核，G8-08-C 全阶段正式关闭。
- 用户于 2026-12-21 同步文档至 HEAD `5bce6ab6520d2a9d14663223cbdbba34f717968e`，`git pull --ff-only` 成功，`git status --short --branch` 显示工作区干净且与 origin 同步。
- 已核对实施计划、建设记录、实施索引和 V2.0 总计划：C-03 / C-04 关闭状态、验收证据、暂缓项和范围边界一致；C-01 / C-02 暂缓项仍明确标记为未验证。
- C-05 为整体验收 / 文档交接步骤，不引入业务代码变更；无需重复运行代码门禁。代码门禁、CI 和浏览器证据分别引用 C-01～C-04 的阶段记录。
- **结论：G8-08-C-05 正式关闭，G8-08-C 全阶段交付完成。**
- 下一步唯一入口：G8-08-D 组织项目列表 SQL 分页优化的只读实施准备；D 的代码实施仍须单独明确授权。
- 页面视觉 / 交互统一改造留待全站功能完成后的独立 UI/UX 阶段，不属于 G8-08-C 或 G8-08-D。


## 15. G8-08-C 全阶段关闭与后续交接（2026-12-21）

- **阶段结论**：C-00～C-05 全部完成并正式关闭，G8-08-C 项目级工作台交付完成。
- **最终同步证据**：用户本机已从 `dce140622782520306ea0a15ec2a1b7f4223f1f4` 快进同步至文档交接 HEAD `5bce6ab6520d2a9d14663223cbdbba34f717968e`；与远端分支一致，工作区干净。
- **交接核对**：实施计划、建设记录、实施索引、V2.0 总计划的当前状态与下一步一致；C-03 / C-04 真实浏览器验收由用户明确确认；C-01 / C-02 暂缓验证项保留，不作通过声明。
- **范围边界**：C-05 仅做整体状态复核与文档交接，不增加代码变更，不重跑既有代码门禁，不触碰数据库 / Migration / AI Provider / Worker / 任务状态机 / SSE。
- **下一步唯一入口**：G8-08-D 组织项目列表 SQL 分页优化只读实施准备。只读准备完成后，另行确认 D 的实施范围和代码授权。
- **延后事项**：统一 UI/UX 改造留待全站功能完成后的独立阶段。
