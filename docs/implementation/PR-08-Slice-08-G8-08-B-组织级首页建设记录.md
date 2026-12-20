# PR-08 Slice 08 / G8-08-B 组织级首页建设记录

- 仓库：`pengfei-site/GameTest-AI`；分支：`refactor/v2.0.0-architecture`
- 状态：**B-00、B-01、B-02、B-03、B-04 已关闭；B-05 阶段整体验收与交接已关闭；G8-08-B 全部步骤完成**
- 设计契约：[G8-08-A](PR-08-Slice-08-G8-08-A-工作台基础设计与数据契约.md)
- 实施计划：[G8-08-B](PR-08-Slice-08-G8-08-B-组织级首页实施计划.md)
- 上位规范：[V2.0 总计划](../V2.0%20实际建设总计划与交付管理规范.md)

## 0. 阶段控制台

- 只读审查 HEAD：`41093d6816efb63233adbc1d005c4041b4ce7078`；开工须重新核对。
- 已审查根 README、docs README、总计划、G8-08-A、G8-07、G8-05 / 06、前端 README / 设计规范、App / Auth Store / Project API / Projects 页面 / App 测试 / CSS、后端项目列表 API / Service。
- 未修改生产代码；未运行测试；未启动本地服务 / 浏览器；未执行 DB 查询；未调用 AI Provider。
- 不得标记代码完成或验收通过。

## 1. 只读审查结论

1. `/` 已存在但仍为静态欢迎页。
2. 当前组织来自 `authStore.activeOrganizationId`；组织列表来自 `/me/organizations`。
3. `listProjects` 已支持分页并返回 `meta.total`；项目列表 API 使用 `project.read`。
4. 后端仍全量查询组织项目后 Python 切片；B 不改后端，SQL 分页优化留后续性能任务。
5. 项目入口复用 `/projects/:projectId`；项目级工作台属于 C。
6. 组织切换只更新 Zustand；全局 QueryClient 无统一策略，需盘点其他业务页 Query keys / 本地项目状态。
7. 首页文案和测试仍将已交付测试点 / 用例 / AI 任务中心描述为正在建设。
8. `frontend/README.md` 的当前应用边界描述过时。
9. `docs/implementation/` 原无统一 README / 当前阶段索引。

## 2. 范围冻结

只实现组织项目列表、名称 / Key / 状态、项目入口、业务中心快捷入口、组织切换隔离、加载 / 空 / 错 / 无权限 / 分页状态和响应式 / 主题适配。不新增组织聚合 API，不做跨项目待办，不实现项目 summary，不改变业务中心操作，不改 G8-07 契约，不触发 Provider。

## 3. 实施步骤

| 步骤 | 内容 | 状态 |
|---|---|---|
| B-00 | 开工基线和组织切换影响面复核 | 已完成并关闭（本地快进同步及 clean 状态已核验） |
| B-01 | 首页项目列表读取 | 实现已提交；本地自动化与质量门禁通过；真实浏览器验收通过 |
| B-02 | 项目入口和快捷导航 | 已关闭；用户本地质量门禁与真实浏览器验收通过 |
| B-03 | 组织切换缓存 / 页面状态隔离 | 已关闭；实现、CI、用户本地质量门禁与真实浏览器验收通过 |
| B-04 | 响应式和主题 | 已关闭；用户确认 320 / 768 / 1280 / 1440px 及 Light / Dark 本机浏览器验收通过；GitHub CI 通过 |
| B-05 | 自动化、CI、文档和交接 | 已关闭；用户确认 GitHub CI、本机最终质量门禁和浏览器验收通过；阶段文档已同步 |

## 4. 验收证据

| 项目 | 状态 |
|---|---|
| format / lint / typecheck / test / build | B-05 最终门禁在 HEAD `50f57a183c2c6c7ebb1771cd5657c55a9a838341` 全部通过；12 个测试文件、76/76 tests；lint 0 errors、6 条既有 React Hook exhaustive-deps warnings；build 成功 |
| 自动化矩阵 | B-01 用户本地 Vitest 12 个文件、74/74 tests 通过；B-03 新增组织切换竞态与跨组织详情拒绝测试，并由 Frontend CI #50605005738 覆盖通过；B-03 用户本地质量门禁已由用户确认通过 |
| 真实浏览器 | B-01、B-02、B-03 分别由用户确认对应范围验收通过；B-04 四种视口 / 两种主题由用户确认验收通过 |
| 320 / 768 / 1280 / 1440px | 用户确认四种视口本机浏览器验收通过 |
| 浅 / 深色 | 用户确认 Light / Dark 两种主题本机浏览器验收通过 |
| B-05 最终本机质量门禁 | 用户确认全部通过；命令输出记录于本次交接对话 |
| AI Provider / Token | 未触发；B 不需要 AI 任务 |

