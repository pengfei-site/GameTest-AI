# PR-08 Slice 06 / G8-06：测试用例中心建设记录

- 项目：GameTest AI V2.0.0
- 仓库：`pengfei-site/GameTest-AI`
- 主线：`refactor/v2.0.0-architecture`
- 启动日期：2026-12-18
- 前置阶段：G8-05 / Slice 05 测试点管理中心已正式关闭；G7 / PR-07 P0 已完成正式交接。
- 状态：**G8-06 / Slice 06 已于 2026-12-18 正式关闭：Frontend CI、Staging Compose Validation、Shell Script Line Endings 通过；用户确认本轮真实浏览器验收通过。**
- 工作方式：直接在主线推进，不创建额外功能分支；代码、测试与文档同步提交。

## 1. 建设目标

建设 React「测试用例中心」，承接 G7 已交付的 TestCaseGenerationBatch / Item / TestCase / TestCaseVersion API 与不可变来源 Snapshot，使测试人员能够：

1. 从已完成的 G6 测试点生成批次发起 G7 测试用例生成。
2. 查看测试用例生成批次、执行状态、结果摘要与失败信息。
3. 按来源测试点查看 Generation Item、Validator 诊断和冻结 Snapshot。
4. 浏览测试用例列表、完整详情与版本历史。
5. 对授权用例执行版本化编辑；服务端继续执行 G7 Validator / 冻结来源校验。
6. 通过版本 ID、内容和 SHA-256 追溯用例来源，不把当前上游状态覆盖为历史快照。

## 2. 当前后端 API / Service 基线

代码审查确认以下能力已经存在，本 Slice 优先复用，不重复建设后端领域模型：

| 能力 | API |
|---|---|
| 从 G6 测试点批次发起 G7 生成 | `POST /projects/{project_id}/test-point-generation-batches/{batch_id}/test-case-generation-batches` |
| 项目下 G7 批次列表 | `GET /projects/{project_id}/test-case-generation-batches?page=&page_size=` |
| G7 批次详情 | `GET /projects/{project_id}/test-case-generation-batches/{batch_id}` |
| 批次下逐来源点 Item 列表 / 详情 | `GET /projects/{project_id}/test-case-generation-batches/{batch_id}/items`、`.../items/{item_id}` |
| 批次下生成用例列表 | `GET /projects/{project_id}/test-case-generation-batches/{batch_id}/test-cases` |
| TestCase 详情 / 版本历史 | `GET /projects/{project_id}/test-cases/{test_case_id}`、`.../{test_case_id}/versions` |
| TestCase 版本化编辑 | `PATCH /projects/{project_id}/test-cases/{test_case_id}` |

### 2.1 生成请求契约

- Header 必须携带 `Idempotency-Key`。
- Body 仅使用既有契约：`generation_profile`、`options.include_test_data`、`options.include_preconditions`、`selection.mode=all_eligible`。
- 成功返回 HTTP 202，提供 `task_id`、`resource_id`（G7 Batch ID）、Task / Events URL。
- 服务端从来源 G6 批次的冻结执行配置和 G7 Prompt 解析规则确定执行配置；前端不读取 Provider Secret，不绕过服务端准入。
- 生成准入由服务端重新检查来源 Batch、TestPoint 当前版本、hash 和冻结 Requirement Context；零 eligible 等业务拒绝必须展示真实错误，不由前端伪造通过状态。

### 2.2 读取 / 编辑契约

- G7 Batch 状态：queued / running / succeeded / partial / failed / cancelled。
- Item 包含逐来源点状态、generated_count、validation_summary、错误摘要，以及只读 source_snapshot 投影。
- TestCase 内容字段：title、objective、preconditions、steps、postconditions、priority、test_data。
- `steps[]` 必须逐步展示 `step_no`、`action`、`expected_result`；不得把逐步预期结果压平为一段文本。
- TestCase 版本历史包含 version_no、content、content_sha256、change_source、change_summary、created_by、created_at。
- PATCH 使用 `expected_version_no`；成功追加不可变版本，409 返回当前版本信息，422 表示服务端 Validator / 来源校验失败。

