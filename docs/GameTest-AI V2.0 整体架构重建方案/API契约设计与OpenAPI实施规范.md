# GameTest-AI V2.0 API 契约设计与 OpenAPI 实施规范

- 项目：GameTest-AI V2.0
- 适用分支：`release/v2.0.0`
- 文档状态：**API 契约第一版工作稿（待逐域复核，不代表阶段 0 已验收）**
- 目标技术：FastAPI + Pydantic v2 + OpenAPI
- 依据：总体架构重建方案、核心业务规则冻结与 ER 关系模型、0001～0008 数据库领域设计、阶段 0 架构冻结审查清单及已完成的 ACC-P0/ACC-P1 设计修复

> 本文只定义 API 边界和候选契约，不改变已冻结业务规则。表中路径为建议的 REST 路径基线；具体字段、枚举、分页方式和少量路径命名仍需逐域对照最终字段字典及服务事务规则复核。本文不表示 API、FastAPI 路由、Pydantic Schema 或自动化测试已经实现。

---

## 1. 目标与契约原则

### 1.1 目标

建立唯一、可版本化、可由 FastAPI 自动生成并经 CI 校验的 OpenAPI 契约，作为 React 前端、后端 API、异步 Worker 和外部集成之间的接口依据。

### 1.2 不可违反的架构边界

1. React 只能通过公开 API 访问业务数据，不得直连 PostgreSQL、Redis、Celery 或对象存储内部管理接口。
2. API 层负责身份认证、组织上下文解析、权限检查、请求校验和响应序列化；业务规则及事务由 Service 层执行；Repository 负责数据访问。
3. 所有组织级资源都必须在服务端验证当前用户的有效 Membership、组织作用域及资源归属。不得信任请求体中的 `organization_id` 作为授权依据。
4. API 不得绕过业务服务直接写表；跨组织资源引用必须拒绝，不能通过更换 URL 中的 UUID 绕过。
5. AI 长任务通过服务端 Task/Attempt 体系异步执行；浏览器断开不得取消任务。
6. 历史版本、审核记录、校验记录和审计记录按追加式规则保留；更新主体当前指针不等于覆盖历史事实。
7. 公开契约中的字段和状态必须来自冻结业务规则及数据库设计，不得把数据库内部字段不加筛选地直接暴露。
8. 所有拒绝性业务规则必须在后端强制执行，前端禁用按钮仅是体验优化。

## 2. API 基础约定

### 2.1 版本与路径

- API 前缀建议：`/api/v1`。
- 路径使用小写 kebab-case；资源名使用复数名词。
- 使用标准 HTTP 方法表达读取、创建、局部更新和删除/归档动作。
- 不在 URL 中暴露数据库表名、Repository 名或内部 Worker 队列名。
- 破坏性契约变更应升级主版本；向响应新增可选字段、增加错误码等兼容性变更不升级主版本。
- OpenAPI 文档建议在开发环境提供交互文档；生产环境是否公开 Swagger UI 由部署安全配置决定，但版本化 OpenAPI JSON 必须可在构建产物中生成。

### 2.2 数据格式

- 请求和响应主体使用 JSON，编码 UTF-8。
- UUID 使用标准字符串格式。
- 时间统一使用 RFC 3339 / ISO 8601，带时区偏移；服务端持久化统一 UTC。
- 金额、Token 数量等数值字段按对应领域的精度和类型定义，不得以浮点数表达精确金额。
- 大文本和结构化 AI 结果应明确区分纯文本与 JSON 对象。
- 响应不得返回密码哈希、Session Token Hash、一次性 Token Hash、AI Provider 密钥、对象存储长期凭证或内部异常堆栈。

### 2.3 组织上下文

