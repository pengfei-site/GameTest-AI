# AI 配置中心 JA-01 RBAC 权限矩阵联合验收结项记录

**验收项：** JA-01 RBAC 权限矩阵  
**记录日期：** 2026-12-23  
**代码基线：** PR #34 Merge Commit `719607309bf71e86dd5ce5ba8dd791dc5ab2ecb0`  
**目标分支：** `refactor/v2.0.0-architecture`

## 1. 验收结论


**最新状态（截至 2026-12-30）：** JA01 五角色真实浏览器导航与页面交互验收已完成，Owner、Admin、Test Lead、Tester、Viewer 共 5/5 PASS。历史第 4 节“未验证”是 2026-12-23 时点记录，已由第 7.10 节的本地 E2E 浏览器验收增量更新；Membership 暂停场景仍未验证，AI 配置写入 Gate 仍保持关闭。

**后端自动化权限矩阵通过；真实浏览器五角色矩阵因尚未创建对应测试角色而暂缓、未验证；JA-01 整体部分通过。**

PR #34 补齐了系统角色在 AI 配置 API 上的读取 / 创建授权矩阵，以及 Membership 暂停后的权限上下文和直接 API 拒绝验证。自动化结果不能替代真实浏览器逐角色验收。

## 2. 自动化验收矩阵

| 角色 / 状态 | Provider / Model / Prompt / Audit 读取 | Provider / Model / Prompt 创建 |
|---|---|---|
| Owner | 允许（200） | 允许（201） |
| Admin | 允许（200） | 允许（201） |
| Test Lead | 允许（200） | 允许（201） |
| Tester | 拒绝（404） | 拒绝（404） |
| Viewer | 拒绝（404） | 拒绝（404） |
| Membership 暂停 | 权限上下文及 Provider GET 拒绝（404） | Provider POST 拒绝（404） |

测试使用隔离的测试用户 / 组织、系统角色 Membership 和测试凭据；Provider Base URL 使用不可解析的测试域名，不发起真实 Provider 请求。

## 3. CI 证据

- PR #34 最终 CI 5/5 全部通过。
- 合并后主线 CI 4/4 全部 `completed / success`，包括 Backend CI、Staging Compose Validation、Shell Script Line Endings，以及相关 Compose / 脚本解析检查。
- 证据基线为 PR #34 Merge Commit `719607309bf71e86dd5ce5ba8dd791dc5ab2ecb0`；具体运行记录可从 [PR #34](https://github.com/pengfei-site/GameTest-AI/pull/34) 及其 Checks 页面追溯。
- CI 通过仅证明自动化流水线覆盖范围内的结果，不代表真实浏览器验收通过。

## 4. 未验证项

| 子项 | 状态 | 后续要求 |
|---|---|---|
| 真实浏览器 Owner 角色体验 | 未验证 | 登录并核对导航、读取和管理入口 |
| 真实浏览器 Admin 角色体验 | 未验证 | 登录并核对导航、读取和管理入口 |
| 真实浏览器 Test Lead 角色体验 | 未验证 | 登录并核对导航、读取和管理入口 |
| 真实浏览器 Tester 角色体验 | 未验证 | 登录并确认菜单隐藏、直接访问拒绝 |
| 真实浏览器 Viewer 角色体验 | 未验证 | 登录并确认菜单隐藏、直接访问拒绝 |
| 真实浏览器 Membership 暂停场景 | 未验证（暂缓） | 尚未创建对应测试角色 / 场景账号；后续需验证会话中的组织权限上下文与页面访问行为 |

## 5. 安全与范围边界

- 本次 PR 仅补充自动化测试，不修改业务逻辑、Migration 或数据库结构。
- 未调用真实 Provider，未启用 AI Review，未部署。
- 未开启 `AUDIT_WRITES_ENABLED`、`PROVIDER_WRITES_ENABLED`、`MODEL_WRITES_ENABLED` 或 `PROMPT_WRITES_ENABLED`。
- 真实浏览器验收、运行环境操作及任何 Gate 开启均不包含在本次授权内，须另行确认。

