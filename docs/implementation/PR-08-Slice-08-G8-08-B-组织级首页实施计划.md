# PR-08 Slice 08 / G8-08-B 组织级首页实施计划

- 状态：**B-00、B-01、B-02、B-03、B-04 已关闭；B-05 阶段整体验收与交接已关闭；G8-08-B 全部步骤完成**；版本 V2.5；日期 2026-12-20
- 仓库 `pengfei-site/GameTest-AI`；分支 `refactor/v2.0.0-architecture`
- B-00 远端审查 HEAD `1553cd8d8298720fd5c749da81985ca8044787ed`；用户本地已快进同步至 `d432ae1f0f22817a8dac7cbcb15e1a8cf5195c1b`，工作区干净
- 上位规范：[V2.0 总计划](../V2.0%20实际建设总计划与交付管理规范.md)
- 设计契约：[G8-08-A](PR-08-Slice-08-G8-08-A-工作台基础设计与数据契约.md)
- 建设记录：[G8-08-B](PR-08-Slice-08-G8-08-B-组织级首页建设记录.md)

## 1. 文档职责

总计划规定交付规范；G8-08-A 冻结产品 / API / 权限 / 统计契约；本文规定 B 的实施步骤；建设记录保存实际执行证据。本文不取代上位规范或契约。发生冲突先停止相关实现并核对总计划 / ADR / 契约。聊天记录不是工程事实来源。

## 2. 目标与范围

将登录后的 `/` 从静态欢迎页升级为组织级首页：展示当前组织真实可访问的项目列表、名称 / Key / 状态、项目入口和现有业务中心快捷入口。覆盖组织切换、加载、空、错误、无权限、分页、窄屏和主题状态。

必须交付：复用 `activeOrganizationId` 和 `listProjects`；显示项目名称、Key、active / archived 状态；项目入口暂时复用 `/projects/:projectId`；快捷入口复用 `/projects`、`/requirements`、`/test-points`、`/test-cases`、`/tasks`；区分无组织、无项目、加载、403 和普通错误；组织切换不残留旧组织数据 / 旧项目上下文；更新首页旧文案和测试。

明确不做：不新增组织聚合 API，不统计跨项目待确认 / AI 任务，不展示最近活动或虚构指标；不实现项目级 summary，不把项目详情提前改为项目工作台（属于 C）；不改项目列表后端 SQL 分页；不复制业务中心写操作；不改 G8-07 SSE / 取消 / 重新发起 / 深链契约；不改认证、RBAC、DB、Migration、Prompt、Provider；不制造 AI 任务或调用 Provider。

## 3. 已核实的代码基线

| 文件 | 事实与约束 |
|---|---|
| `frontend/src/App.tsx` | `/` 为静态 `Home`；五个业务中心路由已存在。复用路由 / 应用壳 |
| `frontend/src/authStore.ts` | 组织列表和当前组织 ID 在 Zustand；切换只更新状态，不另建组织状态 |
| `frontend/src/projectApi.ts` | `listProjects(orgId,page,pageSize)` 已有，返回 `meta.total`，直接复用 |
| `backend/app/api/projects.py` | 项目列表使用 `project.read`，返回分页 meta；403 不得当空列表 |
| `backend/app/projects/service.py` | 组织项目当前全量读取，API 层 Python 切片；B 不改后端查询 |
| `frontend/src/ProjectsPage.tsx` | 已有项目状态映射、分页、空 / 错状态和详情入口；复用语义，不复制管理页 |
| `frontend/src/App.test.tsx` | 仍断言旧首页文案；必须更新为组织首页测试 |
| `frontend/src/styles.css` | 旧首页样式、CSS 变量和局部响应式规则；应用壳 248px 侧栏，检查窄屏溢出 |
| `frontend/README.md` | 当前应用边界描述落后，需同步 |

### 组织切换风险

QueryClient 是应用级单例，默认 staleTime 30 秒。项目列表 key 含组织 ID，但 Shell 无统一缓存切换策略；其他业务页还有本地项目选择状态。B-00 必须盘点所有业务页 Query keys 和本地项目选择；B-03 覆盖全应用受影响页面。不得只清 Home 缓存，也不得未经验证直接全局 `queryClient.clear()`。快速切换时旧请求不得覆盖当前组织。