- 登录态通过 HttpOnly Cookie 传递；Cookie 应配置 Secure、SameSite，并对状态变更请求实施 CSRF 防护。
- 当前组织通过明确的组织上下文选择确定。建议组织级请求使用 `X-Organization-Id` 请求头；该值只用于选择上下文，不构成授权证明。
- 每次请求均重新验证 Session 有效性、User 状态、Membership 状态和所需权限。
- 同一用户可加入多个组织；一个 Membership 只有一个主角色。
- 组织级业务资源查询必须同时施加组织范围条件，不能先按资源 ID 全局读取再仅在前端隐藏。
- 无效或不属于当前用户的组织上下文不得泄露组织是否存在等敏感信息。

### 2.4 认证与会话约束

- 第一版采用邮箱 + 密码认证。
- 密码使用 Argon2id 哈希；仅存储密码哈希。
- Session Cookie 携带不可预测随机 Token，数据库只存 Token Hash。
- Session 固定有效期 7 天，不使用独立 Refresh Token，不自动续期。
- 每次认证检查 Token Hash、撤销状态、数据库当前时间下的 expires_at，以及 User 当前状态必须为 active。
- User 被 suspended/deleted 时，同一事务撤销其全部未撤销 Session；恢复 active 不恢复旧 Session。
- Session 历史保留 90 天；每日清理最多 1000 条已撤销或已过期记录。
- 退出登录撤销当前 Session；“退出所有设备”撤销该用户全部有效 Session。
- 登录、注册、邮箱验证、密码重置等入口必须实施速率限制，并避免邮箱枚举。

### 2.5 请求追踪与并发控制

建议所有请求支持：
- `X-Request-Id`：请求追踪 ID；服务端未收到时生成。
- `Idempotency-Key`：仅用于契约标记为支持幂等的创建/命令请求。
- `If-Match` 或显式版本号：用于需要防止基于旧版本覆盖更新的资源修改；具体资源按域定义。

幂等要求：
1. 对创建 AI Task、需求分析 Job、测试点生成批次、测试用例生成批次、文件上传初始化等可能因网络重试重复提交的命令，必须定义幂等键范围、保留期限、请求体摘要及重复请求响应语义。
2. 同一幂等键、同一调用者/组织和相同请求体，返回首次请求对应的资源或结果，不重复创建业务实体。
3. 同一幂等键对应不同请求体，返回 `IDEMPOTENCY_KEY_REUSED`。
4. 不支持幂等的请求不得假装具备幂等保证；具体键存储方案和保留时长列为待决技术项。
5. 幂等机制不能替代数据库唯一约束、事务锁或业务状态校验。

---

## 3. 统一响应与错误契约

### 3.1 成功响应

单资源响应采用资源对象；集合响应采用统一分页包装。建议集合结构：

```json
{
  "data": [],
  "pagination": {
    "next_cursor": null,
    "has_more": false
  },
  "request_id": "uuid"
}
```

创建资源返回 HTTP 201；异步任务/Job 成功受理返回 HTTP 202，并返回资源标识、当前状态和查询地址。删除/撤销等无响应主体操作可返回 HTTP 204。

分页首版建议采用 cursor pagination，排序必须稳定且包含唯一键作为最终排序条件。每个集合端点需声明默认页大小、最大页大小、可排序字段和可过滤字段；具体数值在各域接口表中复核后冻结。

### 3.2 错误响应

统一错误结构：

```json
{
  "error": {
    "code": "BUSINESS_ERROR_CODE",
    "message": "面向调用方的简明说明",
    "details": {},
    "field_errors": [],
    "retryable": false
  },
  "request_id": "uuid"
}
```

- `code` 为稳定机器可读标识，不以 message 供程序判断。
- `message` 不包含堆栈、SQL、密钥、内部路径或其他租户数据。
- `details` 只返回完成业务处理所需的最小信息。
- `field_errors` 用于字段级校验错误，包含字段路径、规则和简明说明。
- `retryable` 仅表示调用方是否可在不改变请求语义的情况下重试；不得将所有 5xx 一律标为可重试。

### 3.3 HTTP 状态码基线