## 6. 后续联合验收状态

JA-01 的自动化 API 权限矩阵已通过，真实浏览器角色矩阵仍未验证；暂缓原因是尚未创建对应测试角色，本轮不创建角色或调整权限配置。JA-02～JA-05 维持各自验收记录中的状态；本记录不改变组织切换、真实历史数据或其他浏览器验收的证据边界。


## 7. 2026-12-29～2026-12-30 本地 E2E 四角色账号与权限联合验收增量

**本节是 2026-12-23 历史记录之后的增量快照；不改写第 1～6 节当时的验收结论。** 本轮完成了 JA01 四个测试账号创建、四角色登录身份与权限集合核验，以及 Owner、Admin、Test Lead 项目更新正向验证和 Tester、Viewer 项目更新负向验证。五个角色的项目更新 API 权限验证均已完成；这不代表五角色完整真实浏览器页面功能矩阵已经关闭。

### 7.1 测试环境与账号创建

- 环境：本地 E2E；数据库 `gametest_ai_e2e`；组织 `GameTest AI`（ID `8e7fe89e-3b79-4f13-afff-e8162c151da1`）。
- 原 Owner 用户 ID：`dd2b8a2d-4f30-402f-bec2-a847c37bdf2a`；本轮未修改原 Owner。
- 创建脚本：`backend/scripts/postgres/e2e/create_ja01_test_accounts.py`；PowerShell wrapper：`backend/scripts/postgres/e2e/run_create_ja01_test_accounts.ps1`。
- 创建结果：`JA01_CREATE_PASS`；新增 4 users、4 memberships；新增 roles / organizations / sessions 均为 0。账号使用已批准的 admin、test_lead、tester、viewer 系统角色；用户与 Membership 均 active，`email_verified_at` 为 NULL。
- 密码以 Argon2id 哈希保存；初始凭据仅保存在本机受限 ACL 目录，不进入仓库或聊天记录。凭据文件路径和秘密值不在本记录中复述。
- 创建后只读数据库核验确认四个邮箱对应的用户、组织 Membership 和角色映射正确；`ja01_user_count=4`、`ja01_membership_count=4`、`ja01_session_count=0`；原 Owner 仍为 active 且保有 owner Membership。核验事务以 ROLLBACK 结束。

### 7.2 四角色登录与读取基线

| 测试账号角色 | User ID | Permission 数量 | 同一组织项目列表读取 |
|---|---|---:|---|
| Admin | `e19cfec4-fa5d-49c8-82c1-8789f2de31a0` | 31 | PASS（200） |
| Test Lead | `15eb4152-e4d9-4fe0-be5e-ee2eca34b30d` | 26 | PASS（200） |
| Tester | `caf79fd3-557f-4327-9379-1957069359e8` | 7 | PASS（200） |
| Viewer | `dfc6fa41-d618-4ee2-a958-722ad580bfbe` | 6 | PASS（200） |

四个账号均成功登录并核对了 user identity、组织、role_code、permission_codes；四个账号均能读取项目 `测试项目`（ID `4d2b38be-adf4-401b-b8f5-ea0f356a852f`）。这证明登录和读取基线，不等于每项写权限都已通过运行时验证。

### 7.3 Viewer 项目更新负向验证