## 5. 每次增量追加

日期、分支、前后 HEAD、变更文件和步骤、Node / npm 版本、实际命令 / 退出码 / 测试数、CI URL / head SHA、用户浏览器实际结果、未验证项、风险和下一步。不得把静态审查或 CI 写成用户浏览器通过。

## 6. 阶段交接

结束或中断时按总计划第 12 节同步本记录、总计划、docs README、实施索引和 frontend README（如受影响），并提供 G8-08-C 启动指令。

## 7. 新会话启动指令

继续本项目先读 `docs/implementation/README.md`、V2.0 总计划、本记录、G8-08-B 实施计划和 G8-08-A 契约；重新核对目标分支最新 HEAD、文件和 CI。G8-08-B（B-00～B-05）已全部关闭。下一步唯一入口为 G8-08-C 的只读实施准备；先按 G8-08-A 冻结契约核对设计、依赖和现状，再制定 C 的实施计划。不得创建分支、擅自合并、改变冻结范围、制造 AI 任务或调用 Provider。

## 8. B-00 远端基线复核（2026-12-20）

- 远端主线 HEAD：`1553cd8d8298720fd5c749da81985ca8044787ed`。核心前端代码文件 blob SHA 与原审查基线 `41093d6816efb63233adbc1d005c4041b4ce7078` 一致；本次确认没有代码基线漂移。
- 已核对总计划第 12 节强制交接要求、G8-08-A 契约、前端设计规范、B 实施计划、App / Shell / Auth Store / QueryClient / Project API / 项目列表和详情 / 需求 / 测试点 / 测试用例 / AI 任务页面及其 Query keys / 本地状态 / 主要测试。
- 项目列表 API 的权限为 `project.read`，响应提供 page / page_size / total；后端仍全量查询后 Python 切片，B 不改此实现，按 A 契约留给 G8-08-D。
- 发现项目详情页面在组织切换后仅以 activeOrganizationId 区分 Query key，但请求本身按 projectId 由后端检查项目所属组织；如果用户同时有多个组织权限，旧组织项目仍可能显示。已纳入 B-03 组织一致性保护和 B-AUTO-17。
- 发现测试点中心没有显式组织切换状态重置；其项目选择虽由当前组织项目集合约束，但批次 / 编辑 / 筛选局部状态仍需在 B-03 验证并清理。其他页面的组织变化重置策略已记录在实施计划。
- QueryClient 是全局单例且未统一清缓存；不直接调用全局 `clear()`，以组织 / 项目作用域和状态重置保护上下文。
- 发现实施计划命令遗漏 `npm run format`，已补齐；新增前端规范中的键盘可访问、focus-visible、WCAG 2.1 AA 和视口检查要求。
- GitHub 远端无法核验用户 Windows 本地工作区。B-00 仍等待用户提供 `git status --short --branch` 与 `git rev-parse HEAD` 输出；在此之前不开始 B-01。
- 未修改生产代码，未运行测试、未启动服务 / 浏览器、未执行 DB 查询、未调用 AI Provider。

## 9. 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-19 | 建立建设记录；只读准备完成，编码 / 验收未开始。 |
| 2026-12-20 | B-00 远端基线复核完成；本地工作区核验待用户提供证据。 |

## 10. B-00 本地核验与关闭（2026-12-20）

- 用户本地仓库：`D:\\MyProject\\GameTest-AI`。
- 核验输出：分支 `refactor/v2.0.0-architecture`；工作区干净；本地初始 HEAD `41093d6816efb63233adbc1d005c4041b4ce7078`，相对 origin 落后 5 个提交。
- 远端 5 个提交经 compare 审查，仅修改文档与 `frontend/README.md`，没有生产代码变更。
- 用户执行 `git pull --ff-only origin refactor/v2.0.0-architecture` 成功；最终 HEAD `d432ae1f0f22817a8dac7cbcb15e1a8cf5195c1b`，状态 `## refactor/v2.0.0-architecture...origin/refactor/v2.0.0-architecture`。
- 结论：B-00 所有门槛通过，正式关闭；进入 B-01。