| HTTP | 使用场景 |
|---|---|
| 400 | 请求格式错误、非法参数组合、幂等键复用冲突等明确客户端错误 |
| 401 | 未认证、Session 无效/过期/撤销 |
| 403 | 已认证但无执行该操作的权限 |
| 404 | 资源不存在，或为防止跨组织枚举而对无权资源统一隐藏 |
| 409 | 当前资源状态不允许该操作、版本冲突、唯一性冲突、业务门禁拒绝 |
| 413 | 上传内容超过限制 |
| 415 | 不支持的媒体类型 |
| 422 | 请求结构或字段语义校验失败 |
| 429 | 触发速率限制 |
| 500 | 未预期服务端错误 |
| 502/503/504 | 上游依赖不可用、服务暂不可用或网关超时 |

### 3.4 已冻结/应保留的业务错误码

| 错误码 | 触发条件 | 建议 HTTP |
|---|---|---:|
| `DUPLICATE_TEST_POINT_IN_BATCH` | 同一测试点主体在一个测试用例批次中重复选择，即使选择不同历史版本 | 409 |
| `SOURCE_BATCH_OBSOLETE` | 将 obsolete 测试点批次用作新任务来源 | 409 |
| `TEST_POINT_VERSION_RELEASE_BLOCKED` | 指定测试点历史版本不满足发布门禁 | 409 |
| `REVIEW_POLICY_NOT_CONFIGURED` | 项目审核策略未配置，无法安全判断发布资格 | 409 |
| `IDEMPOTENCY_KEY_REUSED` | 相同幂等键被用于不同请求体 | 409 |

错误码清单必须与 Service 层常量、OpenAPI response schema 和自动化测试保持一致。新增错误码应在本表登记，不得只返回自由文本。

---

## 4. 资源与端点目录（第一版候选）

> 下表是接口盘点和路由基线，不代表每条端点的字段 Schema 已全部冻结。组织级端点均须执行组织上下文、Membership、资源归属和权限检查。所有列表端点须定义过滤、排序、分页和字段投影。

### 4.1 认证与用户

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| POST | `/auth/register` | 注册用户；邮箱规范化与唯一性由后端保证 |
| POST | `/auth/email-verification/consume` | 消费一次性邮箱验证 Token |
| POST | `/auth/login` | 邮箱密码登录并设置 Session Cookie |
| POST | `/auth/logout` | 撤销当前 Session |
| POST | `/auth/logout-all` | 撤销当前用户全部有效 Session |
| POST | `/auth/password-reset-requests` | 发起密码重置；响应不得泄露邮箱是否存在 |
| POST | `/auth/password-reset-consumptions` | 一次性消费密码重置 Token 并更新密码 |
| GET | `/auth/me` | 获取当前用户与登录态信息 |
| PATCH | `/users/me` | 修改允许自助修改的个人资料；不可修改受控身份状态 |

邮箱验证邮件的发送/重发端点、个人头像文件关联流程需与邮件服务和文件领域进一步核对。

### 4.2 组织、成员、角色与邀请

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| POST | `/organizations` | 创建组织及初始 Owner Membership，必须事务一致 |
| GET | `/organizations` | 获取当前用户所属组织 |
| GET | `/organizations/{organization_id}` | 读取组织信息 |
| PATCH | `/organizations/{organization_id}` | 修改允许编辑的组织资料 |
| GET | `/organizations/{organization_id}/members` | 成员列表 |
| PATCH | `/organizations/{organization_id}/members/{membership_id}` | 修改成员角色/状态；每个 Membership 仅一个角色 |
| DELETE | `/organizations/{organization_id}/members/{membership_id}` | 移除成员；最后一个有效 Owner 保护必须事务执行 |
| GET | `/organizations/{organization_id}/roles` | 获取该组织可分配角色 |
| GET | `/organizations/{organization_id}/permissions` | 获取权限目录/有效权限视图 |
| POST | `/organizations/{organization_id}/invitations` | 创建邀请；默认有效期 7 天 |
| POST | `/organizations/{organization_id}/invitations/{invitation_id}/resend` | 重发邀请；新建记录/Token，旧 pending 邀请撤销 |
| POST | `/organizations/{organization_id}/invitations/{invitation_id}/accept` | 目标邮箱账号接受邀请；邀请与 Membership 更新同事务 |
| POST | `/organizations/{organization_id}/invitations/{invitation_id}/revoke` | 撤销 pending 邀请 |