- 目标：Viewer 对项目 `4d2b38be-adf4-401b-b8f5-ea0f356a852f` 发送一次空 JSON PATCH（`{}`），用于验证缺少 `project.update` 时后端拒绝更新。
- 第一次请求因 Console fetch 未携带有效认证而返回 401（`UNAUTHENTICATED`），不作为权限结果。
- 随后复用浏览器成功 GET 请求的认证上下文再次执行一次 PATCH，后端返回 404，响应为 `NOT_FOUND / Project not found`。该结果不是 403。
- 源码依据：`backend/app/api/projects.py` 的 `_require_project_permission()` 先查询未软删除项目，再调用 `IdentityRepository.has_permission(user_id, organization_id, "project.update")`；项目不存在或权限检查为 false 均统一抛出 HTTP 404，以隐藏资源存在性。
- `backend/app/identity/service.py` 的 `has_permission()` 要求 active Membership、active Organization、匹配 Permission.code，且角色为系统角色或当前组织角色。Viewer 已核验的 6 项权限中不含 `project.update`。
- 因而该 404 与当前资源隐藏策略一致；不能把它记成 403，也不能单凭 404 推断权限分支单独命中。结合 Viewer 已能读取同一项目、项目 ID 对照一致、源码权限规则和后续数据库状态复核，构成此次负向验证证据。
- 请求后只读数据库复核项目记录：`name=测试项目`、`description=NULL`、`status=active`、`updated_at=2026-12-17 07:20:47.675446+00`、`deleted_at=NULL`，与 PATCH 前 GET 结果一致；查询事务为 READ ONLY 并以 ROLLBACK 结束。未观察到项目数据变化。

**子项结论：** `JA01-Viewer-Project-Update-Negative` 按资源隐藏策略验收通过（HTTP 404；项目状态未变化）。该结论不等同于“HTTP 403 验收通过”。

### 7.4 当前状态与未完成项

| 子项 | 当前状态 | 说明 |
|---|---|---|
| 四个 JA01 测试账号创建及 Membership | PASS | 仅新增 4 users + 4 memberships；未新建角色 / 组织 / session |
| Admin / Test Lead / Tester / Viewer 登录身份与权限集合 | PASS | 已核验角色、组织及权限集合 |
| 四角色项目列表读取 | PASS | 同一项目 GET 200 |
| Viewer 项目更新负向验证 | PASS（资源隐藏语义） | PATCH 404；源码策略与只读数据复核相符 |
| Tester 项目更新负向运行时验证 | PASS（资源隐藏语义） | PATCH 404；项目数据只读复核未变化 |
| Test Lead 项目更新正向运行时验证 | PASS | Test Lead 创建专用项目（201）、PATCH 更新描述（200）、重新 GET（200）及数据库只读复核均一致 |
| Admin 项目更新正向运行时验证 | PASS | Admin 创建专用项目（201）、PATCH 更新描述（200）、重新 GET（200）及数据库只读复核均一致 |
| Owner 项目更新正向运行时验证 | PASS | Owner 创建专用项目（201）、PATCH 更新描述（200）、重新 GET（200）及数据库只读复核均一致 |
| 五角色完整浏览器导航 / 页面交互矩阵 | 部分未验证 | 当前证据不能替代所有角色的逐页浏览器验收 |
| Membership 暂停场景 | 未验证 | 不在本轮账号创建及测试范围内 |
| AI 配置写入 Gate | 保持关闭 | 本轮未开启任何审计 / Provider / Model / Prompt 写入 Gate，未调用真实 Provider |

### 7.5 本轮范围与安全边界

- 本轮在本地 E2E 环境执行已授权的 JA01 测试账号创建、Viewer / Tester 各一次负向 PATCH，以及 Owner / Test Lead / Admin 各自专用项目创建和一次 description 更新，并对正向更新结果执行重新 GET 与 PostgreSQL 只读复核。
- 未修改角色定义、role_permissions、组织、原 Owner 的身份或 Membership、Migration、业务代码或 AI 配置 Gate。
- 未创建 sessions；未部署；未调用真实 Provider。Owner、Test Lead、Admin 专用测试项目均保留，不执行清理。
- 本节是验收证据记录，不声明本地环境以外的 Staging / Production 结果。

### 7.6 Tester 项目更新负向验证