### B-00 远端基线复核结果（2026-12-20）

**Git / 版本基线**
- 已核验远端分支 `refactor/v2.0.0-architecture` 的 HEAD 为 `1553cd8d8298720fd5c749da81985ca8044787ed`。
- B-00 审查涉及的核心前端代码文件（App、Auth Store、Project API、项目 / 需求 / 测试点 / 测试用例 / AI 任务页面、CSS 和主要页面测试）与最初只读审查基线 `41093d6816efb63233adbc1d005c4041b4ce7078` 的 blob SHA 全部一致；其间远端变化是文档同步提交，不存在未审查的前端代码变更。
- 当前 HEAD 的 push workflow 查询到 Shell Script Line Endings Success；这是文档提交触发的 Shell 检查，不是前端 CI，也不证明 B 功能通过。
- GitHub 远端不能反映用户 Windows 本地未提交改动 / 未推送提交；本地 `git status` 与本地 HEAD 仍待用户核验。

**组织上下文与页面状态盘点**
| 页面 / 模块 | Query key 与当前组织行为 | B-03 风险 / 要求 |
|---|---|---|
| Shell / Auth Store | 组织切换只调用 `selectOrganization` 更新 Zustand；全局 QueryClient 不清缓存 | 需统一处理切换时的旧上下文呈现，不得直接全局 clear |
| 项目中心 | 列表 key 含 organizationId；组织变化重置页码、创建表单和删除视图 | 保留现有行为并回归 |
| 项目详情 | key 含 activeOrganizationId / projectId，但 `getProject(projectId)` 由后端按项目自身组织授权；切换组织后仍可能显示用户在旧组织有权访问的项目 | 新增明确的 active organization 与 project.organization_id 一致性保护；不一致时返回项目列表 / 清空详情上下文 |
| 需求中心 | 组织变化重置项目、文档、版本、分析选择和创建表单；项目选择器 key 含组织 ID | 保留重置与深链行为；验证迟到请求不显示旧数据 |
| 测试点中心 | 项目选择器 key 含组织 ID；项目 ID 从当前组织项目集合派生；批次 / 点查询按 projectId 分区；无统一 org-change reset | 显式清理旧批次 / 点 / 编辑草稿和筛选状态；验证组织切换竞态 |
| 测试用例中心 | 组织变化重置项目、批次、Case、分页和编辑草稿；项目选择器 key 含组织 ID | 验证深链参数在切换组织时不会重新带入不属于新组织的项目 |
| AI 任务中心 | 组织变化重置项目、状态筛选、页码和任务选择；任务列表 key 含 organizationId / projectId | 保留并验证 |
| Clarification 子工作区 | 问题 / 事件 / readiness key 使用 projectId / analysisId | 确保父页面切换时旧子工作区卸载或禁用，不能保留旧分析上下文 |

- QueryClient 是应用级单例，默认 retry=1、refetchOnWindowFocus=false、staleTime=30000。
- 多数业务资源 query key 以全局唯一 projectId / resourceId 分区；这能避免把不同项目的数据命中到同一个 key，但不自动解决页面本地选择、旧路由和旧请求竞态。
- 不采用未经验证的 `queryClient.clear()`。优先通过切换时状态重置、组织 / 项目作用域 query key、enabled 条件和响应归属校验，阻止旧上下文渲染；缓存清理范围须有测试证明后再定。
- 项目列表 API 需要 `project.read`，返回 `meta.page/page_size/total`；当前后端 Service 全量 SELECT 后由 API Python 切片。B 只复用 API，不在本阶段改 SQL 分页（A 契约将其列入 G8-08-D）。
- 项目详情 API 按项目记录所属组织检查 `project.read`，并不接收当前前端 activeOrganizationId；前端必须避免组织选择器切换后继续把旧组织项目作为当前组织详情展示。