用户停用/删除、Membership 变更和邀请处理必须遵守 0001 身份领域中的 Owner 锁、邀请锁、Session 撤销及事务顺序。不得在 API 层实现一套简化逻辑绕开这些约束。

### 4.3 项目与审核策略

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| GET/POST | `/organizations/{organization_id}/projects` | 项目列表 / 创建 |
| GET/PATCH | `/organizations/{organization_id}/projects/{project_id}` | 项目详情 / 更新 |
| POST | `/organizations/{organization_id}/projects/{project_id}/archive` | 项目归档；归档行为与删除区分 |
| GET | `/organizations/{organization_id}/projects/{project_id}/review-policy` | 读取测试点审核策略 |
| PUT | `/organizations/{organization_id}/projects/{project_id}/review-policy` | 显式配置三个审核策略字段；必须整体配置，禁止部分 NULL |

审核策略包括 `require_ai_review`、`require_reviewer_confirmation`、`require_manual_review`。旧项目三个字段均 NULL 时必须 fail-closed；未配置不得默认为免审。

### 4.4 需求文档、版本、分析与问题确认

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| GET/POST | `/organizations/{organization_id}/projects/{project_id}/requirements` | 需求文档列表 / 创建 |
| GET | `/requirements/{requirement_id}` | 需求文档主体及当前版本信息 |
| POST | `/requirements/{requirement_id}/versions` | 上传新版本；版本分配、版本记录与当前版本指针同事务 |
| GET | `/requirements/{requirement_id}/versions` | 历史版本列表 |
| GET | `/requirement-versions/{version_id}` | 读取指定历史版本 |
| POST | `/requirements/{requirement_id}/analysis-jobs` | 创建独立 Requirement Analysis Job 和首个 AI Task |
| GET | `/analysis-jobs/{job_id}` | 查询 Job 状态与关联结果 |
| POST | `/analysis-jobs/{job_id}/cancel` | 取消 Job；与 Task/Attempt 状态边界一致 |
| GET | `/requirements/{requirement_id}/analyses` | 查询分析历史 |
| GET | `/requirement-analyses/{analysis_id}` | 查询分析结果与问题集合 |
| GET | `/requirement-analyses/{analysis_id}/open-questions` | 获取该分析的问题 |
| POST | `/open-questions/{question_id}/revisions` | 追加问题确认/修改 revision，不覆盖历史 |
| GET | `/open-questions/{question_id}/revisions` | 查询确认历史 |

业务规则：
- Analysis 必须绑定具体需求文档版本。
- 最新成功完成的分析自动成为当前有效分析；失败、取消、未完成的分析不得切换当前指针。
- 新文档版本自动成为当前版本，不提供手动回退历史版本为当前版本。
- 只有当前有效 Analysis 中所有问题最新 revision 均为 `confirmed`，才允许测试点生成；`pending`、`rejected`、`deferred`、`needs_more_information` 均阻断。
- 重新分析产生新的 Analysis 和问题标识；旧确认历史不得继承到新分析。
- Job、Task、Attempt 是不同层级，技术重试创建新 Attempt，不创建新的业务 Job。

### 4.5 AI Task 与 Attempt

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| GET | `/organizations/{organization_id}/ai-tasks` | 当前组织任务列表 |
| GET | `/ai-tasks/{task_id}` | Task 详情 |
| GET | `/ai-tasks/{task_id}/attempts` | Attempt 历史 |
| POST | `/ai-tasks/{task_id}/cancel` | 请求取消任务 |
| POST | `/ai-tasks/{task_id}/retry` | 受控重试；新建 Attempt，沿用 Task |
| GET | `/ai-tasks/{task_id}/events` | SSE 任务事件流，支持断线恢复 |