## 11. B-01 首页数据读取实现候选（2026-12-20）

- 基于 B-00 已核验代码基线，更新 `frontend/src/App.tsx` 的 Home：复用 `activeOrganizationId`、组织名称与 `listProjects`；请求页码 1、pageSize 20；Query key 包含组织 ID 和页码；无组织时禁用请求。
- 展示服务端 `meta.total/page_size` 分页信息；显示项目名称、Key、描述与 active / archived 状态；区分无组织、加载、403、普通错误、空列表；普通错误 / 403 均提供重试。
- 新增首页基础项目列表样式与 760px 以下单列布局；尚未完成 320 / 768 / 1280 / 1440px 全视口、双主题和键盘 / 对比度验收。
- 更新 `frontend/src/App.test.tsx`，增加无组织不请求、当前组织项目加载 / 服务端 total、403 与空列表区分测试；新增测试均有中文 docstring。
- 尚未运行 Vitest、lint、typecheck、format、build；未执行真实浏览器验收。以上为待用户本地验证的实现候选，不记为通过。
- 未修改后端 / DB / Migration / Prompt / Provider；未制造 AI 任务或消耗 AI Token。

## 12. B-01 首轮本地质量门禁与测试修正（2026-12-20）

用户本地验证环境与结果（分支 `refactor/v2.0.0-architecture`，HEAD `b4e6933d070385258d6a1552d3f2c06c2747f1bb`，工作区同步后干净）：

| 命令 | 结果 |
|---|---|
| Node / npm | Node v26.13.1 / npm 11.20.0 |
| `npm run lint` | 退出成功；0 errors、6 条 React Hook 依赖 warning（位于既有 Clarification / Requirements / TestCase / TestPoint 页面） |
| `npm run typecheck` | 通过 |
| `npm run test` | 失败：12 个测试文件中 11 个通过；74 项中 72 通过、2 失败，均在新增 App 首页测试 |
| `npm run format` | 失败：Prettier 报告 `src/App.tsx`、`src/App.test.tsx`、`src/styles.css` 格式不符合要求 |
| `npm run build` | 通过 |

### 测试失败根因

App 测试中的 AuthBootstrap 会在挂载时调用 `listMyOrganizations()`，并以返回值重新设置 Auth Store。首轮新增测试只手动调用 `setIdentity`，但测试 mock 默认仍返回空组织数组，故真实启动流程把预置组织覆盖为空。该失败是测试夹具未模拟认证启动流程，不是通过放宽断言解决。

### 修正

- 新增测试显式 mock `listMyOrganizations` 返回对应组织，让 AuthBootstrap 走真实应用初始化路径。
- 保留首页对当前组织状态的真实断言、项目列表请求参数断言、服务端 total 断言和 403 / 空列表区分断言。
- 修正提交后仍须用户本地复跑 Vitest；不得提前标记通过。
- Prettier 失败待用户本地对三个文件执行 `npx prettier --write src/App.tsx src/App.test.tsx src/styles.css`，再复跑 `npm run format`。
- 未改 Auth Store 生产逻辑；未改 API / DB / Migration；未调用 AI Provider。

## 13. B-01 第二轮本地复验与测试夹具修正（2026-12-20）

用户本地同步提交 `4b7d221655ceaab85a5762b444fa3565293df988` 后执行 Prettier 写入及全部前端门禁：

| 命令 | 实际结果 |
|---|---|
| `npx prettier --write src/App.tsx src/App.test.tsx src/styles.css` | 执行完成 |
| `npm run format` | 通过，所有文件符合 Prettier |
| `npm run lint` | 退出成功，0 errors、6 条既有 React Hook 依赖 warning |
| `npm run typecheck` | 失败：`App.test.tsx` 两处 `listMyOrganizations` mock 缺少 `ApiEnvelope.meta.request_id` |
| `npm run test` | 失败：12 个测试文件中 11 个通过；74 项中 71 通过、3 失败 |
| `npm run build` | 失败：由相同的两处 TypeScript mock 类型错误阻断 |