**前端工程 / 设计规范**
- `frontend/package.json` 要求 Node `>=26 <27`、npm `>=10`；`frontend/README.md` 当前 CI 基线说明 Node 26 LTS / npm 11。
- 前端规范文件为 `docs/frontend/PR-08-前端设计系统与交互规范.md`：要求浅 / 深色主题、加载 / 空 / 错 / 无权限状态、320 / 768 / 1280 / 1440px 无整体横向溢出、键盘可访问、focus-visible、WCAG 2.1 AA 对比度。
- 工程脚本包含 lint、typecheck、test、format、build。原计划命令清单遗漏 `npm run format`，V1.1 已补齐。
- 现有 Shell 侧栏宽度为 248px；全局 CSS 已有 760px / 640px 等断点，B 需检查首页自身布局在 320px 下不引发整体横向溢出。

**B-00 本地门槛已完成（2026-12-20）**
- 用户在 `D:\\MyProject\\GameTest-AI` 执行 `git status --short --branch`、`git branch --show-current`、`git rev-parse HEAD`。
- 结果：当前分支 `refactor/v2.0.0-architecture`；工作区干净；初始 HEAD `41093d6816efb63233adbc1d005c4041b4ce7078`，相对远端落后 5 个提交。
- 已审查远端 5 个提交，仅涉及文档和 `frontend/README.md`，无生产代码变更；用户执行 `git pull --ff-only` 成功快进至 `d432ae1f0f22817a8dac7cbcb15e1a8cf5195c1b`，同步后工作区干净且与 origin 一致。
- B-00 正式关闭，准入 B-01。
## 4. 文件级改造

| 文件 | 计划动作 |
|---|---|
| `frontend/src/App.tsx` | Home 改组织首页；必要时接入统一组织切换处理；保留认证 / 路由 / 主题 / 导航 |
| `frontend/src/projectApi.ts` | 原则不改；只在确有类型缺口时最小补充 |
| `frontend/src/authStore.ts` | 仅在需要原子切换时最小调整 |
| `frontend/src/styles.css` | 首页项目列表 / 分页 / 状态 / 空错态 / 快捷入口；必要时修正壳布局 |
| `frontend/src/App.test.tsx` | 更新旧断言，新增首页状态 / 导航测试 |
| 相关前端测试 | 组织切换缓存 / 页面状态隔离测试 |
| `frontend/README.md` | 更新已交付页面能力和首页阶段边界 |
| 本阶段建设记录 | 每次增量记录实际变更、命令、CI、验收证据 |

## 5. 实施顺序

**B-00 开工复核**：重读目标分支 HEAD、工作区、A 契约、总计划、前端规范；核对项目列表 API / 响应 / 权限和项目详情路由；盘点所有业务页 Query keys / 本地项目选择。发现基线变化先更新计划。

**B-01 首页数据读取**：复用当前组织和 `listProjects`；首屏建议 page=1、pageSize=20；query key 包含组织 ID / 页码；无组织禁用请求；分页只读 `meta.total`，不以数组长度冒充总量；区分无组织、403、网络错误和空列表。

**B-02 项目入口 / 快捷入口**：展示名称、Key、状态、可选描述；archived 标记归档；项目入口 `/projects/:projectId`；五个业务中心链接到现有路由。不新增项目工作台。

**B-03 组织切换隔离**：沿用现有组织选择器；切换时立即隐藏旧首页数据；按 B-00 盘点结果统一处理 Query 缓存和业务页本地项目选择；旧项目不属于新组织时清空 / 重选；覆盖快速切换和迟到请求竞态。

**B-04 响应式 / 主题**：沿用现有 CSS 变量；检查 320 / 768 / 1280 / 1440px、浅色 / 深色；只改首页和必要壳样式。

**B-05 验证 / 同步**：复核 B-01～B-04 自动化矩阵、GitHub CI 和用户浏览器验收证据；由用户在本机执行最终 format / lint / typecheck / test / build 门禁；更新建设记录、frontend README、docs README、实施索引和总计划；按总计划第 12 节交接。

## 6. 自动化测试矩阵