用户主动重新生成不是 Task 技术重试：主动重新生成创建新的业务 Task，并写入来源追溯关系；技术重试沿用原 Task 并新增 Attempt。API 必须区分两种操作，不得将“retry”接口复用为“regenerate”。

SSE 契约至少定义事件 ID、事件类型、事件数据 Schema、心跳、断线重连、Last-Event-ID 恢复窗口、终态事件和权限复验。SSE 只推送调用者当前有权访问的组织任务事件。

### 4.6 测试点与审核

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| GET/POST | `/organizations/{organization_id}/projects/{project_id}/test-point-batches` | 批次列表 / 创建生成批次；创建前执行问题门禁与来源校验 |
| GET | `/test-point-batches/{batch_id}` | 批次详情 |
| POST | `/test-point-batches/{batch_id}/regenerations` | 用户主动重新生成；新 Task 并记录来源链 |
| GET | `/test-points` | 按项目/批次/状态查询测试点主体 |
| GET | `/test-points/{test_point_id}` | 主体详情；展示状态通过 current_history_id 指向的版本状态 |
| GET | `/test-points/{test_point_id}/histories` | 历史版本列表 |
| GET | `/test-point-histories/{history_id}` | 指定历史版本详情 |
| PATCH | `/test-points/{test_point_id}` | 人工编辑并追加历史版本；不得原地覆盖历史 |
| POST | `/test-point-histories/{history_id}/validations` | 请求指定版本校验；自动触发与人工重验语义需区分 |
| GET | `/test-point-histories/{history_id}/validations` | 查询校验尝试与结果 |
| POST | `/test-point-histories/{history_id}/ai-reviews` | 按项目策略执行 AI Reviewer |
| GET | `/test-point-histories/{history_id}/ai-reviews` | 查询 AI Reviewer 历史 |
| POST | `/test-point-histories/{history_id}/reviewer-confirmation-rounds` | 创建确认轮次并固定 Reviewer 集合 |
| POST | `/reviewer-confirmation-rounds/{round_id}/confirmations` | Reviewer 提交本轮确认 |
| POST | `/test-point-histories/{history_id}/manual-reviews` | 追加人工审核记录 |
| POST | `/test-point-histories/{history_id}/release` | 对指定历史版本执行发布门禁 |

测试点状态汇总必须按历史版本独立保存；主体展示当前版本状态，不得把多个版本的状态混为一体。Validator、AI Reviewer、Reviewer 多人确认、人工审核是独立维度。发布资格针对明确的 `test_point_history_id` 实时计算；Validator 永远必需，项目策略标记为必需的审核环节必须通过。策略未配置时 fail-closed。拒绝原因和判断快照写入审计日志。

确认轮次创建时固定 Reviewer 集合；全员 approved 才通过，任意 rejected 则不通过，仍有 pending 则待确认；空 Reviewer 集合不得通过。改变 Reviewer 集合必须新建轮次。AI Reviewer 原始 decision 不得被多人确认结果覆盖。