- 测试账号：JA01 Tester；角色 `tester`；已核验权限集合不包含 `project.update`。
- 目标项目：`测试项目`，ID `4d2b38be-adf4-401b-b8f5-ea0f356a852f`，组织 ID `8e7fe89e-3b79-4f13-afff-e8162c151da1`。
- PATCH 前项目列表 GET 返回 HTTP 200，确认 Tester 能读取同一项目，且项目 `deleted_at=NULL`。
- 对 `/api/v1/projects/4d2b38be-adf4-401b-b8f5-ea0f356a852f` 执行一次空 JSON `{}` PATCH，HTTP 返回 404 `NOT_FOUND / Project not found`，`retryable=false`。
- Request ID：`42bdd93f-454c-4288-bc78-0750cad9e839`。
- 源码依据：`backend/app/api/projects.py` 的 `_require_project_permission()` 在更新前检查 `project.update`；项目不存在或权限检查失败均统一返回 404，以隐藏资源存在性。
- PATCH 后使用 `gametest_e2e` Runtime 账号执行 READ ONLY 事务复核：项目名称 `测试项目`、`description=NULL`、`status=active`、`updated_at=2026-12-17 07:20:47.675446+00`、`deleted_at=NULL`，均与请求前基线一致；事务以 ROLLBACK 结束。
- 因此该结果符合资源隐藏策略，不能记为 HTTP 403。结合 Tester 已成功读取同一项目、角色权限集合、后端鉴权实现和数据库状态未变化，构成此次负向验收证据。

**子项结论：** `JA01-Tester-Project-Update-Negative` PASS（HTTP 404 资源隐藏语义；项目数据未变化）。不等同于 HTTP 403 验收通过。



### 7.7 Test Lead 项目更新正向验证

- 测试账号：JA01 Test Lead；角色 `test_lead`；User ID `15eb4152-e4d9-4fe0-be5e-ee2eca34b30d`。该角色权限集合包含 `project.create` 与 `project.update`。
- 为避免修改既有业务项目，本次由 Test Lead 创建专用测试项目：名称 `JA01 Test Lead Update Test`，Key `JA01-TL-POS-20261230`，项目 ID `4e7f18ed-9b30-4069-8b60-724cc5bf15eb`，组织 ID `8e7fe89e-3b79-4f13-afff-e8162c151da1`。创建响应 HTTP 201；`created_by` 与 Test Lead User ID 一致；初始描述为 `JA01 Test Lead positive update baseline`，状态为 `active`。
- 对该专用项目执行一次 `PATCH /api/v1/projects/4e7f18ed-9b30-4069-8b60-724cc5bf15eb`，仅更新 `description` 为 `JA01 Test Lead positive update verified`；响应 HTTP 200。Request ID：`dc03dc51-da87-42f1-9875-f10a8b888473`。
- 随后重新 GET 同一项目，HTTP 200，返回描述仍为 `JA01 Test Lead positive update verified`。GET Request ID：`1ceac21b-6a20-475d-ae97-abdf5c565431`。
- 使用 PostgreSQL Runtime 账号 `gametest_e2e` 对该项目执行只读事务复核，数据库中的项目 ID、组织、名称、Key、描述、状态、创建者、创建时间、更新时间均与 API 结果一致；`updated_at=2026-12-29 16:47:55.580601+00`，`deleted_at=NULL`；事务以 ROLLBACK 结束。未对该项目执行删除或清理。

**子项结论：** `JA01-TestLead-Project-Update-Positive` PASS。Test Lead 的项目创建与项目更新已通过真实后端 API 正向验证，更新值经重新 GET 和数据库只读复核确认持久化。该结论仅覆盖本次专用项目和 description 字段，不代表 Admin 正向写权限或完整页面交互矩阵已通过。

### 7.8 Admin 项目更新正向验证