| ID | 场景 | 通过标准 |
|---|---|---|
| B-AUTO-01 | 首页 | 显示组织首页和当前组织 |
| B-AUTO-02 | 有项目 | 显示名称 / Key / 状态 / 正确入口 |
| B-AUTO-03 | 无组织 | 不请求项目，显示无组织提示 |
| B-AUTO-04 | 空项目 | 显示真实空态，不造统计 |
| B-AUTO-05 | 加载 | 请求未完成时有反馈 |
| B-AUTO-06 | 请求失败 | 错误和重试可用，不伪装为空 |
| B-AUTO-07 | 403 | 无权限与空列表明确区分 |
| B-AUTO-08 | 项目入口 | 正确进入 `/projects/:projectId` |
| B-AUTO-09 | 快捷入口 | 五个业务中心链接正确 |
| B-AUTO-10 | 分页 | 使用 `meta.total/page_size`，切页参数正确 |
| B-AUTO-11 | 组织切换 | 新组织加载，旧项目不残留 |
| B-AUTO-12 | 快速切换 | 旧请求迟到不覆盖新组织 |
| B-AUTO-13 | 页面上下文 | 业务页不保留新组织不可访问的旧项目 |
| B-AUTO-14 | archived | 显示归档状态，不提供写入口 |
| B-AUTO-15 | 主题 | 浅 / 深色均可读 |
| B-AUTO-16 | 回归 | 登录、主题、导航和业务中心路由不回归 |
| B-AUTO-17 | 项目详情组织一致性 | 切换到其他组织后，旧组织项目详情不得继续作为当前组织工作区展示 |
| B-AUTO-18 | 组织切换旧请求竞态 | 旧组织的迟到响应不能覆盖或重新呈现在当前组织页面 |

新增 / 修改测试函数必须提供准确中文 docstring，描述真实断言。后端 pytest 逐用例输出规则不得误称为 Vitest 已支持能力。

## 7. 执行命令

Windows PowerShell 5.1，从仓库根目录：
- `Set-Location .\frontend`
- `npm ci`（仅依赖未安装或 lockfile 变化时）
- `npm run lint`
- `npm run typecheck`
- `npm run test`
- `npm run format`
- `npm run build`
记录 Node / npm 版本、分支 / HEAD、命令、退出码、测试数及通过 / 失败 / 跳过。未运行不得写通过。

## 8. 真实浏览器验收

覆盖 W08-001、002、003、004、016、017、018、021、023、024、025：组织进入 / 切换、权限和空态区分、项目入口、失败重试、组织隔离、320 / 768px、浅 / 深色和现有业务中心回归。证据必须来自用户本机实际操作；CI / 静态审查不能替代。

## 9. 风险控制

- 缓存 / 本地项目状态：先盘点全部业务页，再制定统一切换策略并测试。
- 后端全量查询：B 复用分页 API；SQL 优化不擅自纳入 B。
- 项目详情 / 工作台：B 只链接现有详情，C 再升级。
- 权限错误：403 不得显示成零项目。
- 文档漂移：每次增量同步建设记录、索引、README 和总计划。

## 10. 完成定义

只有范围交付、自动化和 lint / typecheck / test / build 实际通过、用户真实浏览器验收通过、组织隔离 / 权限 / 项目入口 / 回归通过、文档同步、交接摘要已提交，才可关闭 B。未验证项保持未验证。

## 10.1 B-05 阶段整体验收清单

| 检查项 | 当前证据 / 结论 | 状态 |
|---|---|---|
| B-01～B-03 功能与组织隔离 | 各子步骤均已关闭；包括项目入口、五个快捷入口、跨组织详情拒绝与迟到请求竞态保护 | 已通过 |
| B-04 响应式与主题 | 用户确认 320 / 768 / 1280 / 1440px、Light / Dark 本机浏览器验收通过 | 已通过 |
| B-04 GitHub CI | Frontend CI #792、Staging Compose Validation #1113、Shell Script Line Endings #2201 均 Success，均对应 CSS 提交 `bc742db84152a5ef68ef920b1d0e4cb6aa75b6fa` | 已通过 |
| 代码范围 | B-04 仅增加 `frontend/src/styles.css` 顶部栏 761–1024px 适配；未改后端 / API / DB / Migration / Prompt / Provider / 状态机 | 已核对 |
| 文档一致性 | 实施计划、建设记录、总计划、实施索引、frontend README 状态一致；B-05 交接记录已同步 | 通过 |
| 用户本机最终质量门禁 | 用户在 HEAD `50f57a183c2c6c7ebb1771cd5657c55a9a838341` 执行 format / lint / typecheck / test / build 全部通过；12 files、76/76 tests、0 lint errors、6 warnings | 通过 |
| 交接与准入 | 已形成 G8-08-B 交接摘要及 G8-08-C 启动入口；B 阶段不包含 C / D 实施 | 通过 |