### 4.7 测试用例与审核

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| GET/POST | `/organizations/{organization_id}/projects/{project_id}/test-case-batches` | 批次列表 / 创建用例生成批次 |
| GET | `/test-case-batches/{batch_id}` | 批次详情 |
| POST | `/test-case-batches/{batch_id}/regenerations` | 主动重新生成并保存来源追溯 |
| GET | `/test-case-batches/{batch_id}/candidates` | 候选用例列表 |
| GET | `/test-case-candidates/{candidate_id}` | 候选主体详情 |
| GET | `/test-case-candidates/{candidate_id}/versions` | 用例版本历史 |
| GET | `/test-case-versions/{version_id}` | 指定版本详情 |
| PATCH | `/test-case-candidates/{candidate_id}` | 人工编辑，追加新版本 |
| POST | `/test-case-versions/{version_id}/validations` | 对指定版本执行 Python Validator |
| POST | `/test-case-versions/{version_id}/ai-reviews` | 对指定版本执行 AI Reviewer |
| POST | `/test-case-versions/{version_id}/manual-reviews` | 对指定版本追加人工审核 |
| POST | `/test-case-versions/{version_id}/reviewer-confirmation-rounds` | 创建多人确认轮次 |
| POST | `/reviewer-confirmation-rounds/{round_id}/confirmations` | 提交 Reviewer 确认 |
| GET | `/test-case-batches/{batch_id}/export` | 按冻结规则导出；默认仅导出人工审核通过候选 |

测试用例批次允许部分成功结果保留；批次状态与候选状态分开。质量和人工审核记录必须绑定具体版本。新版本不得继承旧版本的 Validator、AI Reviewer 或人工审核通过结果。测试用例批量审核沿用逐条独立处理、允许部分成功的旧系统业务语义；不得套用测试点批量审核的事务策略。导出筛选规则必须由后端执行。

### 4.8 文件与附件

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| POST | `/files/upload-sessions` | 初始化上传并返回短时上传凭据/上传目标 |
| POST | `/files/upload-sessions/{upload_id}/complete` | 完成上传、核验对象并登记元数据 |
| GET | `/files/{file_id}` | 获取文件元数据与授权下载信息 |
| POST | `/files/{file_id}/restore` | 在物理删除截止时间前恢复待删除文件 |
| DELETE | `/files/{file_id}` | 发起逻辑删除并进入 pending_delete |
| POST | `/files/{file_id}/attachments` | 创建业务附件关联 |
| DELETE | `/files/{file_id}/attachments/{attachment_id}` | 解除附件关联 |

文件删除默认延迟 7 天并支持配置。进入 pending_delete 时快照保存删除延迟秒数和物理删除截止时间；配置变更不追溯修改既有截止时间。截止前且物理对象未进入 deleting/deleted 才允许恢复。pending_delete 状态禁止新建附件关联。物理副本清理由后台 Worker 执行，客户端 API 不直接触发对象存储物理删除。文件关联、任务引用、恢复和删除必须遵守文件行锁协议。

上传协议（直传/代理上传、分片、最大文件大小、允许 MIME、校验和、下载链接有效期）需在文件服务设计中进一步冻结。

### 4.9 Prompt、Provider、审计与用量

| 方法 | 路径 | 用途 / 约束 |
|---|---|---|
| GET | `/prompt-templates` | 按权限列出可用 Prompt 模板 |
| GET | `/prompt-templates/{template_id}/versions` | 模板版本历史 |
| POST | `/prompt-templates/{template_id}/versions` | 创建新 Prompt 版本 |
| GET | `/ai-providers` | 查询当前组织可用 Provider 配置（敏感字段脱敏） |
| POST/PATCH | `/ai-providers`、`/ai-providers/{provider_id}` | 管理 Provider 配置；密钥只写入不回显 |
| GET | `/ai-usage` | 按组织/项目/时间范围查询 AI 使用量 |
| GET | `/audit-logs` | 按权限查询操作审计记录 |

Provider 的平台级与组织级覆盖边界仍需以最终业务决策为准；不得仅凭此目录开放平台管理 API。Prompt Snapshot 与 Task/Attempt 的精确引用基数应以 0007/0003 最终设计为准。

---

## 5. 权限契约

### 5.1 授权流程

每个组织级请求必须按以下顺序完成：
1. 验证 Session 与 User 状态。
2. 解析组织上下文。
3. 验证 Membership 存在且为 active。
4. 加载 Membership 唯一主角色对应的有效权限。
5. 验证目标资源属于该组织/项目。
6. 验证具体操作权限。
7. 调用业务服务执行状态与事务规则。