### 第二轮失败原因

- `beforeEach` 仅重置 `listProjects`，未重置 `listMyOrganizations`。403 测试写入的 `org-forbidden` mock 泄漏到后续测试，导致测试点 / 测试用例中心路由测试仍处于有组织状态，并产生额外项目 Query。
- 两处显式组织响应 mock 均未提供必需的 `meta.request_id`，使 typecheck 和 build 失败。
- QueryClient 的生产默认配置为 `retry: 1`；403 测试使用 Testing Library 默认等待时限，可能在默认重试周期结束前超时。测试应延长该断言等待时间，不改变生产重试策略。

### 本轮修正

- 每个测试开始前重置 `listMyOrganizations`，并设置带有 `meta.request_id` 的空组织默认响应，隔离测试状态。
- 两个显式组织响应均补齐 `meta.request_id`。
- 403 状态断言等待时间调整为 3000ms，以覆盖现有 Query retry 周期；不修改生产 QueryClient 策略、不放宽业务断言。
- 本地 Prettier 可能已改动工作区文件，更新前先检查 `git status` / `git diff`，不得直接覆盖本地改动。
- B-01 仍未通过；不得进入 B-02。未修改后端 / DB / Migration / Prompt / Provider，未制造 AI 任务或调用 AI Provider。

## 14. GitHub Frontend CI #785 失败分析与修正（2026-12-20）