- 测试账号：JA01 Admin；角色 `admin`；User ID `e19cfec4-fa5d-49c8-82c1-8789f2de31a0`。身份查询 Request ID：`c570717d-44e6-4bfb-ba13-eda220321a64`；目标组织项目列表 GET 返回 HTTP 200。
- 为避免修改既有业务项目，本次由 Admin 创建专用测试项目：名称 `JA01 Admin Update Test`，Key `JA01-ADM-POS-20261230`，项目 ID `1cc456e7-865a-4380-8d11-624df93fedcb`，组织 ID `8e7fe89e-3b79-4f13-afff-e8162c151da1`。创建响应 HTTP 201；Request ID：`3a474df9-28b9-4300-9a5a-b00b9af5ea34`；`created_by` 与 Admin User ID 一致；初始描述为 `JA01 Admin positive update baseline`，状态为 `active`。
- 对该专用项目执行一次 `PATCH /api/v1/projects/1cc456e7-865a-4380-8d11-624df93fedcb`，仅更新 `description` 为 `JA01 Admin positive update verified`；响应 HTTP 200。Request ID：`1cf61436-6711-413d-a1e8-b83dd8f18376`。
- 随后重新 GET 同一项目，HTTP 200，返回描述仍为 `JA01 Admin positive update verified`，且 `updated_at` 与 PATCH 响应一致。GET Request ID：`6fc26beb-e364-429d-9b39-4f7b12d4a233`。
- 使用 PostgreSQL Runtime 账号 `gametest_e2e` 对该项目执行只读事务复核：项目 ID、组织、名称、Key、描述、状态、创建者、创建时间、更新时间均与 API 结果一致；`updated_at=2026-12-29 17:24:53.763109+00`，`deleted_at=NULL`；事务以 ROLLBACK 结束。未对该项目执行删除或清理。

**子项结论：** `JA01-Admin-Project-Update-Positive` PASS。Admin 的项目创建与项目更新已通过真实后端 API 正向验证，更新值经重新 GET 和数据库只读复核确认持久化。该结论仅覆盖本次专用项目和 description 字段，不代表完整页面交互矩阵或 AI 配置写入 Gate 已通过。


### 7.9 Owner 项目更新正向验证

- 测试身份：原 Owner；Email `551696880@qq.com`；User ID `dd2b8a2d-4f30-402f-bec2-a847c37bdf2a`。身份查询 Request ID：`6deb7108-8e83-4f2c-bddc-8a9521eff527`。组织项目列表 GET 返回 HTTP 200，组织 ID 为 `8e7fe89e-3b79-4f13-afff-e8162c151da1`；列表 Request ID：`5a8b1f2e-2e6c-4c80-a186-5beabd7cdbec`。
- Owner 创建专用项目：名称 `JA01 Owner Update Test`，Key `JA01-OWN-POS-20261230`，项目 ID `31071201-0989-4c70-8918-75a86cba8305`。POST 返回 HTTP 201，Request ID：`a676a5fc-5065-4d49-828b-f9e56329c41c`；`organization_id` 与目标组织一致，`created_by` 与 Owner User ID 一致，初始描述为 `JA01 Owner positive update baseline`，状态为 `active`。
- 对该专用项目仅更新 `description` 为 `JA01 Owner positive update verified`；PATCH 返回 HTTP 200，Request ID：`bbfcbe1b-f153-48e3-98cc-c911a17472b9`。随后 GET 返回 HTTP 200，描述及 `updated_at=2026-12-29T17:36:01.362125Z` 与 PATCH 响应一致；GET Request ID：`3984c63a-cb6c-4b06-9ca1-018e1675c54f`。
- PostgreSQL 容器通过 `docker exec` 执行 Runtime 账号 `gametest_e2e` 的只读事务查询，数据库中的项目 ID、组织、名称、Key、描述、状态、创建者、创建时间、更新时间均与 API 响应一致；`updated_at=2026-12-29 17:36:01.362125+00`，`deleted_at=NULL`。事务以 `ROLLBACK` 结束。最初的 `docker compose exec` 因 `APP_MIGRATION_DATABASE_URL` 缺失而未执行查询；后续直接 `docker exec` 只读复核成功，未修改环境配置。