B-05 关闭条件已满足：以上门禁均有证据；文档状态一致且已提交；用户确认本机最终质量门禁、GitHub CI 和真实浏览器验收通过；交接摘要明确列出已交付范围、未包含范围和 C 的唯一启动入口。CI、本机门禁与真实浏览器验收分别记录，不相互替代。

## 11. 下一阶段准入

C 开始前重核 HEAD，读取本计划、B 建设记录、A 契约和 `ProjectDetailPage`；C 才实施项目级工作台和 `GET /api/v1/projects/{project_id}/workbench/summary`。

## 12. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| V1.0 | 2026-12-19 | 基于主线源码完成 B 只读实施准备。 |
| V1.1 | 2026-12-20 | 完成 B-00 远端基线与页面上下文盘点；补充项目详情组织一致性风险、前端规范与 format 门禁。 |
| V1.2 | 2026-12-20 | 用户本地快进同步并确认工作区干净，正式关闭 B-00；开始 B-01 首页数据读取实现。 |
| V1.3 | 2026-12-20 | 记录首轮本地质量门禁：2 项首页测试失败，根因是 AuthBootstrap 的组织列表 mock 覆盖测试预置状态；修正测试以模拟真实启动流程，等待复验。Prettier 检查失败待本地格式化。 |
| V1.4 | 2026-12-20 | 记录第二轮本地复验：format 通过、lint 0 errors / 6 warnings；typecheck 发现组织响应 mock 缺少 meta，Vitest 71/74 并暴露 mock 跨测试泄漏及 Query retry 等待时限问题；修正夹具重置、ApiEnvelope meta 和 403 等待时间，待复验。 |

| V1.5 | 2026-12-20 | 记录 GitHub Frontend CI #785 失败分析及 browser smoke 断言修正。 |
| V1.6 | 2026-12-20 | 记录本地 format / lint / typecheck / test / build 全部通过、Frontend CI #786 成功，以及用户确认真实浏览器验收通过。 |
| V1.7 | 2026-12-20 | 记录 B-01 本地质量门禁、CI 和用户确认的浏览器验收通过；该记录仅针对 B-01 子步骤。 |
| V1.8 | 2026-12-20 | 纠正阶段边界：B-01 不等于整个 G8-08-B；B-02～B-05 仍待实施 / 验收。 |
| V1.9 | 2026-12-20 | 提交 B-02 项目入口与五个业务中心快捷导航及对应前端测试；Frontend CI 与 Staging Compose Validation 通过，等待用户本地门禁和浏览器验收。 |

| V2.0 | 2026-12-20 | B-02 本地门禁和真实浏览器验收通过并关闭；B-03 组织上下文重建、项目详情归属保护及竞态测试实现提交。 |
| V2.1 | 2026-12-20 | B-03 Frontend CI #50605005738、Staging Compose Validation #50605005708、Shell Script Line Endings #50605005721 均成功；用户本地质量门禁与真实浏览器验收待执行。 |

| V2.2 | 2026-12-20 | 用户确认 B-03 本地质量门禁与真实浏览器验收通过，正式关闭 B-03；下一步进入 B-04 响应式 / 主题验收。 |

| V2.3 | 2026-12-20 | B-04 顶部栏响应式最小 CSS 修改已提交；用户确认 GitHub CI 与本机四种视口 / 两种主题浏览器验收通过，正式关闭 B-04；进入 B-05 阶段整体验收与文档交接。 |\n| V2.4 | 2026-12-20 | 启动 B-05；补充 B-04 CI Run #792 / #1113 / #2201 证据、阶段整体验收清单与用户本机最终质量门禁准入条件。 |\n| V2.5 | 2026-12-20 | B-05 最终门禁通过：用户本机 format / lint / typecheck / test / build 全部通过（12 files、76/76 tests、0 errors、6 warnings）；用户确认 GitHub CI 和本机浏览器验收通过；完成阶段交接，关闭 G8-08-B。 |