针对提交 `b25c490bad74f42bacef6ca560c502ff6a0c22ee` 的 GitHub Actions run [50517053825](https://github.com/pengfei-site/GameTest-AI/actions/runs/50517053825)：

| CI 步骤 | 结果 |
|---|---|
| Dependency audit | 通过 |
| ESLint | 通过 |
| TypeScript typecheck | 通过 |
| Vitest | 通过 |
| Prettier | 通过 |
| Vite build | 通过 |
| Development server smoke | 通过 |
| Real Chromium authentication lifecycle smoke | **失败** |

失败位置：`frontend/scripts/auth-session-browser-smoke.mjs:548`，等待 `/让测试工作更清晰/` 标题 30 秒超时；同一旧标题在 reload 后的断言也存在。该脚本创建的认证会话已成功 mock `/api/v1/me` 与 `/api/v1/me/organizations`，组织名为 `Browser Org`。但 G8-08-B 已将根路径 `/` 从旧登录营销页改为受认证保护的组织级首页，`Home` 标题实际为当前组织名 `Browser Org`。因此是浏览器 smoke 脚本仍使用旧页面契约，不是 CI 中单元测试、类型检查或构建失败。

### 修正

- 将初次登录恢复与页面 reload 后的两个旧标题断言，更新为精确等待 `Browser Org` 首页标题。
- 保留 `browser@example.com` 可见性、refresh cookie 交换计数、401 后 refresh/retry、退出登录和后续需求确认工作区的既有验证，不降低认证生命周期覆盖范围。
- 本次仅修改浏览器验收脚本和建设记录 / 实施计划 / 总计划；不改生产代码，不触发 AI Provider，不创建 AI 任务。
- 修正提交后的 Frontend CI 必须重新通过，且用户本地 B-01 门禁及浏览器验收仍需完成，B-01 才能关闭；不进入 B-02。


## 15. B-01 本地质量门禁、CI 与用户浏览器验收通过（2026-12-20）

### 用户本地前端质量门禁

用户在 `D:\\MyProject\\GameTest-AI\\frontend` 依次执行：

```powershell
npm.cmd run format
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run test
npm.cmd run build
```

| 门禁 | 用户本地实际结果 |
|---|---|
| format | 通过，所有文件符合 Prettier |
| lint | 通过，0 errors、6 warnings；均为既有 React Hook exhaustive-deps 警告，未扩大范围修复 |
| typecheck | 通过 |
| test | 12 个测试文件通过，74 / 74 tests 通过 |
| build | 通过，Vite 转换 107 modules 并完成构建 |

### GitHub Actions

- Frontend CI #786：Run ID `50517395734`，对应修正提交 `3c0c30c01b3048ee2d7a12eb813da54820d7a058`，结果 Success。
- 通过步骤：Dependency audit、ESLint、TypeScript typecheck、Vitest、Format、Build、Development server smoke、Install Chromium、Real Chromium authentication lifecycle smoke。
- 同批 Staging Compose Validation 与 Shell Script Line Endings 检查通过。
- 分支随后推进至 `91ea7b7afbf0cf0ce871dbe56fa19bf48a5fe017`；该提交相对 CI #786 对应提交仅对 browser smoke 脚本作 Prettier 换行格式调整，没有逻辑变化。不得将 CI #786 错写成由 `91ea7b7a` 直接触发。

### 用户真实浏览器验收

- 用户于 2026-12-20 明确回复：**“浏览器验收通过”**。
- 结合当前实现范围，仅将用户确认作为 B-01 首页数据读取（组织项目列表、加载 / 空 / 错误 / 403、分页）相关浏览器验收证据。当前首页项目卡片尚未链接到项目详情，业务中心快捷入口缺失；B-02 尚未实现，因此不把该确认扩展解释为项目入口 / 快捷入口验收通过。
- 此结论来自用户对真实浏览器验收的明确确认，不以 CI Chromium smoke 代替。
- 本次对话未附浏览器截图；不声称保存了未提供的截图或逐项控制台日志。

### B-01 结论与边界

- 本地质量门禁、GitHub CI 和用户确认的 B-01 范围浏览器验收均已通过，B-01 子步骤完成。
- lint 的 6 条既有 warnings 保留记录，不作为失败，也不在本阶段扩大修复范围。
- 未触发 AI Provider、未创建 AI 任务、未消耗 AI Token；未修改后端、数据库、Migration、Prompt 或业务 API。
- B-01 子步骤完成不代表整个 G8-08-B 完成。B-02 项目入口 / 快捷入口、B-03 全应用组织切换隔离、B-04 完整响应式 / 主题验收和 B-05 整体门禁 / 真实浏览器复验 / 文档交接仍未完成。下一步继续执行 B-02；不得提前进入 G8-08-C，也不得提前实施 G8-08-D 的 SQL 分页优化。


## 16. B-02 项目入口与快捷导航实现提交（2026-12-20）

### 实现内容

- 将组织首页项目卡片从静态 `article` 改为 React Router `Link`，目标为 `/projects/:projectId`；保留项目 Key、状态、名称和描述。
- 在组织首页新增“业务中心快捷入口”导航，分别链接现有项目中心、需求中心、测试点中心、测试用例中心和 AI 任务中心路由。
- 复用现有 `workflow-grid` / `workflow-card` 样式；项目卡片链接补充继承文本颜色、移除下划线和 hover 反馈，不引入新的视觉系统。
- 扩展 `App.test.tsx`：验证无组织状态下五个快捷入口的目标路由，以及项目卡片进入目标项目详情路由。
- 未修改业务 API、后端、数据库、Migration、Prompt、AI Provider 或任务状态机；未创建 AI 任务。

### 提交与验证状态

- 实现提交：`16cd4c700cb730e79f63cd6bd41681b1d9e0dab2`（`feat(g8): add organization home navigation`）。
- 后续格式化提交：`9e066aff2ba1d3f28a86cb9c8644c8ed85c343d9`（`style: format frontend sources`），仅调整 `App.test.tsx` 格式。
- 本次未在用户 Windows 本机执行 npm 门禁，不能将测试标记为本地通过。
- Frontend CI [#50519088989](https://github.com/pengfei-site/GameTest-AI/actions/runs/50519088989) Success：Dependency audit、ESLint、TypeScript、Vitest、Format、Build、Development server smoke、Chromium 安装和 Real Chromium authentication lifecycle smoke 全部通过。
- Staging Compose Validation [#50519089005](https://github.com/pengfei-site/GameTest-AI/actions/runs/50519089005) Success：Compose / Caddy 配置、容器镜像构建、临时 PostgreSQL roles / migrations / ACL、备份恢复及 Web 容器 smoke 全部通过。
- Shell Script Line Endings [#50519251426](https://github.com/pengfei-site/GameTest-AI/actions/runs/50519251426) Success，覆盖文档同步提交 `188ff52ff04fc31e0b58d806169f81bcd3835a5c`。
- CI 覆盖提交 `16cd4c700cb730e79f63cd6bd41681b1d9e0dab2`；不等同于用户本机质量门禁或真实浏览器验收。
- 用户需同步提交后执行本地 format / lint / typecheck / test / build，并在浏览器核验项目卡片和五个快捷入口。B-02 在本地 / CI / 浏览器门禁完成前不关闭。

## 17. B-03 组织切换隔离实现（2026-12-20）

### 实现内容

- `App.tsx`：为 Shell 下的 `<Outlet>` 使用 `activeOrganizationId` 作为 React key。组织切换时统一卸载旧业务页面子树并重新挂载，清理页面本地项目 / 批次 / 详情选择、编辑草稿和任务事件订阅；不清空应用级 QueryClient，保留现有组织 / 项目作用域缓存。
- `ProjectsPage.tsx`：项目详情 Query 在返回后校验 `response.data.organization_id === activeOrganizationId`；不一致时抛出明确错误，阻止旧组织项目详情和编辑 / 归档 / 删除操作继续显示。
- `ProjectsPage.test.tsx`：新增跨组织项目详情响应拒绝测试，断言不显示项目标题和编辑入口。
- `App.test.tsx`：新增组织 A 请求未完成时切换到组织 B，再让 A 的迟到项目列表响应返回，断言当前页面仍展示 B 且不出现 A 项目。
- 组织切换会卸载任务中心组件，依赖组件生命周期清理原有 SSE 订阅；未修改 SSE 协议、游标、任务状态机或业务任务 API。

### 提交与验证边界

- 实现提交：`0160d9a6edc878cfe1444df83ce7f66059164cb4`（`feat(g8): isolate organization page context`）；测试异步等待稳定性修正：`8ee661ed485adf78808e8308c9ff3583fcffd234`、`652fed06cb47cae2c568bd418ec5af7ed663420f`；CI 自动格式化提交：`6e9b9d84a12ac4300394dc15cd1c019eaf10e337`。
- 代码仅修改前端 `App.tsx`、`ProjectsPage.tsx` 及其测试；未修改后端、数据库、Migration、Prompt、AI Provider、任务状态机或业务 API。
- 本次没有创建、运行或重新发起 AI 任务；没有调用 AI Provider。
- GitHub Frontend CI [#50605005738](https://github.com/pengfei-site/GameTest-AI/actions/runs/50605005738) 对应 `652fed06cb47cae2c568bd418ec5af7ed663420f`，结果 Success；Staging Compose Validation [#50605005708](https://github.com/pengfei-site/GameTest-AI/actions/runs/50605005708) 与 Shell Script Line Endings [#50605005721](https://github.com/pengfei-site/GameTest-AI/actions/runs/50605005721) 均 Success。用户本机 format / lint / typecheck / test / build 与真实浏览器验收仍待执行。
- 当前不能关闭 B-03。B-04、B-05 仍未完成，G8-08-C 不得提前启动。

### 下一步

- 用户同步提交后执行 `npm.cmd run format`、`npm.cmd run lint`、`npm.cmd run typecheck`、`npm.cmd run test`、`npm.cmd run build`。
- 浏览器重点验收：在项目详情页切换组织后旧项目不再显示且写入口消失；在测试点 / 测试用例 / 需求 / AI 任务中心切换组织后旧选择和编辑状态清空；A → B → A 快速切换；旧项目深链在新组织下不展示旧项目；任务 SSE 随页面卸载关闭。
- 只根据用户本机输出与真实浏览器结果更新 B-03 状态，不把 CI Chromium smoke 等同用户浏览器验收。


## 18. B-03 组织切换隔离验收通过与关闭（2026-12-20）

### 用户验收结论

- 用户明确确认：**“验收通过”**，确认本轮 B-03 本地质量门禁与真实浏览器验收通过。
- 本轮验收对应 B-03 范围：组织切换时业务页面子树重建；旧组织项目 / 批次 / 详情选择与编辑状态不残留；A → B → A 快速切换保持当前组织数据；旧组织项目详情深链在其他组织下不可继续展示；任务中心旧页面卸载后 SSE 订阅正常清理。
- 用户确认属于真实浏览器验收证据；不以 GitHub CI Chromium smoke 代替。未提供截图时不声称存在截图证据。

### 自动化与 CI 证据

- 用户此前执行的本地质量门禁为 `npm.cmd run format`、`npm.cmd run lint`、`npm.cmd run typecheck`、`npm.cmd run test`、`npm.cmd run build`；本轮用户确认验收通过。具体测试数与 warning 数沿用用户实际终端输出，不在本记录中补造。
- Frontend CI [#50605005738](https://github.com/pengfei-site/GameTest-AI/actions/runs/50605005738)、Staging Compose Validation [#50605005708](https://github.com/pengfei-site/GameTest-AI/actions/runs/50605005708)、Shell Script Line Endings [#50605005721](https://github.com/pengfei-site/GameTest-AI/actions/runs/50605005721) 均 Success。
- B-03 实现与测试提交：`0160d9a6edc878cfe1444df83ce7f66059164cb4`、`8ee661ed485adf78808e8308c9ff3583fcffd234`、`652fed06cb47cae2c568bd418ec5af7ed663420f`；CI 格式化提交：`6e9b9d84a12ac4300394dc15cd1c019eaf10e337`；此前文档交接提交：`447321ea29797859349c6ff03bde0fde253e95e8`。

### 阶段结论与下一步

- B-03 实现、CI、用户本地质量门禁与真实浏览器验收均通过，正式关闭。
- 未修改后端、数据库、Migration、Prompt、AI Provider、任务状态机或 SSE 协议；未创建 / 运行 AI 任务，未调用 Provider。
- B-04、B-05 尚未完成；G8-08-C 不得提前启动。
- 下一步唯一入口：B-04 响应式与主题验收，按实施计划检查 320 / 768 / 1280 / 1440px 视口及 Light / Dark 主题，仅修改首页和必要壳样式。


## 19. B-04 顶部栏响应式适配与验收通过（2026-12-20）

### 最小 CSS 实施

- 仅修改 `frontend/src/styles.css`，提交 `bc742db84152a5ef68ef920b1d0e4cb6aa75b6fa`（`fix(g8): adapt workspace header for tablet widths`）。
- 新增 761–1024px 平板宽度规则：顶部栏改为纵向排列；账户控件允许换行；隐藏非必要邮箱显示。
- 320–760px 原有移动端规则不变；1280px / 1440px 桌面布局不变。
- 未修改 React / TypeScript 组件、主题变量、业务 API、后端、数据库、Migration、Prompt、AI Provider 或任务状态机；未创建 AI 任务、未调用 AI Provider。
- 提交 diff 仅包含上述 18 行 CSS 规则。

### 验收结论

- 用户明确确认：**GitHub CI 通过，本机浏览器验收通过**。
- 本机浏览器验收覆盖 320px、768px、1280px、1440px 四种视口，以及 Light / Dark 两种主题。
- 本次用户未提供 CI Run ID、具体执行步骤输出或截图；记录仅保留用户明确确认，不补造运行编号、测试计数或截图证据。
- 本次对话未由助手直接操作用户本机浏览器；浏览器验收结论以用户确认作为证据。
- B-04 最小 CSS 修改、GitHub CI 与用户本机浏览器验收均通过，正式关闭 B-04。

### 阶段边界与下一步

- B-01、B-02、B-03、B-04 已关闭；G8-08-B 整体尚未关闭。
- 下一步唯一入口为 B-05：阶段整体验收、相关门禁复核、实施计划 / 建设记录 / frontend README / 文档索引 / 总计划同步，以及按总计划第 12 节交接。
- B-05 完成并关闭前，不得进入 G8-08-C；不得提前实施项目级 summary API 或 G8-08-D SQL 分页优化。


## 19. G8-08-B-05 阶段整体验收启动（2026-12-20）

### 只读复核结论

- 目标分支：`refactor/v2.0.0-architecture`。通过 GitHub compare 核验，分支 HEAD 与上一轮文档同步提交 `b19ee793f3b00e85a76d94fd4978842c06895eab` 一致（0 ahead / 0 behind）。
- B-01～B-04 子步骤的实现与用户验收结论已在建设记录中；用户明确确认 B-04 GitHub CI、本机四种视口和两种主题浏览器验收通过。
- 查询 B-04 CSS 提交 `bc742db84152a5ef68ef920b1d0e4cb6aa75b6fa` 的 GitHub push workflows：Frontend CI #792、Staging Compose Validation #1113、Shell Script Line Endings #2201 均 completed / success。
- B-04 变更范围仅为 `frontend/src/styles.css` 的 761–1024px 顶部栏响应式规则；既有移动端和桌面规则未被替换。未修改业务组件、API、后端、数据库、Migration、Prompt、AI Provider 或任务状态机。
- `frontend/README.md` 已说明首页顶部栏在 761–1024px 的纵向布局与账户控件换行；G8-08-A 项目级 summary 仍属于 C。
- 未创建 AI 任务、未调用 AI Provider。

### 发现并修正的文档漂移

- 实施计划头部状态仍写 B-04 待实施、版本 V2.2；本轮更新为 B-01～B-04 已关闭、B-05 进行中。
- 建设记录头部、B-04 / B-05 步骤表、视口 / 主题验收状态及新会话启动指令仍停留在 B-04 之前；本轮统一。
- 实施索引的最近核实 HEAD 落后于已同步提交；本轮交接完成后更新为准确的文档提交基线。
- 总计划已记载 B-04 关闭；本轮补充 B-05 启动与最终门禁要求。

### B-05 当前状态

- 阶段功能范围、B-04 CI 和用户浏览器验收证据复核通过。
- 用户本机最终质量门禁尚待执行：`npm.cmd run format`、`lint`、`typecheck`、`test`、`build`。
- 最终交接摘要、文档索引最终 HEAD 与 G8-08-C 启动指令待门禁完成后收尾。
- B-05 未关闭；G8-08-C 未启动。


## 20. G8-08-B-05 阶段整体验收与交接关闭（2026-12-20）

### 最终门禁证据

- 用户已将分支快进同步至 `50f57a183c2c6c7ebb1771cd5657c55a9a838341`；`git status --short --branch` 显示工作区干净并跟踪 origin 分支。
- 用户明确确认 GitHub CI 通过、真实浏览器验收通过。
- 用户本机在上述 HEAD 执行以下命令，均通过：`npm.cmd run format`、`npm.cmd run lint`、`npm.cmd run typecheck`、`npm.cmd run test`、`npm.cmd run build`。
- Vitest：12 个测试文件、76/76 tests 通过。
- ESLint：0 errors、6 条 React Hook `exhaustive-deps` warnings；均为 warning，不阻断门禁。
- TypeScript 检查通过；Vite production build 成功。
- 本轮 CI 可查到文档提交 Shell Script Line Endings #2216 Success；B-04 代码提交对应 Frontend CI #792、Staging Compose Validation #1113、Shell Script Line Endings #2201 均 Success。用户确认本阶段 GitHub CI 通过。

### 阶段交付范围

- B-01：组织级首页真实项目列表读取、加载 / 空 / 错误等状态。
- B-02：项目卡片入口与五个业务中心快捷导航。
- B-03：组织切换隔离、旧组织迟到请求保护、项目详情组织归属校验。
- B-04：首页顶部栏 761–1024px 响应式适配；用户确认 320 / 768 / 1280 / 1440px 与 Light / Dark 真实浏览器验收通过。
- B-05：自动化与 CI 证据复核、最终质量门禁、实施计划 / 建设记录 / frontend README / 文档索引 / 总计划交接同步。
- 全阶段未修改后端、数据库、Migration、Prompt、AI Provider、任务状态机或 SSE 协议；未创建 AI 任务、未调用 Provider。

### 明确未包含

- G8-08-C 项目级工作台与只读 summary API 尚未实施。
- G8-08-D 组织项目列表 SQL 分页优化尚未实施。
- 不将 B 阶段验收扩展为 G8-07 暂缓的 SSE 断线恢复、任务分页、取消 / 重试等浏览器专项验收。

### 交接与下一阶段准入

- **G8-08-B 正式关闭**：B-00、B-01、B-02、B-03、B-04、B-05 全部完成。
- G8-08-A 冻结设计契约继续有效；C 必须严格遵守组织级首页 / 项目级工作台分层、真实业务数据来源、归档项目只读及既有任务 / SSE / 深链契约。
- **下一步唯一入口：G8-08-C 只读实施准备**。先审查当前代码、API、数据模型、权限、归档项目行为、现有任务与深链契约；形成实施拆分和验收矩阵后再请求实施授权。
- 不在本次 B-05 关闭过程中启动 C 的代码实施或 D 的 SQL 优化。