资源不存在与跨组织无权访问，默认采用一致的 404 策略，避免资源枚举；如安全审计需要区分，内部日志可记录真实原因，但响应不得泄露。

### 5.2 权限编码基线

总体架构已有的权限编码示例包括：

- `project.read`、`project.create`、`project.update`、`project.delete`
- `requirement.read`、`requirement.create`、`requirement.update`
- `test_point.read`、`test_point.generate`、`test_point.update`
- `test_case.read`、`test_case.generate`、`test_case.approve`、`test_case.export`

0001 规定权限目录还需包含 scope（organization/platform），角色与权限的作用域组合必须由受控写入逻辑或数据库约束保证。最终权限目录、角色映射和每个端点的 required permission 必须由一份机器可读矩阵维护；本清单仅是已出现的权限编码，不声称穷尽最终权限目录。

### 5.3 必须独立保护的操作

- 成员邀请、角色调整、移除成员、Owner 转移/降级。
- 项目审核策略配置。
- 需求版本上传、分析启动和问题确认。
- 测试点生成、编辑、审核、多人确认和发布。
- 测试用例生成、编辑、审核和导出。
- 文件上传、下载、恢复、逻辑删除和附件关联。
- Provider 密钥写入与配置变更。
- Prompt 版本创建/启用。
- 审计日志与 AI 使用量查询。

---

## 6. 异步任务与 SSE 契约

### 6.1 异步请求

长耗时操作（需求分析、测试点生成、测试用例生成、Validator/Reviewer 执行等）应由 API 创建业务 Job/Task 并返回 HTTP 202。响应至少包含：
- 业务资源 ID（如 analysis_job_id / batch_id）；
- task_id；
- 初始状态；
- 查询资源 URL；
- 事件流 URL（适用时）。

业务 Job、AI Task 和 Attempt 的状态不得混用。重试创建新的 Attempt；主动重新生成创建新的 Task/业务批次并写入来源追溯。

### 6.2 SSE 事件

SSE 至少定义以下事件类别（最终 event name 与 payload schema 待实现前冻结）：
- `task.queued`
- `task.started`
- `task.progress`
- `task.retrying`
- `task.completed`
- `task.failed`
- `task.canceled`

每个事件具有稳定递增或可排序的 event ID、发生时间、task_id、事件类型和类型化 data。客户端通过 `Last-Event-ID` 请求断线续传；服务端必须定义可恢复时间窗口、窗口外行为和终态任务重新订阅行为。SSE 建立和每次重连都必须重新验证权限。进度事件不能成为唯一任务状态来源，客户端应可通过 GET Task/Job 查询权威状态。

---

## 7. 审计、日志与敏感数据

- 所有改变业务状态的 API 必须产生必要的操作审计记录，包含操作者、组织、对象、版本、操作类型、结果、时间和关联 Request ID。
- 发布门禁拒绝必须记录本次使用的项目审核策略快照、目标版本状态快照和拒绝原因。
- 审计日志不得记录密码、Cookie、Session Token、一次性 Token、AI API Key、对象存储凭证或完整敏感文件内容。
- API 错误日志记录 Request ID、内部异常类型和必要上下文；客户端只收到统一错误结构。
- 对 AI 输出、Prompt 和上传文件内容应按数据敏感级别控制日志与审计摘要，避免不必要复制。

---

## 8. OpenAPI 与 Schema 维护规范

1. 每个路由必须声明 operationId、summary、tag、request schema、response schema、成功状态码、所有已知错误响应、认证要求和 required permission。
2. Pydantic v2 请求模型默认拒绝未声明字段（除非该接口明确允许扩展字段）；响应模型使用显式字段白名单，禁止直接序列化 ORM 实体。
3. 同一业务概念复用统一 Schema；创建、更新、列表项和详情响应可拆分，不得为了复用而暴露内部字段。
4. 枚举必须从冻结业务状态字典生成或与之自动校验，不能在前端、后端、数据库各维护互相漂移的副本。
5. OpenAPI 变更必须进入代码审查；CI 对比基线，阻断未标记的破坏性变更。
6. 前端 TypeScript 类型应从 OpenAPI 生成，禁止长期手工维护与服务端不一致的重复接口类型。
7. 每个端点必须有至少一项 API 集成测试；权限、组织隔离、业务门禁、幂等和并发关键路径需有专门测试。
8. 生产环境不得返回调试堆栈；Schema 示例不得使用真实个人信息、真实 Token 或生产密钥。