## 3. 权限与安全边界

- 创建生成使用 `test_case.generate`；读取 Batch / Item / Case / Version 使用 `test_case.read`；编辑使用 `test_case.update`。
- 项目组织范围由后端解析；越权或资源不存在按既有 API 返回 404，不在前端自行判定安全。
- 前端不得暴露 Provider Secret、完整 Prompt、内部凭据或无关租户数据。
- 不能把只读角色的页面隐藏等同于后端权限控制；服务端始终是最终授权边界。

## 4. G8-06 首轮交付范围

### 4.1 工作区与生成

- 增加 TestCase API Client、`/test-cases` 路由和导航入口。
- 项目选择、来源 G6 TestPoint Batch 选择、G7 TestCase Batch 列表 / 详情。
- 对状态为 succeeded / partial 的来源批次提供生成入口；其余状态禁用入口。是否存在 eligible 点以服务端响应为准。
- 生成成功后刷新 G7 Batch 列表并定位新批次；展示 Task ID、Batch 状态和服务端结果摘要。
- queued / running 批次按有限间隔轮询 Batch 状态；终态停止轮询。不在本 Slice 重建全局 Task Center / SSE。

### 4.2 Item / Snapshot / TestCase

- 展示批次 Item 列表和单项状态、Validator 摘要、错误码 / 错误信息。
- 展示每个 Item 对应的冻结 Snapshot：来源 TestPoint ID、Version ID、point_key、内容与 SHA-256。
- 展示 TestCase 列表、完整内容详情和来源 Item / Snapshot 追溯。
- 版本历史只读展示完整版本内容、逐步 expected_result、SHA-256 和版本元数据。

### 4.3 版本化编辑

- 对具有 `test_case.update` 权限的用户开放编辑入口。
- 编辑只开放既有 TestCase 内容字段；提交 expected_version_no 与 change_summary。
- 422 显示服务端校验错误并保留草稿，不创建新版本。
- 409 刷新服务端当前版本并保留草稿；用户明确选择放弃草稿或基于最新版本重试，不静默覆盖、不自动重放。
- 成功编辑追加新版本；历史版本保持不可变。

## 5. 明确不纳入本 Slice

- 不建设人工审核、AI Reviewer、人工 approved / rejected 状态、审核意见或审核历史。
- 不实现 P1 TestCaseValidationRun 表 / API。
- 不实现 Excel / CSV / 其他用例导出；不实现手工新建用例、物理删除或软删除管理入口。
- 不重建 AI 配置 CRUD、全局 AI Task Center 或 SSE；只复用既有 Task URL / Batch 状态。
- 不修改 ADR-021 D06 / G7 P0 来源准入、TestCase 数据模型、Migration 或现有 API 契约。若审查发现正式契约缺口，先记录证据并按 ADR / OpenAPI 流程处理。
- 不回头扩展已关闭的 G8-05。

## 6. 已知 API 表现与前端处理约束

- Batch / Item / Case / Version 列表 API 接受 page / page_size，但当前响应 meta 不提供 total；前端采用 page_size 探测式“上一页 / 下一页”或加载更多，不伪造总数。
- G7 Batch 列表与 Item / Case / Version 列表均为服务端分页；前端不可只请求第一页后宣称资产总量。
- G7 Batch 列表不直接包含 Item 汇总列表；需要按选中 Batch 独立读取 Items。
- Case 列表不内嵌 Item Snapshot；通过 Case.generation_item_id 请求对应 Item 详情完成来源追溯。
- TestCase PATCH 的服务端 Asset Service 已通过行锁、expected_version_no、来源 Snapshot 和冻结 Requirement Context 调用 `TestCaseContentValidator`；前端校验不能替代该路径。