**子项结论：** `JA01-Owner-Project-Update-Positive` PASS。Owner 的项目创建与项目更新已通过真实后端 API 正向验证，更新值经重新 GET 和 PostgreSQL Runtime 只读复核确认持久化。该结论仅覆盖本次专用项目和 description 字段，不代表完整页面交互矩阵或 AI 配置写入 Gate 已通过。


### 7.10 五角色真实浏览器导航与页面交互验收

**验收日期：** 2026-12-30  
**环境：** 本地 E2E；前端 http://localhost:5173；组织 GameTest AI（ID 8e7fe89e-3b79-4f13-afff-e8162c151da1）。  
**验收方式：** 用户在本机浏览器逐角色登录并完成页面导航与页面交互检查；本节记录用户明确确认的验收结果，不将其扩展为未执行的 API、CI、Staging 或 Production 证据。

#### 7.10.1 五角色结果

| 角色 | 浏览器导航与页面交互 | 结果 |
|---|---|---|
| 原始 Owner | 完成全部页面验收 | PASS |
| Admin | 完成全部页面验收 | PASS |
| Test Lead | 完成全部页面验收 | PASS |
| Tester | 完成全部页面验收 | PASS |
| Viewer | 完成全部页面验收 | PASS |

**汇总结论：** 五角色真实浏览器导航与页面交互验收 5/5 PASS。角色切换按逐账号方式完成；不并行登录。

#### 7.10.2 页面与权限观察

- Admin：用户确认全部页面验收通过。
- Test Lead：用户确认全部页面验收通过。与 Admin 相比，用户未观察到明显的页面外观差异；这不推翻此前已验证的后端权限集合差异（Admin 31 项、Test Lead 26 项）。当前 AI 配置写入 Gate 关闭，因此不能用写入按钮不可用来判断两角色 RBAC 相同。
- Tester：用户确认全部页面验收通过；左侧导航未显示 AI 配置中心入口。该表现符合前端按当前组织权限 ai_config.read 控制该导航入口的实现。
- Viewer：用户确认全部页面验收通过。
- 原始 Owner：用户确认全部页面验收通过。

#### 7.10.3 Gate 与验收边界

以下 AI 配置写入 Gate 在本轮验收期间保持关闭，未执行 Provider、Model 或 Prompt 配置创建、编辑、启用、停用或版本追加：

- AI_CONFIGURATION_AUDIT_WRITES_ENABLED
- AI_CONFIGURATION_AUDIT_PROVIDER_WRITES_ENABLED
- AI_CONFIGURATION_AUDIT_MODEL_WRITES_ENABLED
- AI_CONFIGURATION_AUDIT_PROMPT_WRITES_ENABLED

因此，本轮 PASS 表示五角色浏览器导航与用户实际检查的页面交互符合预期；不代表 AI 配置写入能力已开放或写入流程已验收。Admin 与 Test Lead 未观察到明显 UI 差异，也不代表两者权限集合相同。Tester 未显示 AI 配置中心入口是已观察到的 RBAC 导航差异。

#### 7.10.4 JA-01 当前状态

| 子项 | 状态 | 说明 |
|---|---|---|
| 五角色登录身份、组织与权限集合核验 | PASS | 见第 7.2 节及此前记录 |
| 五角色项目更新 API 权限矩阵 | PASS | Owner / Admin / Test Lead 正向；Tester / Viewer 负向资源隐藏语义 |
| 五角色真实浏览器导航与页面交互 | PASS（5/5） | 本节记录 |
| Tester 的 AI 配置中心导航入口 | PASS | 未显示入口，符合 ai_config.read 控制逻辑 |
| AI 配置写入 Gate | 保持关闭 | 未进行配置写入验收 |
| Membership 暂停场景 | 未验证 | 保留为后续独立验收项 |

**JA-01 阶段性结论：** 五角色项目更新 API 权限矩阵和五角色真实浏览器导航 / 页面交互验收均已通过。Membership 暂停场景仍未验证；AI 配置写入 Gate 未开放。因此本结论不将 JA-01 扩大表述为所有边界场景均已完成。