---

## 9. 第一版待冻结事项与审查缺口

以下事项尚不能仅凭现有文档判定为最终契约，必须在阶段 0 API 验收前逐项关闭：

| 编号 | 待冻结事项 | 需要的依据/决策 |
|---|---|---|
| API-01 | 完整资源字段、必填性、可写/只读字段和响应投影 | 0001～0008 最终字段字典及领域 Schema |
| API-02 | 最终分页规范、默认/最大页大小、排序与过滤白名单 | 各列表页面与查询场景 |
| API-03 | 每个端点的权限编码与角色矩阵 | 0001 权限种子、角色映射和产品授权边界 |
| API-04 | 组织上下文最终采用 Header 还是路径层级，以及跨组织 404/403 统一策略 | 前后端路由与安全设计复核 |
| API-05 | 幂等键存储模型、作用域、有效期、并发请求语义 | Task/Job/Batch/Upload 创建流程 |
| API-06 | SSE event schema、事件 ID、断线恢复窗口、终态订阅语义 | Redis/事件持久化与任务可靠性设计 |
| API-07 | 文件上传协议、分片/大小限制、MIME 白名单、校验和及下载授权 | 0006 文件存储设计与对象存储部署基线 |
| API-08 | 需求分析、测试点、测试用例各生成/重试/取消 API 的 Job/Task/Batch 对应关系 | 0002～0005 领域关系与状态机 |
| API-09 | 测试点与测试用例的完整审核接口差异及 Reviewer 身份校验 | 0004/0005 DDL 与审核业务规则 |
| API-10 | Provider 平台级/组织级配置读写边界 | Provider 业务规则与 0007/0008 设计 |
| API-11 | 资源软删除、归档、恢复和物理删除的公开接口范围 | 各领域生命周期规则 |
| API-12 | 邮件重发、速率限制、验证码与账户枚举防护的具体策略 | 认证服务与部署安全基线 |

---

## 10. 第一版 API 契约验收清单

- [ ] 核心资源目录覆盖身份组织、项目、需求、分析 Job、问题确认、AI Task/Attempt、测试点、测试用例、文件、Prompt、Provider、审计与用量。
- [ ] 所有端点的请求/响应 Pydantic Schema 已定义并进入 OpenAPI。
- [ ] 所有端点声明认证方式、组织上下文和 required permission。
- [ ] 错误码与 HTTP 状态码映射统一，业务错误码可机器识别。
- [ ] 需求问题门禁、obsolete 来源门禁、批次选点唯一性、版本状态、发布门禁、文件删除期限等冻结规则均有对应 API 行为。
- [ ] 创建任务、批次、上传等关键命令具备明确幂等语义。
- [ ] SSE 支持事件类型、权限校验和断线恢复。
- [ ] OpenAPI 生成、兼容性检查、TypeScript 类型生成纳入 CI。
- [ ] API 集成测试覆盖成功、校验失败、权限拒绝、跨组织访问、业务门禁、幂等、并发和异常恢复。
- [ ] 对照最终数据库字段字典、ER、DDL 和迁移方案完成逐域一致性复核。

**当前结论：** 本文补齐了 API 资源目录、通用协议和已冻结业务门禁的接口落点，作为 API 契约第一版工作稿。由于 API-01～API-12 尚待逐项复核，且尚无 Pydantic Schema/OpenAPI 实际生成与测试证据，阶段 0 的“API 契约第一版完成”暂不能标记为通过。