## 7. 验收矩阵

| 编号 | 场景 | 通过标准 |
|---|---|---|
| TC-01 | 导航 / 路由 | 登录后 TestCase 中心可打开；组织 / 项目切换隔离查询状态 |
| TC-02 | G7 批次列表 | 正确展示状态、批次号、来源 G6 Batch、Task、创建 / 完成时间与结果摘要 |
| TC-03 | 发起生成 | 仅对 succeeded / partial 来源批次提供入口；Idempotency-Key 正确；202 后定位新 Batch |
| TC-04 | 生成拒绝 | 409 / 422 / 503 等服务端拒绝清晰展示；不伪造成功或重复创建 |
| TC-05 | Batch 状态 | queued / running 轮询刷新；终态停止轮询；刷新页面可恢复 |
| TC-06 | Item 结果 | 显示逐来源点状态、generated_count、validation_summary 与错误摘要 |
| TC-07 | 来源快照 | 能追溯 source TestPoint / Version / point_key / content / SHA-256 |
| TC-08 | TestCase 详情 | 完整显示字段；steps 的 action 与 expected_result 按步骤对应展示 |
| TC-09 | 版本历史 | 显示不可变版本内容、SHA、来源、操作者、修改摘要与时间 |
| TC-10 | 版本化编辑 | 成功创建新版本，旧版本不变 |
| TC-11 | 服务端 422 | 显示校验错误、保留草稿、历史不新增版本 |
| TC-12 | 并发 409 | 刷新最新版本、保留草稿、用户明确选择后再试 |
| TC-13 | RBAC / 租户隔离 | read / generate / update 权限分别由后端强制；越权资源 404 |
| TC-14 | 空 / 错误状态 | 无项目、无来源批次、无 G7 批次、无 Item、无 Case、网络错误均有真实反馈 |
| TC-15 | 真实闭环 | 真实 API + PostgreSQL + Worker + React 浏览器覆盖生成、结果、来源追溯、编辑与版本历史 |
| TC-16 | 禁止范围 | 无人工审核 / AI Reviewer / P1 ValidationRun / 导出 / 手工新建 / 删除入口 |

## 8. 当前审查结论与执行顺序

已核对的实现文件：

- `backend/app/api/test_cases.py`：已具备生成 POST、Batch / Item / Case / Version GET 与 Case PATCH。
- `backend/app/test_cases/assets.py`：已具备分页读取、行锁、版本冲突、来源 Snapshot / frozen context 校验、版本追加。
- `backend/app/test_cases/service.py`：已具备 G7 来源准入、幂等创建、Provider / Prompt 执行配置和 Worker 生成服务。
- `backend/app/test_cases/validator.py`：已具备独立 TestCase Schema / source snapshot / requirement context Validator。
- `backend/app/test_cases/models.py`：G7 Batch / Snapshot / Item / Case / Version 模型已存在。
- `docs/decisions/ADR-021-PR07-TestCase来源快照与版本契约.md`：D06 / D08 等约束为实现依据。
- `docs/openapi-v2.yaml`：G7 生成、Batch / Item / Case / Version API 已有 OpenAPI 契约。
- `frontend/src/App.tsx`：已开放 `/test-cases` 路由与导航；`TestCaseCenterPage.tsx` / `testCaseApi.ts` 已实现首轮工作区与 API Client。

执行顺序：
1. 先实现 API Client 与 TestCase 中心只读工作区（Batch / Item / Case / Snapshot / Version）。
2. 接入 G7 生成入口与 Batch 状态恢复 / 有限轮询。
3. 完成 TestCase 版本化编辑、422 / 409 草稿恢复。
4. 增加页面 / API Client 自动化测试，运行 Frontend CI 与 Backend CI。
5. 用户本机真实后端 / PostgreSQL / Worker 浏览器验收，关闭 Slice 06。

