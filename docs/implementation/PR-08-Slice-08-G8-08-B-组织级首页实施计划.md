# PR-08 Slice 08 / G8-08-B 组织级首页实施计划

- 状态：**只读实施准备完成；编码未开始**；版本 V1.0；日期 2026-12-19
- 仓库 `pengfei-site/GameTest-AI`；分支 `refactor/v2.0.0-architecture`
- 审查基线 HEAD `41093d6816efb63233adbc1d005c4041b4ce7078`（开工须重新核对）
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

**B-05 验证 / 同步**：完成测试矩阵和 lint / typecheck / test / build；更新建设记录、frontend README、docs README、实施索引和总计划；按总计划第 12 节交接。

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

新增 / 修改测试函数必须提供准确中文 docstring，描述真实断言。后端 pytest 逐用例输出规则不得误称为 Vitest 已支持能力。

## 7. 执行命令

Windows PowerShell 5.1，从仓库根目录：
- `Set-Location .\frontend`
- `npm ci`（仅依赖未安装或 lockfile 变化时）
- `npm run lint`
- `npm run typecheck`
- `npm run test`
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

## 11. 下一阶段准入

C 开始前重核 HEAD，读取本计划、B 建设记录、A 契约和 `ProjectDetailPage`；C 才实施项目级工作台和 `GET /api/v1/projects/{project_id}/workbench/summary`。

## 12. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| V1.0 | 2026-12-19 | 基于主线源码完成 B 只读实施准备；未改生产代码，未执行测试 / 浏览器验收。 |