首轮前端实现和 CI 已通过；用户随后明确确认真实浏览器验收通过。正式关闭依据与证据边界见第 10 节。


## 9. 首轮前端纵向实现与 CI 证据（2026-12-18）

### 9.1 已提交实现

- 代码提交：`e2638e44fff70ff22f684ba73e5a220659343720`；随后 CI 的 Prettier 自动格式化提交：`babebc712400a6a610405b230b6185b40d6f2767`。当前主线 HEAD 以 GitHub 分支实时值为准。
- 新增 `frontend/src/testCaseApi.ts`：封装 G7 Batch / Item / TestCase / Version 查询、生成 POST 与版本化 PATCH。
- 新增 `frontend/src/TestCaseCenterPage.tsx`：项目 / 来源 G6 批次 / G7 批次工作区；生成入口；批次状态轮询；Item 执行结果；来源 Snapshot 追溯；TestCase 详情、版本历史与编辑。
- 新增 `frontend/src/TestCaseCenterPage.test.tsx`；更新 `App.tsx`、`App.test.tsx` 和 `styles.css`，正式开放导航与路由。
- 生成请求使用 `Idempotency-Key`；同一来源批次与相同选项的失败重试复用同一 key，成功后清除本次 intent key；修改来源或选项后生成新 key。
- 批次进入终态后刷新用例列表与批次状态；列表按 API page / page_size 翻页，不伪造服务端未提供的 total。
- TestCase 步骤中的 `action` / `expected_result` 按步骤独立展示与编辑；不将逐步预期结果压平成单段文本。
- 版本化编辑复用既有 PATCH 契约：422 显示结构化服务端校验信息并保留草稿；409 刷新当前版本并保留草稿，需用户明确选择放弃或基于最新版本重试。
- 本轮仅修改前端与文档，无后端源代码、OpenAPI、ORM / Migration、数据库数据卷或 ADR 变更。

### 9.2 CI 最终结果

- **Frontend CI** [#50284689415](https://github.com/pengfei-site/GameTest-AI/actions/runs/50284689415)：Success。9 个测试文件 / 50 个测试通过；Lint、TypeScript、Vitest、Prettier、Vite production build、开发服务器 smoke、Chromium authentication lifecycle smoke 全部通过。
- **Staging Compose Validation** [#50284689493](https://github.com/pengfei-site/GameTest-AI/actions/runs/50284689493)：Success。Compose / Caddy 配置、Backend / Web 镜像构建、PostgreSQL roles / migrations / ACL、备份与隔离恢复、hardened Web smoke 全部通过。
- **Shell Script Line Endings** [#50284689413](https://github.com/pengfei-site/GameTest-AI/actions/runs/50284689413)：Success。
- 本轮没有修改 Backend 源文件，因此未触发独立 Backend CI；Staging workflow 已重新构建 Backend 镜像并执行 PostgreSQL 角色 / 迁移 / ACL 与备份恢复验证。
- Chromium smoke 仅覆盖既有 authentication lifecycle，不代表 TestCase 生成业务页面的浏览器 E2E。

### 9.3 验收目标（已由用户确认通过）

以下为本 Slice 真实浏览器验收目标；用户已确认本轮浏览器验收通过。

1. 打开 `/test-cases`，选择项目和 succeeded / partial 的来源 G6 TestPoint Batch。
2. 发起 G7 生成；确认 202 接受响应、Task ID、Batch 状态与实际 Worker 完成结果。
3. 检查 Item 数量、状态、Validator 摘要、错误信息，以及 Snapshot 的来源 TestPoint Version ID、point_key、content 和 SHA-256。
4. 检查生成用例的步骤操作与逐步预期结果、测试数据和来源 Item 追溯。
5. 编辑用例并创建新版本；验证 422 保留草稿、两个标签页并发编辑时 409 保留草稿与明确重试。
6. 使用只读角色确认查看能力和服务端 PATCH 拒绝。

当前自动化页面测试使用 Mock API；Staging CI 不会触发真实 AI Provider 生成。本轮不宣称真实 G7 生成已完成。

### 9.4 后续阶段

G8-06 已关闭。后续按总计划进入 G8-07；先审查该阶段需求文档与现有实现差异，再形成缺口清单。


## 10. 真实浏览器验收与 G8-06 正式关闭（2026-12-18）

### 10.1 用户真实浏览器验收

- 用户于 2026-12-18 明确确认：本轮 CI 已通过，测试用例中心真实浏览器验收通过。
- 本项记录为用户确认的本地真实浏览器运行验收，不冒充 GitHub Actions Chromium 自动化 E2E，也不虚构截图、录屏或独立浏览器报告。
- 验收对象为本 Slice 的测试用例中心业务页面与真实后端 / Provider / Worker 联动。此前记录的验收目标包括生成请求与任务 / Batch 状态、Item 与 Validator 结果、来源 Snapshot 追溯、逐步预期结果、版本历史 / 编辑，以及 422 / 409 草稿恢复与权限边界；本记录不补写未由用户逐项提供的测试数据或响应值。

### 10.2 CI 最终证据复核

- **Frontend CI** [#50284689415](https://github.com/pengfei-site/GameTest-AI/actions/runs/50284689415)：Success；9 个测试文件 / 50 个测试通过。Lint、TypeScript、Vitest、Prettier、Vite production build、开发服务器 smoke 与 Chromium authentication lifecycle smoke 均通过。
- **Staging Compose Validation** [#50284689493](https://github.com/pengfei-site/GameTest-AI/actions/runs/50284689493)：Success；Compose / Caddy 配置、Backend / Web 镜像构建、PostgreSQL roles / migrations / ACL、备份与隔离恢复、hardened Web smoke 均通过。
- **Shell Script Line Endings** [#50284689413](https://github.com/pengfei-site/GameTest-AI/actions/runs/50284689413)：Success。
- **最新文档提交复核**：本记录更新前主线 HEAD 为 `f1c16937df96a4b4597dc568879056c4f0d705e9`；其 Push 触发的 Shell Script Line Endings [#50285042191](https://github.com/pengfei-site/GameTest-AI/actions/runs/50285042191) Success。该提交仅修改建设文档，不含业务代码变更。
- Frontend CI / Staging Compose Validation 对应 G8-06 首轮前端代码提交 `e2638e44fff70ff22f684ba73e5a220659343720`；随后 Prettier 格式化提交为 `babebc712400a6a610405b230b6185b40d6f2767`。本 Slice 未修改 Backend 源文件，因此没有独立 Backend CI；Staging Compose Validation 已重新构建 Backend 镜像并执行数据库角色、迁移、ACL 与备份恢复验证。
- Chromium smoke 仅覆盖 authentication lifecycle，不将其描述为 TestCase 业务页面自动化 E2E。Staging Compose Validation 也不代表真实 VPS / HTTPS 部署验收。

### 10.3 关闭结论与范围边界

- **G8-06 / PR-08 Slice 06「测试用例中心」正式关闭。** 关闭依据为：首轮前端纵向实现已提交、对应 Frontend CI / Staging Compose Validation / Shell Script Line Endings 通过，以及用户明确确认真实浏览器验收通过。
- 本 Slice 未修改 Backend / OpenAPI / ORM / Migration / 数据库 Schema；不改变 G7 P0 与 ADR-021 来源快照 / 版本契约。
- 未增加人工审核、AI Reviewer、人工 approved / rejected 状态、P1 TestCaseValidationRun、导出、手工新建用例或删除入口；不回头扩展 G8-05。
- G8-06 关闭不代表 G8 / PR-08 整体完成，也不代表真实 VPS / HTTPS 部署验收完成。
- **下一阶段**：按总计划进入 G8-07；先核对 G8-07 需求文档与现有实现，形成差异清单，再开始该阶段工作。
