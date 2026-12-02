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
| 400 | 请求格式错误、非法参数组合等明确客户端错误 |
| 401 | 未认证、Session 无效/过期/撤销 |
| 403 | 已认证但无执行该操作的权限 |
| 404 | 资源不存在，或为防止跨组织枚举而对无权资源统一隐藏 |
| 409 | 当前资源状态不允许该操作、版本冲突、唯一性冲突、业务门禁拒绝、幂等键与请求体冲突 |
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


---

## 11. API-01 逐域字段核对：0001 身份认证与组织领域

**核对状态：第一轮完成（候选 Schema 已定义；字段字典与 DDL 漂移待修复）**

### 11.1 字段来源与映射原则

本节依据 0001 DDL、AUTH-02～AUTH-06 已确认补充规则及身份领域字段字典进行核对。

- 数据库物理字段以最终冻结的 0001 DDL 为准；API 使用独立 DTO，不直接暴露数据库列名。
- 本轮发现字段字典与 0001 DDL 存在差异，详见 11.9。差异未解决前，不得据字段字典生成 ORM 或迁移。
- 下文 JSON 中的 UUID、时间、枚举为契约类型示意；密码策略、邮箱规范化算法、slug 规则及字段长度应由服务端统一校验。
- 所有响应 Schema 均为字段白名单。未列出的数据库字段默认不向客户端暴露。

### 11.2 注册、登录和当前用户

#### POST /api/v1/auth/register

请求：

```json
{
  "email": "person@example.com",
  "password": "user-supplied-secret",
  "display_name": "Example User"
}
```

字段规则：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---:|---|
| email | string | 是 | 原始邮箱；服务端规范化并保存规范化值 |
| password | string | 是 | 仅用于注册请求；服务端执行密码策略并以 Argon2id 哈希 |
| display_name | string/null | 否 | DDL 允许为空；长度上限 100；不允许客户端设置账户状态 |

成功返回 HTTP 201：

```json
{
  "id": "uuid",
  "email": "person@example.com",
  "display_name": "Example User",
  "status": "pending",
  "email_verified_at": null,
  "created_at": "2026-12-02T10:00:00Z"
}
```

响应不得包含 password、password_hash、email_normalized、Session 或验证 Token。注册后账户状态由服务端初始化为 pending；邮箱验证完成后由服务端更新为 active。邮箱已存在时的响应需兼顾注册体验与邮箱枚举防护，具体统一响应策略列入安全实施项。

#### POST /api/v1/auth/login

请求：

```json
{
  "email": "person@example.com",
  "password": "user-supplied-secret"
}
```

成功返回 HTTP 200，并通过 Set-Cookie 写入 Session Cookie。JSON 响应：

```json
{
  "user": {
    "id": "uuid",
    "email": "person@example.com",
    "display_name": "Example User",
    "status": "active",
    "email_verified_at": "2026-12-02T10:00:00Z"
  },
  "session": {
    "expires_at": "2026-12-09T10:00:00Z"
  }
}
```

- 原始 Session Token 只出现在 HttpOnly Cookie，不得出现在 JSON、URL、日志或错误信息。
- expires_at 固定为创建时刻加 7 天；不自动续期，不设置 Refresh Token。
- 只有 User status 为 active 才能成功建立会话。
- 每次后续认证都验证 Token Hash、revoked_at、expires_at 和 User 当前状态。
- last_used_at 的刷新按已冻结规则执行：认证成功且距离上次更新时间超过 5 分钟时才以条件 UPDATE 刷新；该字段不参与会话有效性判断。

#### GET /api/v1/auth/me

返回当前认证用户的公开资料，以及当前 Session 的 expires_at。不得返回 Session ID、Token Hash、IP 地址、User Agent 或内部会话记录。

#### PATCH /api/v1/users/me

请求只允许以下可编辑字段：

```json
{
  "display_name": "Updated Name",
  "avatar_file_id": "uuid"
}
```

- display_name 可为空，长度不超过 100。
- avatar_file_id 可空；非空时服务端必须验证文件归属、可用状态和当前用户关联权限。该字段的 FK 及最终可用性需与 0006 文件领域复核。
- email、email_normalized、password_hash、status、email_verified_at、last_login_at、deleted_at、id、created_at 均不得通过此接口修改。
- 邮箱变更如未来开放，必须采用独立的重新验证流程，不能复用普通资料 PATCH。

### 11.3 邮箱验证与密码重置

#### POST /api/v1/auth/email-verification/consume

请求：

```json
{
  "token": "one-time-verification-token"
}
```

成功时服务端在同一事务内验证 Token Hash、确认未过期且未消费、设置 consumed_at，并更新 User.email_verified_at 和账户状态。Token 原文不得持久化或在响应中回显。重复消费、过期和无效 Token 返回统一业务错误，不泄露 Token 是否曾属于哪个用户。

#### POST /api/v1/auth/password-reset-requests

请求：

```json
{
  "email": "person@example.com"
}
```

对外采用不泄露账户是否存在的统一受理响应。发送频率、同账户并发请求策略和 Token 有效期需在安全基线中冻结。

#### POST /api/v1/auth/password-reset-consumptions

请求：

```json
{
  "token": "one-time-reset-token",
  "new_password": "new-user-supplied-secret"
}
```

服务端验证并一次性消费 Token、更新 Argon2id 密码哈希。密码重置后撤销该用户全部仍有效 Session；具体事务与锁顺序必须在认证服务设计中明确。响应不得包含新密码或哈希。

### 11.4 组织资源

#### POST /api/v1/organizations

请求：

```json
{
  "name": "Example Organization",
  "slug": "example-org",
  "description": "Organization description"
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---:|---|
| name | string | 是 | 长度不超过 150 |
| slug | string | 是 | 长度不超过 100；全平台唯一，冲突返回 409 |
| description | string/null | 否 | DDL 支持的组织描述 |

组织创建必须与初始 Owner Membership 建立处于同一事务。初始 Owner 由服务端根据当前用户创建，不允许请求体指定 owner_user_id、初始 membership status 或任意 role_id。

响应返回组织公开字段及当前用户的初始 Membership 摘要：

```json
{
  "id": "uuid",
  "name": "Example Organization",
  "slug": "example-org",
  "description": "Organization description",
  "status": "active",
  "created_at": "2026-12-02T10:00:00Z",
  "current_membership": {
    "id": "uuid",
    "role": {
      "code": "owner",
      "name": "Owner"
    },
    "status": "active",
    "joined_at": "2026-12-02T10:00:00Z"
  }
}
```

组织响应不得暴露内部角色权限映射或其他成员的个人敏感信息。

#### GET /api/v1/organizations

仅返回当前用户 Membership 为 active、且 User 当前有效的组织。每项可包含组织 id/name/slug/status 和当前用户 membership 摘要。不得把用户属于其他组织的成员信息混入结果。

#### GET/PATCH /api/v1/organizations/{organization_id}

GET 返回 name、slug、description、status、created_at、updated_at、archived_at。PATCH 仅允许修改 name、slug、description；不允许通过普通资料更新改变 status、archived_at 或删除状态。归档必须走独立授权服务和明确操作，不在本轮擅自开放组织归档端点。

### 11.5 Membership 与成员管理

#### GET /api/v1/organizations/{organization_id}/members

列表项建议结构：

```json
{
  "id": "membership-uuid",
  "user": {
    "id": "user-uuid",
    "email": "member@example.com",
    "display_name": "Member"
  },
  "role": {
    "id": "role-uuid",
    "code": "tester",
    "name": "Tester"
  },
  "status": "active",
  "joined_at": "2026-12-02T10:00:00Z"
}
```

只返回该组织的 Membership；不返回 password_hash、email_normalized、Session、Token、IP 地址或 User Agent。

#### PATCH /api/v1/organizations/{organization_id}/members/{membership_id}

请求只接受允许的成员管理字段，例如：

```json
{
  "role_id": "role-uuid",
  "status": "suspended"
}
```

- role_id 必须属于当前组织可分配的角色集合；不得把任意平台管理角色分配给组织成员。
- status 仅允许受控 Membership 状态 active、suspended、removed；是否允许通过 PATCH 直接设置 removed，建议统一由 DELETE 语义处理，避免双重操作入口。最终契约应固定为 PATCH 仅允许 active/suspended，移除走 DELETE。
- Owner 有效性必须按 AUTH-02～AUTH-06 事务规则校验。有效 Owner 同时要求 Membership active、User active 且角色为 Owner。
- 影响 Owner 有效性的操作必须先锁定所有相关 Organization 行（多组织按主键升序），再通过下一条独立 SQL 重新统计有效 Owner；不得把锁和统计合并为同一 SQL。
- User 停用/删除跨越多个组织时，必须一次性锁定并检查所有相关组织；任一组织将失去最后一个有效 Owner 时，拒绝整个操作。

#### DELETE /api/v1/organizations/{organization_id}/members/{membership_id}

语义为将 Membership 置为 removed，不执行物理删除。若目标是最后一个有效 Owner，返回 409。已 removed 的 Membership 不重复执行状态转换；具体重复请求响应在统一幂等策略中确定。

### 11.6 角色与权限读取

#### GET /api/v1/organizations/{organization_id}/roles

返回当前组织可分配的角色摘要：

```json
{
  "data": [
    {
      "id": "uuid",
      "code": "tester",
      "name": "Tester",
      "description": null,
      "is_system": true
    }
  ]
}
```

- 平台预置业务角色包括 Owner、Admin、Test Lead、Tester、Viewer；它们只分配 organization scope 权限。
- 平台角色与组织自定义角色必须区分。组织级角色不得被用于平台权限授权。
- 第一版 Membership 只有一个主角色；不支持一个成员在同一组织中叠加多个角色。
- 当前契约只定义角色读取；组织自定义角色创建、修改、删除端点不在本轮开放范围，需先确认产品授权边界。

#### GET /api/v1/organizations/{organization_id}/permissions

仅返回当前组织角色体系可使用的组织级权限摘要，字段为 code、name、description、module、scope。不得向普通组织成员暴露平台管理权限目录的可操作信息。实际可见范围由调用者权限决定。

### 11.7 邀请生命周期

#### POST /api/v1/organizations/{organization_id}/invitations

请求：

```json
{
  "email": "invitee@example.com",
  "role_id": "role-uuid"
}
```

- email 必填；服务端规范化为 invited_email_normalized。
- role_id 必须是该组织允许分配的角色，不能通过请求指定组织 ID、邀请人 ID、状态或 token_hash。
- 邀请默认有效期 7 天，expires_at 由数据库时间生成；客户端不得指定或延长有效期。
- 同一组织同一 invited_email_normalized 同时最多存在一条 pending 邀请。
- 创建邀请必须先取得 (organization_id, invited_email_normalized) 对应的事务级 Advisory Lock，再执行邀请行相关操作。
- 原始邀请 Token 仅通过受控邮件发送流程传递；API JSON 不返回 token 或 token_hash。

响应 HTTP 201：

```json
{
  "id": "uuid",
  "invited_email": "invitee@example.com",
  "role": {
    "id": "role-uuid",
    "code": "tester",
    "name": "Tester"
  },
  "status": "pending",
  "expires_at": "2026-12-09T10:00:00Z",
  "created_at": "2026-12-02T10:00:00Z"
}
```

#### POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/resend

请求不允许客户端提交新的 token、expires_at、status 或 invited_by_user_id。服务端创建新邀请记录和新 Token，并将旧 pending 邀请置为 revoked；新邀请默认有效期 7 天。响应返回新 invitation id 和 expires_at。操作必须使用与创建/接受/撤销/过期处理相同的邀请对象锁协议。

#### POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/accept

请求：

```json
{
  "token": "one-time-invitation-token"
}
```

- 必须要求已登录用户；当前 User.email_normalized 必须与邀请 invited_email_normalized 一致。
- 仅 pending 且数据库时间下尚未过期的邀请可以接受。
- 取得邀请对象锁和邀请行锁后，重新检查 expires_at；不能依赖请求到达时或邮件发送时的有效性判断。
- 接受流程按邀请对象锁 → 邀请行锁 → Membership 行锁的顺序执行。
- 同一事务内完成邀请状态 accepted、accepted_at 和 Membership 创建/恢复。
- 不存在 Membership 时创建 active；active 时拒绝；removed 时恢复原记录、保留 joined_at 并采用邀请的新 role_id；suspended 时拒绝自动恢复。
- 成功响应返回邀请状态和 Membership 摘要，不返回 Token。

#### POST /api/v1/organizations/{organization_id}/invitations/{invitation_id}/revoke

仅允许撤销 pending 邀请；设置 status=revoked、revoked_at。accepted/revoked/expired 为终态，不允许反向转换。过期 pending 转为 expired 时，必须在取得相同邀请对象锁和邀请行锁后，使用数据库时间确认 expires_at <= clock_timestamp()。

#### 邀请读取

建议提供组织内邀请列表及单条详情读取端点，返回 invited_email、role 摘要、status、expires_at、accepted_at、revoked_at、created_at；不得返回 token_hash。是否提供按邮箱过滤及邀请撤销者字段，待权限矩阵确认。

### 11.8 认证与组织领域响应字段白名单

| 资源 | 允许响应字段 | 明确禁止响应 |
|---|---|---|
| User | id、email、display_name、status（仅适当场景）、email_verified_at、created_at、updated_at | password_hash、email_normalized、deleted_at（普通用户视图）、Token、内部去标识化字段 |
| Organization | id、name、slug、description、status、created_at、updated_at、archived_at（按权限） | 内部迁移标记、未授权成员信息 |
| Membership | id、user 摘要、role 摘要、status、joined_at、created_at | User 凭据、Session 信息、跨组织角色信息 |
| Role | id、code、name、description、is_system（按权限） | 内部权限映射写入字段、不可分配的 platform admin 权限 |
| Permission | code、name、description、module、scope（经授权过滤） | 平台级敏感管理权限的非授权详情 |
| Invitation | id、invited_email、role 摘要、status、expires_at、accepted_at、revoked_at、created_at | token_hash、原始 Token |
| Session | expires_at（当前会话视图） | id（普通用户视图）、token_hash、原始 Token、ip_address、user_agent |

### 11.9 0001 字段字典与 DDL 差异清单

本轮确认以下差异必须在数据库字段字典修订时处理，不得在 API/ORM 层自行猜测：

| 对象 | 当前 0001 DDL | 字段字典差异 | API 处理 |
|---|---|---|---|
| users 邮箱规范化字段 | email_normalized | normalized_email | API 统一使用 email；映射列名待字段字典与 DDL 统一 |
| users.display_name | 可 NULL | 标记 NOT NULL | API 允许省略/为空，直至业务决策另行冻结 |
| organizations | 含 description、archived_at；status 为 active/suspended/archived | 字段字典未完整反映 description/archived_at，且仍出现 deleted_at | API 按 DDL 公开 description、status、archived_at；归档不是普通删除 |
| roles | code VARCHAR(50)，name、description、organization_id、is_system、created_at | 字段字典包含 updated_at，code 长度 80，且部分默认值/可空性不同 | API 返回公开角色摘要；ORM 以最终 DDL 为准 |
| permissions | code、name、description、module、scope；UNIQUE(scope, code) | 字段字典使用 resource/action 且 UNIQUE(code) | API 暂采用 DDL 的 module/scope 概念；权限唯一性按 scope+code |
| memberships.joined_at | NOT NULL，默认 NOW() | 字段字典标记 NULL | API 响应保证有时间值；恢复 removed Membership 保留原 joined_at |
| role_permissions | 复合主键 (role_id, permission_id)，无独立 id | 字段字典描述独立 id 与 UNIQUE | API 不暴露关联表实体；ORM 必须按最终 DDL 复核 |
| user_sessions.last_used_at | NOT NULL，默认 NOW() | 字段字典标记 NULL | API 不暴露该字段；服务端按认证规则更新 |
| organization_invitations 邮箱字段 | invited_email、invited_email_normalized | email、normalized_email | API 使用 invited_email；数据库映射必须与 DDL 统一 |
| organization_invitations | 默认 7 天；状态含 pending/accepted/revoked/expired；部分唯一索引约束 pending 邮箱 | 字段字典仍列旧待确认项及不同字段名 | API 依照已冻结邀请规则执行，不保留旧待确认描述 |

此外，permissions 的 scope、roles 的组织/平台范围组合必须由受控写入逻辑或数据库约束强制校验；不能只依赖 API 前端传入值。

### 11.10 本领域验收结论

- [x] 用户注册/登录/当前用户/邮箱验证/密码重置的请求与响应字段边界已定义。
- [x] Session 原始 Token 与 Token Hash 的禁止暴露规则已定义。
- [x] 组织创建、读取、更新和初始 Owner 事务边界已定义。
- [x] Membership 单角色、Owner 保护和组织隔离要求已落入契约。
- [x] 角色与权限读取边界已定义。
- [x] 邀请创建、重发、接受、撤销、过期的字段与事务规则已定义。
- [x] 0001 DDL 与字段字典字段差异已登记。
- [ ] 0001 字段字典与 DDL 差异完成统一并回读验收。
- [ ] 权限编码完整目录及端点级 required permission 矩阵完成。
- [ ] 注册/认证/邀请/重置的速率限制、Cookie/CSRF 和邮件投递细节进入安全基线。
- [ ] 对应 Pydantic v2 Schema、OpenAPI 生成文件和 API 集成测试完成。

**结论：** API-01 的 0001 身份与组织领域字段边界第一轮核对完成；属于设计文档层面的候选契约，不代表字段字典、DDL、后端代码或自动化测试已完成。下一域为 0002 项目与需求。


---

## 12. API-01 逐域字段核对：0002 项目与需求领域

**核对范围：** `0002_project_requirement` DDL、全库字段字典第一部分（0001～0002）、核心业务规则冻结文档及本契约第 4.3、4.4 节候选端点。

**本轮结论：** 0002 的业务边界与主要事务规则可以形成 API DTO 基线；字段字典仍有多处明显旧版字段漂移，因此本节是以当前 0002 DDL 为依据的候选 API 契约，不代表 ORM、Pydantic Schema 或迁移已经完成。不得以旧字段字典反向改变 DDL 业务含义。

### 12.1 资源关系与不可越界原则

- Project 属于一个 Organization；所有读取、修改和关联均以已认证用户的组织 Membership 与权限为前置条件。
- Requirement Document 属于一个 Project；Document 主体与不可覆盖的 Document Version 分离。
- Requirement Analysis Job 固定绑定一个 Project、Document 和 Document Version；Job 是完整业务流程，不是 AI Task，也不是 Attempt。
- 一个 Job 可以关联一个或多个 AI Task；Job 与首个 Task 及其关联必须同一事务创建。技术重试沿用原 Job/Task 并新增 Attempt；用户主动重新分析创建新 Job。
- 一个 Job 最多产生一条最终 Requirement Analysis；正常新建 Analysis 必须绑定 Job。仅无法可靠恢复旧 Job 归属的历史迁移记录允许 `job_id=null` 且 `is_legacy_import=true`。
- Analysis 固定绑定一个 Document Version；后续上传新版本不改变既有 Job/Analysis 的输入版本。
- 问题确认记录属于具体 Analysis，并以 `question_key` 标识问题；同一问题的每次确认或修改均追加 revision，不覆盖历史。
- API 使用稳定业务 DTO，不直接序列化 ORM 对象或数据库行；所有资源 ID、关联关系和查询均须校验组织/项目归属。

### 12.2 Project 与审核策略

#### POST /api/v1/organizations/{organization_id}/projects

请求字段白名单：

```json
{
  "name": "支付平台改造",
  "code": "PAYMENT-V2",
  "description": "项目描述"
}
```

- `name`、`code` 必填；`description` 可空。
- `status`、三个审核策略字段、`created_by`、`updated_by`、时间字段均由服务端控制，不接受客户端赋值。
- 创建者必须是当前组织内有权创建项目的有效成员。
- 项目编码在同一组织内唯一；冲突返回 HTTP 409，建议错误码 `PROJECT_CODE_ALREADY_EXISTS`。
- 创建成功返回 `id`、`organization_id`、`name`、`code`、`description`、`status`、审核策略配置状态（未配置时三个字段均为 null）、`created_at`、`updated_at`。

#### GET /api/v1/organizations/{organization_id}/projects 与 GET /api/v1/organizations/{organization_id}/projects/{project_id}

- 列表和详情响应使用相同的 Project DTO；列表必须分页并限定组织作用域。
- Project DTO 字段：`id`、`organization_id`、`name`、`code`、`description`、`status`、`review_policy`（三个策略字段或 null）、`created_at`、`updated_at`、`archived_at`。
- 不返回 `created_by`、`updated_by` 的内部数据库字段名；如界面需要操作者信息，应通过独立用户摘要 DTO 提供。

#### PATCH /api/v1/organizations/{organization_id}/projects/{project_id}

- 仅允许修改 `name`、`code`、`description`。
- 不允许通过通用 Project PATCH 修改 `status`、`archived_at` 或三个审核策略字段。
- 项目归档使用既有归档端点；归档不是删除。
- 任何客户端提交的只读字段均按统一请求校验规则拒绝，不得静默写入。

#### GET/PUT /api/v1/organizations/{organization_id}/projects/{project_id}/review-policy

读取响应：

```json
{
  "require_ai_review": null,
  "require_reviewer_confirmation": null,
  "require_manual_review": null,
  "configured": false
}
```

PUT 请求：

```json
{
  "require_ai_review": true,
  "require_reviewer_confirmation": true,
  "require_manual_review": false
}
```

- PUT 必须一次提交三个非空 Boolean；不接受部分字段、null 或隐式默认值。
- 三个字段全 null 表示尚未配置；全非 null 表示已配置。旧项目迁移后为全 null，必须由有权限的项目管理员显式配置。
- 未配置时测试点版本发布门禁 fail-closed；本策略仅定义测试点发布审核要求，不得误用为需求问题确认或测试用例审核策略。
- 策略更新须校验项目管理权限、并发版本/更新冲突，并写入现有审计日志。建议错误码：`REVIEW_POLICY_NOT_CONFIGURED`（读取/发布门禁上下文）、`INVALID_REVIEW_POLICY`（部分配置或类型错误）。

### 12.3 Requirement Document 主体

#### POST /api/v1/organizations/{organization_id}/projects/{project_id}/requirements

请求字段白名单：

```json
{
  "title": "支付退款需求",
  "description": "需求文档说明",
  "document_type": "requirement"
}
```

- `title` 必填；`description` 可空；`document_type` 允许 `requirement`、`feature_specification`、`technical_specification`、`other`。
- `status`、`current_version_id`、`current_analysis_id`、`analysis_completion_sequence`、操作者和时间字段均为服务端只读字段。
- 创建成功时尚无版本和分析：两个 current 指针为 null，完成序号为 0。

#### GET /api/v1/organizations/{organization_id}/projects/{project_id}/requirements 与 GET /api/v1/requirements/{requirement_id}

Document DTO 白名单：

- `id`、`organization_id`、`project_id`、`title`、`description`、`document_type`、`status`。
- `current_version`：当前版本摘要（`id`、`version_number`、`original_filename`、`file_type`、`created_at`），不存在时为 null。
- `current_analysis`：当前有效 Analysis 摘要（`id`、`document_version_id`、`status`、`completed_at`、`completion_sequence`），不存在时为 null。
- `created_at`、`updated_at`、`archived_at`。
- 不向客户端暴露内部 `current_version_id`、`current_analysis_id`、`analysis_completion_sequence` 作为可写字段；如 DTO 为客户端提供这些 ID，也只能作为只读关联标识。

#### PATCH /api/v1/requirements/{requirement_id}

- 仅允许修改 `title`、`description`、`document_type`。
- 不允许修改 `project_id`、`organization_id`、`status`、current 指针、完成序号、创建者或时间字段。
- 归档走单独归档端点；归档文档不得上传新版本或创建新分析。

### 12.4 Requirement Document Version

#### POST /api/v1/requirements/{requirement_id}/versions

- 使用文件上传协议提交文件及可选 `change_summary`；文件上传鉴权、大小/MIME 限制和对象存储流程依 API-07 与 0006 文件领域契约。
- 客户端不得提交 `version_number`、`source_file_id`、`file_hash`、`parsed_content`、`parsed_content_hash`、`page_count`、`char_count`、`created_by` 或 `created_at`。
- 文件接收、格式校验和内容解析成功后，服务端锁定 Document 主体，计算下一个版本号，创建不可变版本，并在同一数据库事务更新 `current_version_id`。
- 失败或事务回滚不得留下半成品版本或提前切换当前指针；对象存储已写入但数据库事务失败时执行补偿清理或登记孤立对象。
- 成功响应返回 Version DTO：`id`、`organization_id`、`document_id`、`version_number`、`source_file_id`（仅授权场景）、`original_filename`、`file_type`、`file_hash`、`parsed_content_hash`、`page_count`、`char_count`、`change_summary`、`created_at`。解析正文是否返回由独立读取权限和内容大小策略控制，不在列表响应中默认返回。
- 新版本自动成为当前版本；不提供将历史版本回退为当前版本的 API。

#### GET /api/v1/requirements/{requirement_id}/versions、GET /api/v1/requirement-versions/{version_id}

- 返回只读 Version DTO；历史版本内容不可通过 PATCH/PUT 覆盖。
- 下载原文件必须经过文件模块授权，不直接暴露对象存储内部路径或永久签名地址。

### 12.5 Requirement Analysis Job

#### POST /api/v1/requirements/{requirement_id}/analysis-jobs

请求仅接受必要的业务触发信息，例如：

```json
{
  "trigger_metadata": {
    "reason": "用户主动重新分析"
  }
}
```

- 文档版本由服务端从当前 Document 的 `current_version_id` 读取并固定；客户端不得指定任意历史版本绕过当前版本规则。若产品未来需要对历史版本重新分析，必须另设明确授权的操作契约，不在本轮默认开放。
- `trigger_source`、`requested_by`、Job/Task 状态、错误字段、时间字段均由服务端控制。用户触发时 `trigger_source=user` 且 `requested_by` 为当前用户。
- 创建 Job、首个 AI Task 及关联必须同一业务事务完成；创建失败整体回滚。Job 不等于 Task，Task 不等于 Attempt。
- 新建一次完整分析请求创建新 Job；技术重试不创建新 Job 或新 Task，只创建新的 Attempt。
- 成功响应建议 HTTP 202，返回 `job` 摘要和首个 `task` 摘要，并提供 `status_url`；不得把 Job 返回为已成功或伪造完成结果。
- 同一幂等键和同一请求体返回原业务请求结果；同一幂等键对应不同请求体返回 HTTP 409、`IDEMPOTENCY_KEY_REUSED`。

#### GET /api/v1/analysis-jobs/{job_id} 与 POST /api/v1/analysis-jobs/{job_id}/cancel

Job DTO：`id`、`organization_id`、`project_id`、`document_id`、`document_version_id`、`status`、`trigger_source`、`requested_by`（按权限映射为用户摘要）、`error_code`、脱敏后的 `error_message`、`started_at`、`completed_at`、`failed_at`、`canceled_at`、`created_at`、`updated_at`。

- 查询返回 Job 当前状态、关联 Task 摘要和最终 Analysis 摘要（若已产生）；不将 Task/Attempt 状态合并伪装成 Job 状态。
- 取消仅对允许取消的非终态 Job 生效；Job 进入终态后不可重新打开。取消流程与关联 Task 的取消协调由服务端执行，保留已发生的 Attempt/事件历史。
- Job 级内部错误和 Worker 异常必须脱敏；不返回密钥、Prompt 内部机密或原始 Provider 响应。

### 12.6 Requirement Analysis

#### GET /api/v1/requirements/{requirement_id}/analyses 与 GET /api/v1/requirement-analyses/{analysis_id}

Analysis DTO：

- `id`、`organization_id`、`project_id`、`document_id`、`document_version_id`、`job_id`（历史迁移记录可为空）。
- `status`、`analysis_number`、`is_legacy_import`（仅管理/迁移审计场景公开）、`analysis_summary`、`analysis_result`（按内容读取权限）、`model_name`、`prompt_version_id`、`error_message`（脱敏）、`started_at`、`completed_at`、`completion_sequence`、`created_at`、`updated_at`。
- 正常新建 Analysis 必须有 Job；不得将中间 Attempt 输出作为最终 Analysis 返回。
- Analysis 的状态及其最终结果由服务端任务完成事务写入，客户端不得创建或 PATCH Analysis 结果、状态、完成序号或当前指针。

#### 当前有效 Analysis 指针规则

- `requirement_documents.current_analysis_id` 是唯一当前有效 Analysis 指针，与 `current_version_id` 相互独立。
- 只有 Job 的全部必需 Task 成功且最终 Analysis 与全部问题记录已持久化，才能在成功完成事务中递增 `analysis_completion_sequence`、写入 Analysis `completion_sequence`、将 Job/Analysis 标记 succeeded 并更新当前指针。
- 完成事务先锁定 Document 主体行；上述变更同事务提交。并发成功完成以完成事务取得的单调递增序号为准。
- 失败、取消、未完成或结果未持久化的分析不得改变当前指针。上传新文档版本只改变 `current_version_id`，不清空 `current_analysis_id`。
- 不提供客户端设置、清空或回退 `current_analysis_id` 的接口。

### 12.7 Open Questions 与追加式确认

建议将第 4.4 节的候选路径明确为 Analysis 范围内的稳定问题键，避免使用无法证明稳定性的 `question_id`：

- `GET /api/v1/requirement-analyses/{analysis_id}/open-questions`
- `GET /api/v1/requirement-analyses/{analysis_id}/open-questions/{question_key}/revisions`
- `POST /api/v1/requirement-analyses/{analysis_id}/open-questions/{question_key}/revisions`

问题 DTO 字段：`question_key`、`question_content`、`question_category`、`latest_resolution_status`、`latest_revision_number`、`resolution_content`、`resolution_note`、`resolved_by`（用户摘要）、`resolved_at`。问题集合必须来自指定 Analysis 的 `analysis_result.open_questions[]` 与问题记录的严格映射，不得跨 Analysis 复用 key。

POST revision 请求白名单：

```json
{
  "resolution_status": "confirmed",
  "resolution_content": "确认退款成功后原支付单不可再次退款",
  "resolution_note": "已与产品负责人确认"
}
```

- 允许状态：`confirmed`、`rejected`、`deferred`、`needs_more_information`；客户端不得创建新的 `pending` revision。初始 pending 记录由分析完成事务创建。
- `revision_number`、`question_key`、`requirement_analysis_id`、`organization_id`、`project_id`、`resolved_by`、`resolved_at`、`created_at` 均由服务端确定。
- 同一问题并发确认/修改时必须锁定问题逻辑键或采用等效并发控制，在事务中读取当前最大 revision 并追加下一 revision；唯一约束作为最终并发防线。
- Revision 记录不可 PATCH/DELETE；纠正结论必须再追加一条 revision。
- 返回新 revision 和更新后的问题摘要。不存在、跨组织或不属于指定 Analysis 的 key 按统一资源隐藏策略处理。

### 12.8 测试点生成资格门禁（与 API-01 领域 DTO 的连接）

创建测试点生成 Job/Task 的端点虽属于后续 0003/0004 契约，本领域必须提供以下不可绕过的前置约束：

1. 后端从 Document 读取当前有效 `current_analysis_id`，不得信任客户端任意指定旧 Analysis。
2. 必须确认当前有效 Analysis 存在、属于该 Document/Project/Organization，且状态为 succeeded。
3. 对该 Analysis 的 `open_questions[]` 与问题记录 `question_key` 集合做双向一致性检查；缺少记录、额外记录、重复 key、没有有效最新 revision 均按数据完整性错误 fail-closed。
4. 对每个 key 只读取最大 `revision_number` 的最新记录；只有状态为 `confirmed` 才算已解决。任意 `pending`、`rejected`、`deferred` 或 `needs_more_information` 均阻断生成。
5. 门禁检查、生成批次/Job、首个 Task、关联及 Outbox（如适用）必须处于同一一致性事务或具备等价的防竞态机制；不能只在前端禁用按钮。
6. 失败响应应包含稳定错误码及可安全展示的问题摘要，不泄露其他组织数据。建议错误码：`REQUIREMENT_ANALYSIS_NOT_READY`、`OPEN_QUESTIONS_UNRESOLVED`、`OPEN_QUESTIONS_INTEGRITY_ERROR`。

### 12.9 0002 字段字典与 DDL 差异登记

以下按当前 0002 DDL 对照字段字典第一部分核对。标记为“待统一”的项目不得直接生成最终 ORM/Pydantic Schema；本轮不修改 DDL 或字段字典。

| 对象 | 当前 0002 DDL | 字段字典现状 | 处理结论 |
|---|---|---|---|
| projects.status | VARCHAR(20)，active/archived/suspended，默认 active | VARCHAR(30)，枚举与默认值待确认 | 类型长度、枚举和默认值需统一 |
| projects 创建/更新操作者 | created_by NOT NULL、updated_by NULL | created_by_user_id；缺 updated_by | 字段名及审计字段需统一 |
| projects 生命周期 | archived_at；无 deleted_at | deleted_at | 归档/删除语义冲突，字典需改为 archived_at |
| requirement_documents 描述与类型 | title、description、document_type（四值枚举） | source_type；缺 description/document_type | 字段模型需统一，不能将 source_type 直接映射为 document_type |
| requirement_documents 生命周期 | status active/archived；archived_at | status 待确认；deleted_at | 状态枚举与归档字段需统一 |
| requirement_documents 操作者 | created_by、updated_by | uploaded_by_user_id | 语义和字段名需统一 |
| requirement_documents 当前指针 | current_version_id、current_analysis_id、analysis_completion_sequence | 已有三字段，但字典需完整反映 DDL 约束 | 同步复合外键、单调序号及事务规则 |
| requirement_document_versions 归属 | organization_id、document_id；无 project_id | 字典包含 project_id | 删除字典中未由 DDL 定义的 project_id，复合归属由 Document 关系保证 |
| requirement_document_versions 文件关联 | source_file_id | file_id | 字段名统一，并补 0006 外键依赖 |
| requirement_document_versions 文件元数据 | original_filename VARCHAR(500)、file_type VARCHAR(50) | VARCHAR(255)、VARCHAR(100) | 长度按最终 DDL 统一 |
| requirement_document_versions 内容完整性 | parsed_content_hash、change_summary | 字典缺失 | 补字段定义及哈希语义 |
| requirement_document_versions 统计/操作者 | char_count INTEGER、created_by | char_count BIGINT、created_by_user_id | 类型和字段名统一 |
| requirement_analysis_jobs | 字段主体基本一致；DDL 含完整时间/错误字段和复合唯一外键 | 字典需核对字段长度、可空性、索引及全部复合约束 | 逐列回读后确认，不据摘要直接视为一致 |
| requirement_analyses 结果字段 | analysis_result JSONB、analysis_summary TEXT | result_json JSONB、result_text TEXT | 统一字段名及语义 |
| requirement_analyses 其他字段 | analysis_number、model_name、error_message、started_at、updated_at 等 | 字典缺少或字段名不同；status 待确认 | 补齐字段、状态枚举和可空性 |
| requirement_analyses 迁移/Job 约束 | job_id 可空仅限 is_legacy_import=true；正常新建必须关联 Job | 字典需完整反映 | 同步 CHECK、复合外键、每 Job 唯一最终 Analysis |
| requirement_question_resolutions | question_key、revision_number、状态枚举及内容字段 | 核心字段基本一致 | 继续核对全部 FK/唯一约束/索引；不得丢弃追加历史规则 |

### 12.10 本领域验收结论

- [x] Project、Document、Document Version、Analysis Job、Analysis、Question Resolution 的资源边界已按 0002 DDL 梳理。
- [x] Project 三项审核策略采用独立读写端点，整体配置，未配置 fail-closed。
- [x] Document 新版本自动成为当前版本；不提供历史版本回退接口。
- [x] Job、Task、Attempt 分层；新 Job 与首个 Task 同事务创建；技术重试只新增 Attempt。
- [x] Analysis 固定绑定 Document Version；只有成功完成事务可更新当前有效 Analysis 指针。
- [x] 问题使用 question_key 和追加式 revision；只有最新 revision confirmed 才算已解决。
- [x] 测试点生成门禁要求当前有效 Analysis、问题键集合完整一致及所有最新状态 confirmed。
- [x] 0002 DDL 与字段字典差异已逐项登记，未擅自修改业务基线。
- [ ] 0002 字段字典与 DDL 统一并回读验收。
- [ ] Project/Document/Version/Job/Analysis/Question 的完整权限矩阵和跨组织隐藏策略冻结。
- [ ] 幂等键、分页、文件上传协议、安全限制及 SSE 事件细节按 API-02～API-08 统一冻结。
- [ ] Pydantic v2 DTO、OpenAPI 生成文件、API 集成测试与并发测试尚未实施。

**结论：** API-01 / 0002 项目与需求领域第一轮字段核对完成（设计文档层面）。当前契约明确以 0002 DDL 为映射基准；字段字典漂移仍是 Schema 冻结阻断项。本结论不代表真实 API、DDL、ORM、迁移或自动化测试已经实现。下一领域为 0003 AI 平台与任务调度。


---

## 13. API-01 逐域字段核对：0003 AI 平台与任务调度领域

**核对范围：** `0003_ai_platform_tasks` DDL、全库字段字典第二部分（0003～0004）、核心业务规则冻结文档及本契约第 4、6、7 节候选端点。

**本轮结论：** Provider、Model Config、AI Task、Attempt、Event、Usage 六类资源的 API 边界已形成第一轮基线。当前字段字典与 DDL 存在多处实质漂移；此外，DDL 中 Attempt/Usage 跨实体归属约束、当前 Attempt 指针和 Worker 恢复机制仍有结构缺口。以下契约以当前 DDL 的实际字段为基础，同时将无法由现有 DDL 保证的约束明确列为冻结阻断项。

### 13.1 资源与生命周期边界

- Provider 和 Model Config 是配置资源；AI Task、Attempt、Event、Usage 是运行记录。配置修改不得覆盖运行历史。
- Provider 支持平台级（`organization_id=null`）和组织级（`organization_id` 非空）两种作用域。组织只能管理本组织配置；平台级配置仅由平台权限管理。组织级配置优先级及平台配置可见性必须由服务端策略确定，不能由客户端传入任意 Provider ID 绕过。
- Model Config 必须与 Provider 属于相同作用域；平台模型只能关联平台 Provider，组织模型只能关联同组织 Provider。
- 业务批次与 AI Task 不采用通用多态资源外键。需求分析使用 `requirement_analysis_job_id` 专用关联；测试点、测试用例批次使用各自领域的关联表。
- Job 是业务流程，Task 是可独立调度的 AI 工作项，Attempt 是单次技术执行，Usage 是一次真实模型调用的计量记录。四者不可合并。
- 普通技术重试：沿用原 Task/Job/业务批次，新增 Attempt；不得创建新 Task 或新业务批次。
- 用户主动重新生成：属于新的业务请求，按对应业务领域创建新批次和新 Task，并保存来源关系；不能把它伪装成原 Task 的技术重试。通用 Task API 不提供客户端直接创建任意 task_type 的能力。
- Task 状态由服务端状态机驱动，客户端不得 PATCH 状态、进度、Attempt 计数、结果或错误字段。
- Event 和 Usage 采用追加式记录。不得通过普通 API 修改或删除历史记录。

### 13.2 Provider 配置 API

建议端点：

- `GET /api/v1/ai/providers`
- `POST /api/v1/ai/providers`
- `GET /api/v1/ai/providers/{provider_id}`
- `PATCH /api/v1/ai/providers/{provider_id}`
- `POST /api/v1/ai/providers/{provider_id}/disable`
- `POST /api/v1/ai/providers/{provider_id}/enable`
- `POST /api/v1/ai/providers/{provider_id}/set-default`
- `POST /api/v1/ai/providers/{provider_id}/rotate-credential`

创建请求白名单：

```json
{
  "code": "openai-primary",
  "name": "OpenAI Primary",
  "provider_type": "openai",
  "base_url": "https://api.example.com/v1",
  "auth_type": "api_key",
  "api_key": "write-only-secret",
  "extra_config": {}
}
```

- `organization_id` 由路由上下文和权限决定；普通组织管理员不得通过请求体创建平台级 Provider。
- `api_key` 是仅写入字段，服务端加密后写入 DDL 的 `api_key_encrypted`；`api_key_encryption_key_id` 由服务端密钥管理机制维护。若使用外部 Secret，引用标识也不得被当作可读密钥返回。
- 响应 DTO 仅包含 `id`、`organization_id`、`code`、`name`、`provider_type`、`base_url`、`auth_type`、`status`、`is_default`、`extra_config`、`credential_configured`、`created_at`、`updated_at`。
- 禁止响应 `api_key_encrypted`、解密后的 API Key、加密密钥 ID、外部 Secret 内容及可复原凭据的信息。日志、异常、审计详情也不得记录明文密钥。
- PATCH 仅允许修改 `name`、`base_url`、`extra_config`；Provider 类型和作用域不允许原地改变。凭据更新必须走 rotate-credential，且新凭据只接收不回显。
- 同一作用域 `code` 唯一；同一作用域最多一个默认 Provider。设置默认值必须在事务内原子更新，避免并发产生多个默认值。
- 禁用 Provider 后禁止新任务选择它；已创建 Task、Attempt、Usage 的历史引用保持可追溯。不得级联删除历史记录。
- 组织级调用方只能看到本组织 Provider；平台 Provider 是否可见仅返回可供当前组织使用的非敏感摘要，不能暴露平台凭据或内部扩展配置。
- 建议错误码：`AI_PROVIDER_CODE_ALREADY_EXISTS`、`AI_PROVIDER_NOT_AVAILABLE`、`AI_PROVIDER_CREDENTIAL_INVALID`、`AI_PROVIDER_DEFAULT_CONFLICT`。

### 13.3 Model Config API

建议端点：

- `GET /api/v1/ai/providers/{provider_id}/models`
- `POST /api/v1/ai/providers/{provider_id}/models`
- `GET /api/v1/ai/model-configs/{model_config_id}`
- `PATCH /api/v1/ai/model-configs/{model_config_id}`
- `POST /api/v1/ai/model-configs/{model_config_id}/disable`
- `POST /api/v1/ai/model-configs/{model_config_id}/enable`

创建请求白名单（以 0003 DDL 为准）：

```json
{
  "model_code": "model-x",
  "display_name": "Model X",
  "model_family": "general",
  "context_window": 128000,
  "max_output_tokens": 8192,
  "temperature": 0.2,
  "top_p": 1.0,
  "input_price_per_million": 0.5,
  "output_price_per_million": 2.0,
  "price_currency": "USD",
  "supports_json_mode": true,
  "supports_streaming": true,
  "supports_vision": false,
  "extra_config": {}
}
```

- Provider 作用域由父级 Provider 确定，客户端不得提交或修改 `organization_id`、`provider_id`。
- 当前 DDL 字段：`model_code`、`display_name`、`model_family`、`context_window`、`max_output_tokens`、`temperature`、`top_p`、`input_price_per_million`、`output_price_per_million`、`price_currency`、`supports_json_mode`、`supports_streaming`、`supports_vision`、`status`、`extra_config`。
- `status`、创建/更新时间及作用域字段为服务端管理；创建时状态由服务端设为 active。
- 数值约束遵循 DDL：上下文窗口和最大输出 Token 为正整数；temperature 在 0～2；top_p 在 0～1；价格非负；价格使用十进制定点数，不使用浮点数存储。
- Model Config 响应可返回模型公开配置和价格，但不返回 Provider 凭据。任务创建后选用的模型配置必须固定，不能在 Attempt 执行过程中静默切换。
- 停用或 deprecated 模型不得被新 Task 选择；历史 Task/Attempt/Usage 仍保留原关联和快照。
- 价格或模型能力发生变化时，不得回写历史 Usage 成本；历史成本以 Usage 记录当时保存的金额和币种为准。
- 建议错误码：`AI_MODEL_CODE_ALREADY_EXISTS`、`AI_MODEL_CONFIG_NOT_AVAILABLE`、`AI_MODEL_CONFIG_INVALID`。

### 13.4 AI Task API

Task 的创建属于具体业务领域操作，不开放通用的 `POST /ai/tasks` 供客户端任意指定 `task_type`、组织或资源关联。业务端点通过服务端事务创建 Task，并写入对应业务批次关联及可靠投递记录。

建议通用读取/控制端点：

- `GET /api/v1/ai/tasks`：按当前组织分页查询；可按 `project_id`、`task_type`、`status`、`created_at` 范围过滤。
- `GET /api/v1/ai/tasks/{task_id}`：返回 Task DTO、当前可见的 Attempt 摘要及累计 Usage 汇总。
- `POST /api/v1/ai/tasks/{task_id}/cancel`：请求取消非终态 Task。
- `GET /api/v1/ai/tasks/{task_id}/events`：按事件序号分页读取历史事件。
- `GET /api/v1/ai/tasks/{task_id}/events/stream`：SSE 订阅事件。

Task DTO 字段白名单：

`id`、`organization_id`、`project_id`、`requirement_analysis_job_id`、`task_type`、`status`、`priority`、`requested_by`（用户摘要）、`provider`（非敏感摘要）、`model_config`（非敏感摘要）、`input_snapshot`（经授权且脱敏后）、`result_data`（成功且有读取权限时）、`error_code`、`error_message`（脱敏）、`total_attempts`、`max_attempts`、`progress`、`queued_at`、`started_at`、`completed_at`、`failed_at`、`cancel_requested_at`、`created_at`、`updated_at`。

- `input_snapshot` 和 `result_data` 可能包含业务敏感内容，必须执行项目权限和字段级脱敏；不得包含 API Key、密码、认证 Token 或 Provider Secret。
- `total_attempts` 是已实际创建 Attempt 的数量，只能由服务端在 Attempt 创建事务中递增；不能预先计数。
- `progress` 是服务端展示进度，不作为业务成功判断；只有 Task 状态和业务 Job 的正式完成规则决定完成。
- `idempotency_key` 用于创建时防重，不在普通 Task DTO 中返回。唯一范围为组织；同组织相同 key 重放相同业务请求返回既有 Task，若同 key 对应不同请求体/业务意图则 HTTP 409，错误码 `IDEMPOTENCY_KEY_REUSED`。
- 任务创建、业务关联、初始事件和 Outbox 投递记录必须原子提交。当前 0003 DDL 尚无 Outbox 表，见 13.9 阻断项；不得宣称已有可靠投递实现。
- 任务取消端点仅提交取消请求；对已发送到 Provider 的请求不承诺瞬时中止。Worker 观察取消信号后协调 Attempt/Task 状态。终态 Task 不得重新打开。
- 禁止客户端通过 PATCH 修改 `status`、`progress`、`total_attempts`、`result_data`、`error_code`、`error_message`、时间字段或关联 ID。
- 建议错误码：`AI_TASK_NOT_CANCELABLE`、`AI_TASK_ALREADY_TERMINAL`、`AI_TASK_NOT_FOUND`。

### 13.5 Attempt API

建议端点：

- `GET /api/v1/ai/tasks/{task_id}/attempts`
- `GET /api/v1/ai/attempts/{attempt_id}`

Attempt DTO 字段白名单：

`id`、`organization_id`、`task_id`、`attempt_number`、`status`、`worker_id`（仅运维权限）、`provider`（实际 Provider 摘要）、`model_config`（实际模型摘要）、`model_name_snapshot`、`provider_name_snapshot`、`request_snapshot`（脱敏且有权限时）、`response_snapshot`（脱敏且有权限时）、`error_code`、`error_message`（脱敏）、`started_at`、`completed_at`、`created_at`。

- Attempt 由调度/Worker 服务端创建，不提供客户端直接创建、重开、重用或修改终态的接口。
- Attempt Number 在锁定 Task 行的事务中分配，唯一约束 `UNIQUE (organization_id, task_id, attempt_number)` 作为最终防线；不得仅用无锁的 `MAX(attempt_number)+1`。
- 当前规则允许状态：pending、queued、running、succeeded、failed、canceled。只允许 DDL/状态机定义的合法迁移；终态不可重开。
- 一次 Attempt 失败但 Task 尚有重试次数时：Attempt 标记 failed，Task 回到 queued，并创建下一 Attempt；Job 保持 running。重试耗尽后 Task failed，由业务 Job 的必需 Task 规则决定 Job 失败。
- 自动重试沿用原 Task、Job、输入快照和 Prompt 执行上下文；每个新 Attempt 创建独立 Prompt Snapshot 行，复制首次 Attempt 根快照的 Prompt 版本、规范化输入和有效参数，并以 source_snapshot_id 指向根快照。新 Attempt 的请求/响应、状态、错误和 Usage 独立记录。
- `worker_id`、错误、请求/响应快照均按敏感运维数据保护；不得将 Provider 凭据或完整认证头写入快照。
- 当前 DDL 未定义 Attempt 超时、租约、心跳和自动恢复字段；不能仅凭 `worker_id` 推断 Worker 存活或任务可安全重领。

### 13.6 Event 与 SSE API

Event 是 Task 时间线的持久化事实，SSE 只是传输方式。

Event DTO 字段白名单：`id`、`organization_id`、`task_id`、`attempt_id`、`sequence_number`、`event_type`、`event_payload`（脱敏）、`created_at`。

- Event 只能由服务端追加，禁止客户端创建、修改或删除。
- 同一 Task 的 `sequence_number` 严格递增且唯一；并发分配必须锁定 Task 行、维护原子计数器或采用等价可靠机制，不能只读取 MAX 后加一。
- Event 的 `attempt_id` 非空时必须属于同一个 `task_id`；当前 DDL 的外键尚未充分表达该跨列归属约束，见 13.9。
- `GET .../events?after_sequence={n}` 按 sequence_number 升序返回游标之后的事件；支持 limit 和稳定分页。
- SSE 使用事件序号作为稳定事件 ID；客户端通过 `Last-Event-ID` 或等效游标断线续传。重连后先补齐游标之后的持久化事件，再继续实时推送，避免只依赖 Redis Pub/Sub 丢失事件。
- SSE 事件不能替代数据库事件记录；心跳包不计入业务 Event，除非明确作为独立事件持久化。
- `event_payload` 不得包含密钥、认证 Token、完整请求头、未授权业务正文或跨组织数据。

### 13.7 Usage API 与计费边界

建议端点：

- `GET /api/v1/ai/tasks/{task_id}/usage`
- `GET /api/v1/ai/attempts/{attempt_id}/usage`
- `GET /api/v1/ai/usage`（有组织用量管理权限时）

Usage DTO 字段白名单（按 0003 DDL）：

`id`、`organization_id`、`task_id`、`attempt_id`、`provider`（非敏感摘要）、`model_config`（非敏感摘要）、`provider_name_snapshot`、`model_name_snapshot`、`call_type`、`input_tokens`、`output_tokens`、`total_tokens`、`cached_input_tokens`、`reasoning_tokens`、`input_cost`、`output_cost`、`total_cost`、`currency`、`latency_ms`、`request_id`、`usage_source`、`created_at`。

- 每次真实模型调用产生一条 Usage；一个 Attempt 可有多条 Usage，不得对 `attempt_id` 建唯一约束。
- Token 数量必须为非负整数；成本使用 NUMERIC 十进制定点数且非负；延迟非负。
- `usage_source` 区分 provider、estimated、manual。Provider 未返回实际用量时，不得把估算数据伪装成 provider 实际数据。
- Task/Attempt 汇总费用由 Usage 记录聚合，Task 主表累计值不得作为唯一成本凭据。
- 费用币种必须随金额返回；跨币种汇总不得直接相加，必须按明确汇率和统计时点转换。
- Usage 为审计/计量记录，只能服务端追加；禁止客户端修改 Token、费用、Provider、模型或请求 ID。
- 当前 DDL 未保存明确的调用时价格快照字段；若业务要求可复核计费，应增加价格快照或独立价格版本关联，不能通过当前 Model Config 价格反算历史成本。

### 13.8 任务列表、权限和数据隔离

- 所有 Task、Attempt、Event、Usage 查询必须从当前用户的有效组织 Membership 和权限派生组织范围；不能只凭路径 ID 查询。
- Project 非空时同时验证 Project 与 Task 的组织归属；Job 非空时验证 Job 与 Task 的组织和项目归属。
- 组织级 Provider/Model 仅本组织授权人员可管理；平台级配置仅平台权限可写，组织用户只能使用被明确授权的可用配置。
- 任务详情中的 `input_snapshot`、`result_data`、Attempt 请求/响应、Event payload 和 Usage metadata（未来字段）均按敏感业务数据处理。
- 无权资源统一按项目安全策略返回 404 或权限错误，禁止泄露其他组织资源是否存在。
- Provider/Model 的管理权限、Task 查看权限、取消权限、Usage 账单权限应分别定义，不得用单一“AI 管理员”权限隐式覆盖所有操作。

### 13.9 0003 DDL 与字段字典差异及结构阻断登记

以下差异以当前 0003 DDL 为基准；本轮不修改 DDL 或字段字典。

| 对象 | 当前 0003 DDL | 字段字典现状 | 结论 |
|---|---|---|---|
| ai_providers 启用/状态 | `status` active/disabled/error；`is_default`；`auth_type` | `is_enabled`；无 status/auth_type/is_default 的完整映射 | 状态字段与配置语义冲突，必须统一 |
| ai_providers Secret | `api_key_encrypted`、`api_key_encryption_key_id` | `api_key_encrypted`、`secret_reference` | 外部 Secret 引用字段缺失于 DDL；需决定是否正式纳入并明确互斥/优先级 |
| ai_providers 扩展配置 | `extra_config` NOT NULL DEFAULT {} | `config_json` nullable | 字段名、可空性、默认值不一致 |
| ai_providers 软删除 | DDL 无 `deleted_at` | 字典有 `deleted_at` | 不得假设已支持软删除；需统一生命周期策略 |
| ai_model_configs 模型分类 | DDL `model_family` 可空 | 字典 `model_type` NOT NULL | 字段名、语义、可空性不一致 |
| ai_model_configs 能力字段 | DDL 分别为 supports_json_mode/streaming/vision | 字典为 capabilities_json | 结构不同，需决定标准化 Boolean 字段或 JSON 能力集合 |
| ai_model_configs 价格币种 | DDL `price_currency` NOT NULL DEFAULT USD | 字典 `currency` NOT NULL，默认待确认 | 字段名及默认值需统一 |
| ai_model_configs 额外配置 | DDL `extra_config` NOT NULL DEFAULT {} | 字典 `capabilities_json` nullable | 需区分能力与 Provider/模型扩展参数 |
| ai_tasks status | DDL VARCHAR(20)，默认 pending，六状态 | 字典 VARCHAR(30)，默认待确认 | 长度、默认值和状态机定义需统一 |
| ai_tasks priority | DDL SMALLINT DEFAULT 5 | 字典 SMALLINT DEFAULT 0 | 默认调度优先级不一致 |
| ai_tasks 幂等键 | DDL NOT NULL，UNIQUE(organization_id,idempotency_key) | 字典 nullable，唯一范围待确认 | 可空性及唯一范围冲突；以 DDL 为当前基线 |
| ai_tasks 发起人 | DDL `requested_by` | 字典 `requested_by_user_id` | 字段名需统一 |
| ai_tasks 输入摘要 | DDL 无 `input_hash` | 字典有 NOT NULL `input_hash` | DDL 缺失字段，是否纳入需明确 |
| ai_tasks Attempt 计数 | DDL `total_attempts` INTEGER DEFAULT 0 | 字典 `attempt_count` SMALLINT DEFAULT 0 | 字段名、类型、范围需统一 |
| ai_tasks 最大尝试次数 | DDL INTEGER DEFAULT 3 | 字典 SMALLINT，默认待确认 | 类型与默认值需统一 |
| ai_tasks 当前 Attempt | DDL 无 `current_attempt_id` | 字典有该字段及后续补 FK 说明 | DDL 缺失字段，且必须保证 Attempt 属于当前 Task |
| ai_tasks 进度与排队时间 | DDL 有 `progress`、`queued_at`、`cancel_requested_at` | 字典未完整反映 | 字典需补齐 DDL 字段 |
| ai_task_attempts 执行快照 | DDL 有 worker_id、provider/model 名称快照、request/response_snapshot | 字典另有 Prompt 版本/快照、duration_ms、result_json/result_text；缺 worker 与请求响应快照 | 字段职责和后续 0007 关系需统一 |
| ai_task_attempts 组织约束 | DDL 有 (organization_id, task_id) 复合 FK | 字典只列 task_id FK | 字典需补租户复合约束 |
| ai_task_attempts Provider/Model | DDL 使用单列 FK | 字典只列普通 FK，未强制模型与 Provider/组织作用域一致 | DDL 与字典均未充分保证实际配置匹配 |
| ai_task_events event_payload | DDL NOT NULL DEFAULT {} | 字典 nullable | 可空性冲突 |
| ai_task_events attempt 归属 | DDL 仅分别 FK (organization_id, task_id) 与 (organization_id, attempt_id) | 字典要求 attempt_id 必须属于同一 task | 缺少跨列复合约束 |
| ai_usage_records 模型快照 | DDL provider/model name snapshot | 字典 model_code_snapshot NOT NULL | 快照字段名和必填要求不同 |
| ai_usage_records Token 字段 | DDL cached_input_tokens、reasoning_tokens 均 NOT NULL DEFAULT 0 | 字典 cached_input_tokens nullable，缺 reasoning_tokens | 可空性和字段缺失 |
| ai_usage_records 费用结构 | DDL input_cost/output_cost/total_cost | 字典单一 cost_amount | 无法直接映射，需统一 |
| ai_usage_records 币种/耗时 | DDL currency NOT NULL DEFAULT USD、latency_ms | 字典 currency/duration_ms 可空 | 字段名和可空性冲突 |
| ai_usage_records 调用状态 | DDL 无 call_status/error_code/usage_metadata | 字典有 call_status、error_code、usage_metadata | 字典字段未在 DDL 实现 |
| ai_usage_records 外键归属 | DDL 分别 FK Task 和 Attempt，但未保证 Attempt 属于该 Task；Provider/Model 为单列 FK | 字典同样未列出完整跨实体约束 | 需增加可验证的复合关系约束，防止错配 |

**额外结构阻断（不只是字段字典漂移）：**

1. **Attempt 配置一致性：** 现有 Attempt 的 `provider_id`、`model_config_id` 分别单列 FK，不能保证 Provider 与 Model 属于同一作用域，也不能保证实际模型属于所记录 Provider；Task 已选定的 Provider/Model 与 Attempt 实际配置之间也缺少明确一致性约束。需要复合外键或事务级服务校验，并明确允许任务级配置为空、由调度时解析默认配置的规则。
2. **Event Attempt 归属：** 现有 Event 可分别引用一个 Task 和一个同组织 Attempt，但不能证明该 Attempt 属于这个 Task。建议增加 `UNIQUE (organization_id, task_id, id)` 的 Attempt 候选键，并让 Event 使用 `(organization_id, task_id, attempt_id)` 复合外键；attempt_id 为空时仍允许 Task 级事件。
3. **Usage Attempt 归属：** 当前 Usage 的 Task FK 和 Attempt FK 独立，可能形成 Task A 的 Usage 指向 Task B 的 Attempt。必须增加复合外键或等效数据库约束，保证 Usage 的 task_id 与 attempt_id 是同一 Task。
4. **Usage Provider/Model 一致性：** 必须保证 Usage 实际 Provider 与 Model 归属一致，并能追溯对应 Attempt 实际执行配置；不能仅靠分别引用有效 UUID。
5. **Task 当前 Attempt：** 字段字典提到 `current_attempt_id`，但当前 DDL 未定义。需决定是否保留指针；若保留，必须使用包含 organization_id/task_id 的复合 FK，保证当前 Attempt 属于当前 Task。不能只增加单列外键。
6. **Outbox 与 Worker 恢复：** 0003 DDL 只有六张业务表；Transactional Outbox、Attempt lease/heartbeat、超时回收、重投递状态和去重键尚未纳入正式表结构。现有设计文字提出建议，不等于机制已存在。需在基础设施设计中明确持久化方案、锁协议和至少一次投递下的幂等消费。
7. **Usage 计费复核：** 当前 DDL 未保留价格版本/调用时单价快照；若业务要求历史成本可审计复算，需增加价格快照字段或价格版本关联。

### 13.10 本领域验收结论

- [x] Provider 平台级/组织级作用域、密钥写入边界和响应脱敏已定义。
- [x] Model Config 与 Provider 作用域、模型配置字段及价格精度 API 边界已定义。
- [x] Task、Attempt、Event、Usage 四层资源和业务批次关系已区分。
- [x] 技术重试沿用 Task/Job，仅新增 Attempt；主动重新生成属于新业务 Task。
- [x] Task 状态由服务端驱动；取消、事件游标、SSE 续传和 Usage 计量边界已定义。
- [x] 0003 DDL 与字段字典字段差异已登记，未擅自修改数据库设计。
- [x] Attempt/Event/Usage 跨实体归属约束和 Outbox/Worker 恢复结构缺口已登记。
- [ ] 0003 DDL 与字段字典统一，字段级 Schema 才可冻结。
- [ ] Attempt、Event、Usage 的复合外键/事务一致性约束完成设计并回读。
- [ ] Outbox、Worker 租约/心跳/超时恢复、消息重复消费策略冻结。
- [ ] Usage 调用时价格快照与计费复核策略冻结。
- [ ] Provider/Model/Task/Usage 端点级权限矩阵、平台配置授权和审计要求冻结。
- [ ] Pydantic v2 Schema、OpenAPI 生成、API/Worker 集成测试、并发和故障注入测试尚未实施。

**结论：** API-01 / 0003 AI 平台与任务调度领域第一轮核对完成（设计文档层面）。字段字典漂移和跨实体完整性/可靠性缺口仍阻断 0003 Schema 与 API 契约最终冻结。本节不代表 Provider 接入、密钥加密、Celery Worker、Outbox、PostgreSQL DDL 或自动化测试已经实现。下一领域为 0004 测试点领域。


---

## 14. API-01 逐域字段核对：0004 测试点领域

**核对范围：** `0004_test_point_domain` 当前 DDL、字段字典第二部分第 4 章、核心业务规则冻结文档，以及本 API 契约中已冻结的 P0/P1 规则。  
**核对状态：** 第一轮完成（设计文档）；字段字典漂移、DDL 约束缺口和 API 工程验收仍阻断 Schema/API 最终冻结。  
**DDL 基线：** 当前 0004 DDL 定义 11 张表；全库目标表基线为 54 张。不得沿用早期 10 张/53 张数字。

### 14.1 资源边界与不可变性

| 资源 | 持久化实体 | API 责任 |
|---|---|---|
| 测试点业务批次 | `test_point_batches` | 批次创建、查询及服务端汇总状态 |
| 批次任务关联 | `test_point_batch_tasks` | 展示批次内任务用途、顺序及业务处理状态；不暴露任意写接口 |
| 测试点主体 | `test_points` | 稳定身份、生命周期状态及当前历史版本指针 |
| 测试点历史版本 | `test_point_histories` | 内容快照；只读历史，修改必须创建新版本 |
| 来源关联 | `test_point_sources` | 版本级需求分析来源，只读查询/随版本事务创建 |
| AI Reviewer 记录 | `test_point_review_records` | 追加式执行记录及原始 decision |
| 多人确认记录 | `test_point_reviewer_confirmations` | 按审核记录和确认轮次追加；每轮 Reviewer 集合固定 |
| 人工审核记录 | `test_point_manual_reviews` | 追加式人工结论 |
| Validator 记录 | `test_point_validations` | 追加式校验尝试、重试链及结果 |
| 版本状态投影 | `test_point_version_statuses` | 服务端派生、客户端只读 |
| 主动重新生成来源 | `ai_task_regeneration_sources` | 记录新业务 Task 对来源 Task/批次/历史版本的逐条引用 |

API DTO 使用稳定业务字段，不直接序列化 ORM/DDL 行。所有资源按当前组织上下文进行授权和租户过滤；请求中的组织、项目、测试点、历史版本、批次、Task 之间必须由服务端重新验证归属。禁止客户端直接写入计数器、状态投影、当前版本指针、审核聚合结果、发布资格和 Task/Worker 执行字段。

### 14.2 批次与测试点主体/历史版本 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| POST `/api/v1/projects/{project_id}/test-point-batches` | 创建测试点生成批次 | 请求包含业务生成配置及幂等键；服务端创建批次、业务 Task、批次-Task 关联及可靠调度记录；不得接受 total/completed/failed 计数 |
| GET `/api/v1/projects/{project_id}/test-point-batches` | 批次列表 | 返回批次状态、服务端计数、创建时间和任务摘要；分页沿用全局分页规范 |
| GET `/api/v1/test-point-batches/{batch_id}` | 批次详情 | 返回批次及其 Task 关联摘要；校验项目和组织归属 |
| GET `/api/v1/test-point-batches/{batch_id}/tasks` | 批次任务列表 | 返回 task_id、task_role、execution_order、关联状态及 AI Task 当前摘要；Attempt 仍通过 AI Task API 查询 |
| GET `/api/v1/projects/{project_id}/test-points` | 测试点列表 | 返回主体身份、生命周期状态、current_history_id 及当前版本内容/四维状态摘要 |
| POST `/api/v1/projects/{project_id}/test-points` | 人工创建测试点 | 在一个事务内创建主体、V1、初始状态行、来源（如有）并设置 current_history_id；版本与状态行不可分开提交 |
| GET `/api/v1/test-points/{test_point_id}` | 主体详情 | 当前内容和状态必须通过 current_history_id 关联；不得把主体生命周期状态解释为审核状态 |
| GET `/api/v1/test-points/{test_point_id}/histories` | 历史版本列表 | 返回不可变版本摘要、version_number、change_type、来源批次/Task 和创建信息 |
| GET `/api/v1/test-point-histories/{history_id}` | 指定版本详情 | 返回该版本内容、来源、审核/校验记录摘要和四维状态；不自动替换为当前版本 |
| PATCH `/api/v1/test-points/{test_point_id}` | 修改测试点内容 | 必须提交 expected_current_history_id；服务端锁主体、验证乐观版本前置条件、创建新历史版本、状态行及 queued Validator 记录并原子提交；不得原地修改历史内容 |

**版本冲突：** expected_current_history_id 与数据库当前指针不一致时返回 HTTP 409，建议错误码 `TEST_POINT_VERSION_CONFLICT`；不自动覆盖、不静默重试。创建版本、来源、状态行或必要 Validator 入队任一步失败，整个事务回滚。

**生成门禁：** 只有当前有效 Analysis 所有 Open Questions 的最新 revision 均为 `confirmed` 才允许创建测试点生成批次。任一 `pending`、`rejected`、`deferred`、`needs_more_information` 均阻断；Analysis 必须绑定明确 Requirement Version，只有最新成功完成的 Analysis 才可成为当前有效 Analysis。该规则在批次创建服务端事务中执行，不由前端状态或客户端传入的“已确认”布尔值替代。

### 14.3 Validator API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/test-point-histories/{history_id}/validations` | 校验尝试历史 | 返回 validation_group_id、attempt_number、状态、Validator 版本、输入哈希、结果摘要及时间；按权限脱敏 input_snapshot |
| POST `/api/v1/test-point-histories/{history_id}/validations` | 手动重新校验 | 创建新 validation_group_id、新 trigger_event_id 和 attempt 1；不修改旧轮次 |
| GET `/api/v1/test-point-validations/{validation_id}` | 单次尝试详情 | 返回该次尝试状态和结构化结果；不得返回服务器内部秘密 |

人工修改保存时自动建立首条 queued 记录；客户端不得另行调用“入队”来补偿保存事务。Worker 使用数据库锁领取 queued 记录；自动重试追加同一 validation_group_id 的新 attempt_number 并指向前一条记录。只有最新校验轮次的最新 attempt 最终为 passed 才算该版本校验通过；旧版本结果不得覆盖新版本状态。

### 14.4 AI Reviewer、多人确认与人工审核 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/test-point-histories/{history_id}/reviews` | AI Reviewer 审核记录列表 | 返回每次执行记录、review_status、原始 decision、摘要及脱敏 findings |
| POST `/api/v1/test-point-histories/{history_id}/reviews` | 创建 AI Reviewer 审核任务 | 由服务端创建业务审核 Task；返回异步资源标识，不接受客户端伪造 decision |
| GET `/api/v1/test-point-reviews/{review_record_id}` | AI Reviewer 记录详情 | 返回执行状态及原始 decision；失败/取消记录 decision 必须为空 |
| POST `/api/v1/test-point-reviews/{review_record_id}/confirmation-rounds` | 建立多人确认轮次 | 请求提交完整 reviewer_user_ids；服务端验证每位 Reviewer 当前组织成员资格及权限，在同一事务写入完整 pending 集合；集合提交后不可增删改身份 |
| GET `/api/v1/test-point-reviews/{review_record_id}/confirmation-rounds` | 确认轮次列表 | 返回轮次 ID、固定参与者集合、每人状态及聚合结果 |
| PUT `/api/v1/test-point-confirmations/{confirmation_id}` | Reviewer 提交自己的确认 | 仅允许本人对本人 pending 记录提交 approved/rejected；终态不可改写；重复请求按幂等规则处理 |
| GET `/api/v1/test-point-histories/{history_id}/manual-reviews` | 人工审核历史 | 返回追加式审核记录 |
| POST `/api/v1/test-point-histories/{history_id}/manual-reviews` | 提交人工审核 | 服务端从认证上下文确定 reviewer_user_id；客户端不能代填审核人；每次提交追加新记录 |

多人确认聚合严格为：任意 rejected 则 rejected；否则仍有 pending 则 pending；仅所有已固定 Reviewer 均 approved 才 approved；零 Reviewer 不通过。调整人员必须新建 confirmation_round_id，不得改写旧轮次。多人确认状态与 AI Reviewer 原始 decision 分离；确认 approved 不能覆盖 AI Reviewer 的 needs_changes/rejected。

人工审核状态取该历史版本最新人工审核记录（reviewed_at DESC、id DESC）；AI Reviewer 原始结论取最新审核记录（created_at DESC、id DESC）；确认状态取最新审核记录的最新确认轮次。上述明细为事实来源，状态表是可重建投影。

### 14.5 版本状态与发布资格 API

`test_point_version_statuses` 仅包含四个状态维度：validation_status、ai_review_status、reviewer_confirmation_status、manual_review_status。API 只读返回，不提供 PATCH/PUT；服务端在明细记录事务中锁定目标历史版本并重算状态投影。

项目审核策略由 0002 的 `require_ai_review`、`require_reviewer_confirmation`、`require_manual_review` 表达，三字段全 NULL 或全非 NULL；未配置策略时 fail-closed。Validator 永远必需；策略标记为必需的审核环节必须对同一目标 history_id 明确 approved。若多人确认必需而 AI Reviewer decision 非必需，仍必须建立审核记录和完整确认轮次作为确认载体。

发布资格仅供后端针对指定 `test_point_history_id` 即时派生。可提供只读资格解释端点（如 `GET /api/v1/test-point-histories/{history_id}/release-eligibility`）作为诊断视图，但不能替代既有发布动作的事务内门禁；本轮不新建或重新定义发布动作。策略未配置、状态行缺失、版本归属异常、任何必需环节未通过均拒绝。既有发布动作与门禁必须同事务执行，按冻结锁顺序锁定项目主体、测试点主体、目标历史版本、状态行，并写入现有审计日志。

建议错误码：
- `TEST_POINT_VERSION_CONFLICT`：当前版本指针冲突（HTTP 409）。
- `TEST_POINT_VERSION_RELEASE_BLOCKED`：目标版本不满足发布门禁（HTTP 409），附机器可读阻断原因。
- `REVIEW_POLICY_NOT_CONFIGURED`：项目审核策略未配置（HTTP 409，可作为上述门禁错误的 detail code）。
- `REVIEWER_NOT_ELIGIBLE`：指定 Reviewer 不属于当前组织或不具备所需审核权限（HTTP 403）。
- `CONFIRMATION_ALREADY_FINAL`：该 Reviewer 的确认已进入终态（HTTP 409）。
- `SOURCE_BATCH_OBSOLETE`：主动重新生成来源批次已 obsolete（HTTP 409）。
- `TEST_POINT_VERSION_NOT_FOUND`：目标历史版本不存在或不属于当前组织/项目（HTTP 404；避免泄露跨租户资源存在性）。

### 14.6 用户主动重新生成 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| POST `/api/v1/projects/{project_id}/test-point-batches/{batch_id}/regenerations` | 从一个或多个来源版本主动重新生成 | 请求明确 source_batch_id、source_ai_task_id、source_test_point_history_id 列表及生成配置；服务端创建新业务批次、新 AI Task、批次-Task 关联及逐条来源关系 |
| GET `/api/v1/ai/tasks/{task_id}/regeneration-sources` | 查询主动重新生成来源链 | 返回直接来源的批次、Task、历史版本及关系创建时间 |

每个新 Task 至少有一条来源；来源历史版本必须由对应来源批次和来源 Task 产生。新旧批次、Task、项目和组织归属必须匹配；来源批次创建时不得为 obsolete；来源图必须无环。新批次、Task、批次-Task 关联和所有来源行同事务提交。相同用户请求由 AI Task 幂等键保证创建幂等；来源关系唯一约束防止同一来源版本重复登记。普通技术重试仍只新增 Attempt，不调用主动重新生成 API。

### 14.7 DDL 与字段字典漂移登记（未修复）

本轮 API DTO 以当前 0004 DDL 的实际字段为映射基线；以下差异登记为阻断项，不能通过 API 层静默兼容两套字段：

| 对象 | 当前 DDL | 字段字典第二部分 | 处理结论 |
|---|---|---|---|
| 0004 表数量 | 11 张（含 validations、version_statuses、regeneration_sources） | 文档顶部仍称 14 张总计，且旧 4.1～4.5 未列后续 6 张表 | 字典清单/计数需更新 |
| test_point_batches | batch_number、generation_config、total_tasks/completed_tasks/failed_tasks/total_points、requested_by | total_count/completed_count/failed_count、requested_by_user_id；缺 batch_number/generation_config | 字段名、计数语义和必填性漂移 |
| test_points | current_history_id、status、created_by、updated_by、archived_at | created_by_user_id、deleted_at；缺 updated_by/current 指针字段定义差异 | 操作者字段及生命周期字段漂移 |
| test_point_histories | title、content、category、priority、tags、change_type、change_summary、source_batch_id、source_ai_task_id、created_by | description、preconditions、expected_result、content_snapshot、created_by_user_id；缺 tags/change_type/change_summary/source_batch_id/source_ai_task_id | 内容模型与来源字段漂移 |
| test_point_sources | 包含 test_point_id；source_type 受 CHECK 限定；source_reference 为 JSONB；relevance_note；唯一键按 history + analysis | 缺 test_point_id/relevance_note；source_reference 为 VARCHAR；source_type 待确认；唯一键额外包含 source_type | 字段类型、字段集合及唯一性漂移 |
| test_point_batch_tasks | task_role、execution_order、status、is_required；唯一关系及顺序约束 | project_id、relation_type、status；缺 task_role/execution_order/is_required | 关联实体字段与约束漂移 |
| 审核/校验/状态/来源追溯 6 张新增表 | DDL 均已定义 | 字典只覆盖审核、Validator、状态及来源的部分摘要，缺少完整字段级矩阵和逐表外键/索引 | 需要补齐完整字段字典 |

### 14.8 DDL 约束与服务层边界缺口

1. **Reviewer 确认轮次固定性：** 当前 confirmations 表以 confirmation_round_id 分组并对每位 Reviewer 建唯一约束，但没有独立轮次实体或数据库机制阻止提交后再插入/删除参与者、修改 reviewer_user_id。必须以事务内完整写入、提交后只允许更新本人 pending→approved/rejected、禁止参与者集合变更的服务规则实现；如要求数据库层强制不可变，需设计轮次封存/触发器或独立轮次表后再冻结 Schema。
2. **审核记录与 AI Task 项目归属：** review_records 的 AI Task 外键当前只校验 (organization_id, ai_task_id)，不能单凭该 FK 证明 Task 与 review_record 的 project_id 相同。需补充复合候选键/外键或明确受事务保护的服务校验。
3. **批次任务与项目归属：** test_point_batch_tasks 当前主要通过组织与批次/Task 关联；若要求数据库独立保证 Task 的 project_id 与批次 project_id 一致，需增加项目维度复合约束或服务层强校验，并明确通用 AI Task project_id 允许 NULL 的场景。
4. **Reviewer 成员资格：** confirmation/manual review 的 reviewer_user_id 外键只保证用户存在，不保证用户在该组织为 active Member 或具有 Reviewer 权限。创建轮次及提交审核时必须检查 Membership、User 状态和权限；不得只凭客户端传入用户 ID 授权。
5. **来源链服务约束：** 来源无环、每个新 Task 至少一条来源、来源批次创建时非 obsolete 属服务事务约束；复合外键负责组织/项目/批次/Task/历史版本归属，不能替代这些时序规则。
6. **版本状态一对一创建：** UNIQUE 只能保证最多一条状态行，不能保证每个历史版本必有一行；必须由版本创建事务保证恰有一行，并提供缺失检测/重建任务。状态表是投影，不得接受客户端写入。
7. **来源/分析归属：** test_point_sources 的 requirement_analysis 复合外键依赖 0002 对应候选键；必须在迁移依赖核验中确认候选键先于 0004 建立。

### 14.9 本领域第一轮验收结论

| 工作项 | 状态 | 结论 |
|---|---|---|
| 批次/主体/历史版本 API DTO 与不可变边界 | 第一轮完成（设计文档） | 明确当前版本指针、expected_current_history_id 和版本冲突 |
| Validator API 与自动重试链 | 第一轮完成（设计文档） | 手动重验新 group；系统重试同 group 新 attempt；最新轮次门禁 |
| AI Reviewer/多人确认/人工审核 API | 第一轮完成（设计文档） | 追加历史、固定 Reviewer 集合、本人确认、独立状态维度 |
| 状态投影与发布资格 | 第一轮完成（设计文档） | 四维状态只读；发布资格即时派生、指定版本、fail-closed |
| 主动重新生成来源 API | 第一轮完成（设计文档） | 新批次/新 Task/逐条来源关系原子提交；技术重试分离 |
| DDL 与字段字典统一 | **未完成，阻断 Schema 冻结** | 4.1～4.5 存在字段名、字段集合、类型、唯一性和计数语义漂移 |
| 0004 跨实体归属约束 | **未完成，阻断 DDL 冻结** | AI Reviewer Task 项目归属、批次 Task 项目归属及 Reviewer Membership 需明确数据库/服务保证 |
| 确认轮次不可变性 | **未完成，阻断确认机制冻结** | 当前 DDL 无法单独强制提交后参与者集合不可变 |
| 0004 表数量及迁移基线 | **需同步** | 0004 已 11 张、全库 54 张；旧实施计划仍写 10/53 |
| 权限矩阵、幂等、分页、审计细节 | 未完成 | 纳入 API-02～API-08，不视为本轮已冻结 |
| Pydantic/OpenAPI/服务实现/自动化测试 | 未实施 | 仅完成设计文档第一轮，不代表运行系统可用 |

**本轮边界：** API-01 / 0004 第一轮核对完成，不等于 0004 Schema 或 API 最终冻结。字段字典统一、跨实体归属约束、确认轮次不可变性和真实工程测试仍为阻断项。0005 测试用例领域将独立核对，不把本领域审核/发布门禁自动套用到测试用例版本。


---

## 15. API-01 逐域字段核对：0005 测试用例领域

**核对范围：** `0005_test_case_domain` DDL 设计稿、字段字典第三部分、核心业务规则冻结与 ER 关系模型、测试用例历史版本重建规则。  
**核对状态：** 第一轮完成（设计文档）；DDL/字段字典漂移、校验重试模型、跨实体约束及审核策略未冻结，阻断 Schema/API 最终冻结。  
**表数量基线：** 0005 设计 9 张表。该数字已包含在全库迁移规划总数中，不在本轮重复累计。

### 15.1 领域资源与边界

| 资源 | 持久化实体 | API 责任 |
|---|---|---|
| 用例生成批次 | `test_case_generation_batches` | 业务批次创建、查询及服务端汇总 |
| 批次选点快照 | `test_case_batch_points` | 保存测试点主体、精确历史版本、内容快照和选择顺序 |
| 批次任务关联 | `test_case_generation_batch_tasks` | 一个批次关联多个 AI Task；不把技术 Attempt 当业务任务 |
| 候选用例主体 | `test_case_candidates` | 稳定业务身份、生命周期状态和当前版本指针 |
| 用例版本 | `test_case_versions` | 不可覆盖的结构化内容快照 |
| 自动校验 | `test_case_validations` | 绑定精确版本的校验记录 |
| AI Reviewer | `test_case_review_records` | 绑定精确版本的执行记录和原始 decision |
| 人工审核 | `test_case_manual_reviews` | 绑定精确版本的追加式审核意见 |
| Reviewer 确认 | `test_case_reviewer_confirmations` | 绑定精确版本、可选 AI Reviewer 记录的确认历史 |

API DTO 使用稳定业务字段，不直接序列化 ORM/DDL 行。所有对象必须按认证上下文执行组织、项目和资源归属校验。客户端不得直接写入批次计数、AI Task 状态、候选当前版本指针、后台校验状态或审核聚合状态。

### 15.2 批次创建、选点与 AI Task 关联

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| POST `/api/v1/projects/{project_id}/test-case-generation-batches` | 创建用例生成业务批次 | 请求包含批次名称、生成配置、选中的 test_point_id + test_point_history_id；服务端校验项目/组织归属并保存选点内容快照 |
| GET `/api/v1/projects/{project_id}/test-case-generation-batches` | 批次列表 | 返回批次状态、选点数量、候选数量及时间摘要 |
| GET `/api/v1/test-case-generation-batches/{batch_id}` | 批次详情 | 返回批次信息、选点摘要、Task 关联摘要及服务端统计 |
| GET `/api/v1/test-case-generation-batches/{batch_id}/points` | 查询批次选点 | 返回主体 ID、历史版本 ID、选择顺序和不可变输入快照 |
| POST `/api/v1/test-case-generation-batches/{batch_id}/points` | 追加选点 | 仅允许批次处于允许编辑的状态；同一主体不得在同一批次重复出现 |
| GET `/api/v1/test-case-generation-batches/{batch_id}/tasks` | 查询批次 Task | 返回业务关联角色、顺序、关联状态及 AI Task 摘要；Attempt 仍走 AI Task API |
| GET `/api/v1/test-case-generation-batches/{batch_id}/candidates` | 查询批次候选用例 | 返回候选主体、当前版本摘要及候选生命周期状态 |

批次和 AI Task 是不同业务对象，一个批次可以关联多个 AI Task。普通技术重试只在原 Task 下创建新 Attempt，不创建新批次或新批次任务关联；补充生成/用户主动重新生成等新业务活动按真实业务动作创建相应 Task 并新增关联。批次任务关联使用 DDL 的 `task_role`、`execution_order`、`relation_status`；字段字典中的 `task_id`/`relation_type` 不作为第二套 API 字段。

选点必须同时绑定 `test_point_id` 和 `test_point_history_id`，保存实际参与生成的 `point_content_snapshot`。同一 `(organization_id, batch_id, test_point_id)` 只能存在一条选点记录，即使请求选择另一个历史版本也必须拒绝，返回既有错误码 `DUPLICATE_TEST_POINT_IN_BATCH`（HTTP 409）。复合外键必须验证历史版本属于该测试点、项目和组织。

### 15.3 候选主体与不可变版本 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/projects/{project_id}/test-case-candidates` | 候选用例列表 | 返回主体 ID、来源批次、生命周期状态、current_version_id 及当前版本摘要 |
| GET `/api/v1/test-case-candidates/{candidate_id}` | 候选详情 | 主体状态与版本内容分开返回；当前内容通过 current_version_id 关联 |
| GET `/api/v1/test-case-candidates/{candidate_id}/versions` | 版本历史列表 | 返回 version_number、change_type、change_summary、source_task_id 和创建信息 |
| GET `/api/v1/test-case-versions/{version_id}` | 指定版本详情 | 返回该版本完整结构化内容；不自动替换为当前版本 |
| PATCH `/api/v1/test-case-candidates/{candidate_id}` | 修改用例内容 | 必须提交 expected_current_version_id；服务端创建新版本并推进 current_version_id，不允许原地覆盖历史版本 |

版本内容 DTO 以当前 0005 DDL 设计稿为暂定映射基线：`title`、`preconditions`、`steps`、`expected_results`、`priority`、`tags`、`case_content`、`change_type`、`change_summary`、`source_task_id`。JSONB 的 `steps`、`expected_results`、`tags`、`case_content` 必须由统一 Pydantic v2 Schema 定义；字段字典旧字段不直接暴露为兼容别名。

新版本创建事务至少包括：锁定候选主体、校验 expected_current_version_id、分配递增 version_number、创建不可变版本、更新 current_version_id，以及按冻结规则创建 Validator 入队记录。任一步失败整体回滚。版本冲突返回 HTTP 409，建议错误码 `TEST_CASE_VERSION_CONFLICT`。新版本不继承旧版本校验或审核通过结论。

### 15.4 Python Validator API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/test-case-versions/{version_id}/validations` | 查询校验历史 | 返回指定版本的校验记录、校验器信息、状态、摘要、结果详情及时间 |
| GET `/api/v1/test-case-validations/{validation_id}` | 校验记录详情 | 返回单次执行结果；敏感输入按权限脱敏 |
| POST `/api/v1/test-case-versions/{version_id}/validations` | 手动重新校验 | 仅在重试分组/幂等字段设计冻结后开放；创建新的校验业务轮次，不得覆盖历史记录 |

**已冻结业务要求：** 人工修改创建新版本后自动进入待校验状态；版本创建与 Validator 入队记录必须同一数据库事务提交；Validator 异步执行；失败、取消、重试均保留历史；最新校验轮次最终 passed 才能认定该版本校验通过；Worker 需要行锁与 `SKIP LOCKED`，重复触发需幂等。

**当前 DDL 缺口：** `test_case_validations` 只有单次记录字段，未定义 `validation_group_id`、`attempt_number`、`trigger_event_id`、前序尝试关系、入队/领取租约和重试调度字段。核心业务规则中的测试用例段落原误写“绑定具体 test_point_history_id”，已更正为 `test_case_version_id`。在重试分组和任务入队模型冻结前，不将手动重验端点视为可实现契约。

### 15.5 AI Reviewer API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/test-case-versions/{version_id}/reviews` | 查询 AI Reviewer 历史 | 返回执行状态、decision、review_summary、findings 摘要及模型/Prompt 版本信息 |
| POST `/api/v1/test-case-versions/{version_id}/reviews` | 发起 AI Reviewer | 服务端创建审核业务 Task 并绑定指定版本；客户端不能提交或伪造审核结论 |
| GET `/api/v1/test-case-review-records/{review_record_id}` | 审核记录详情 | 返回指定审核执行及其 decision；失败/取消不解释为业务拒绝 |

DDL 的执行状态与业务结论分开：`status` 为 pending/running/completed/failed/canceled；`decision` 为 approved/rejected/needs_revision/warning。仅 status=completed 才有有效审核结论；warning 不得被 API 静默映射成 approved。每条记录固定关联一个 candidate_id + version_id；若记录 AI Task、Attempt、Model Config、Prompt Version，必须验证这些执行上下文的组织/项目归属一致。普通 Task 技术重试仍沿用原 Task 并追加 Attempt，审核记录必须能明确指向实际执行 Attempt。

### 15.6 人工审核与 Reviewer 确认 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/test-case-versions/{version_id}/manual-reviews` | 查询人工审核历史 | 返回追加式审核记录、审核人身份/名称快照、decision 和意见 |
| POST `/api/v1/test-case-versions/{version_id}/manual-reviews` | 提交人工审核 | 服务端从认证上下文确定 reviewer_user_id；客户端不能代填审核人；每次提交新增记录 |
| GET `/api/v1/test-case-versions/{version_id}/reviewer-confirmations` | 查询 Reviewer 确认历史 | 返回每次确认、关联 review_record_id（如有）、确认人和结论 |
| POST `/api/v1/test-case-versions/{version_id}/reviewer-confirmations` | 提交 Reviewer 确认 | 服务端确定 confirmed_by_user_id；如提供 review_record_id，必须验证它属于同组织、项目、候选主体和同一版本 |

人工审核 decision 当前 DDL 值为 approved/rejected/needs_revision；Reviewer 确认 decision 为 confirmed/rejected/re_review/needs_revision。二者是不同动作，不合并为一个状态字段。每次提交追加新记录，不覆盖历史。Reviewer 确认可以关联 AI Reviewer 记录，也可以为空，这是当前 DDL 的可空设计；是否必须关联、是否允许多人、同一用户能否重复确认、撤销/重新确认如何处理仍待业务冻结。

审核人/确认人 ID 允许因历史迁移缺失而为空；新请求不得让客户端代填任意用户 ID。服务端从认证主体确定用户，并验证 User active、组织 Membership active 和所需权限。历史记录采用 RESTRICT 保留身份关联，名称快照仅用于展示补充。

### 15.7 候选状态、版本状态和发布边界

当前 0005 DDL 只有候选主体 `test_case_candidates.status`，没有独立的 `test_case_version_statuses` 表，也没有版本级持久化状态字段。候选状态属于主体生命周期状态，不能直接当作某个版本的校验或审核结论。版本级状态如需展示，应从该版本的校验、AI Reviewer、人工审核和 Reviewer 确认记录派生，并明确各类记录的“最新有效记录”选择规则。

本轮**不定义测试用例发布资格端点、不新增发布动作、不套用 0004 项目审核策略字段或测试点发布门禁**。0005 当前材料仅说明四种审核/校验流程独立记录及其版本绑定；用例发布条件、四环节是否必需、warning 的处理、人工审核和 Reviewer 确认之间的门禁关系均未冻结。任何客户端状态组合都不能替代后续经确认的服务端门禁。

### 15.8 错误码建议

| 错误码 | HTTP | 使用场景 |
|---|---:|---|
| `DUPLICATE_TEST_POINT_IN_BATCH` | 409 | 同一测试点主体在同一用例生成批次重复选点 |
| `TEST_CASE_VERSION_CONFLICT` | 409 | expected_current_version_id 与当前指针不一致 |
| `TEST_CASE_VERSION_NOT_FOUND` | 404 | 版本不存在或不属于当前组织/项目 |
| `TEST_CASE_REVIEWER_NOT_ELIGIBLE` | 403 | 审核/确认用户不属于有效组织成员或无权限 |
| `TEST_CASE_REVIEW_CONFIRMATION_CONFLICT` | 409 | 确认重复/终态冲突；具体触发条件待确认 |
| `TEST_CASE_VALIDATION_NOT_CONFIGURED` | 409 | 校验规则或 Validator 配置缺失（是否需要此码待确认） |

错误响应沿用全局统一格式；不得泄露跨组织资源是否存在。批次、候选、版本、Task、审核记录及选点快照必须校验完整组织/项目归属。

### 15.9 DDL 与字段字典漂移登记（未修复）

| 对象 | 0005 DDL 设计稿 | 字段字典第三部分 | 结论 |
|---|---|---|---|
| `test_case_generation_batches` | `batch_name`、`generation_config`、`selected_point_count`、`candidate_count`、`started_at` | `name`、`total_count`、`completed_count`、`failed_count`；缺 generation_config/selected_point_count | 名称、计数语义、字段集合漂移 |
| `test_case_batch_points` | `test_point_history_id`、`point_content_snapshot` | 字段基本一致 | 需确认 DDL 复合键/索引在字典中完整同步 |
| `test_case_generation_batch_tasks` | `ai_task_id`、`task_role`、`execution_order`、`relation_status` | `task_id`、`relation_type`、`status` | 字段名及业务语义漂移 |
| `test_case_candidates` | `generation_batch_id`、`source_batch_point_id`、`current_version_id`、`status`、`archived_at` | `origin_batch_id`、缺 source_batch_point_id；另含 deleted_at | 来源与生命周期字段漂移 |
| `test_case_versions` | `title VARCHAR(500)`、`expected_results JSONB`、`tags JSONB NOT NULL`、`case_content JSONB NOT NULL`、`change_type`、`change_summary` | `title VARCHAR(255)`、`expected_result TEXT`、`test_data`、`content_snapshot`、`change_reason` | 内容模型、长度、可空性和变更元数据漂移 |
| `test_case_validations` | `version_id`、`validator_version`、`result_details NOT NULL`、`input_hash` | `test_case_version_id`、`score`、`result_json NULL`、error_count/warning_count | 版本字段、结果模型及校验器快照漂移 |
| `test_case_review_records` | `version_id`、`task_attempt_id`、`model_config_id`、`decision`、`findings`、`review_snapshot` | `test_case_version_id`、`reviewer_type`、`reviewer_model_id`、`score`、`review_result` | 执行上下文、结论和结果结构漂移 |
| `test_case_manual_reviews` | `decision`、`review_details`、`created_at`；追加式 | `status`、`rejection_reason`、`reviewed_at`、`updated_at` | 结论枚举、字段和追加/更新语义漂移 |
| Reviewer 确认表 | DDL 为 `test_case_reviewer_confirmations`，字段 `decision`、`created_at` | 字典使用 `test_case_review_confirmations`，字段 `status`、`confirmed_at` | 表名与结论字段漂移；不擅自重命名 |

### 15.10 DDL 约束与服务层缺口

1. **候选来源批次与来源选点：** DDL 需以复合外键保证 `generation_batch_id` 与 `source_batch_point_id` 指向同一批次、组织和项目；候选主要来源与批次来源不可跨链。
2. **批次 Task 归属：** `test_case_generation_batch_tasks` 必须保证 Task 与批次组织/项目上下文一致。字段字典的单列 task_id 关系不足以证明项目归属；需复合候选键/FK 或事务服务校验。
3. **AI Reviewer 执行上下文：** `ai_task_id`、`task_attempt_id`、`model_config_id`、`prompt_version_id` 不能仅各自存在；必须保证 Attempt 属于该 Task、Task/Model/Prompt 作用域与审核记录一致。Attempt 不属于 Task 的错误组合必须被拒绝。
4. **Reviewer 记录与确认关联：** `review_record_id` 非空时必须指向同组织、项目、candidate_id、version_id 的 AI Reviewer 记录；需要复合 FK 或事务服务校验。
5. **Reviewer Membership：** 人工审核人和确认人必须在提交时验证 User active、Membership active 和权限；单列 User FK 不足以证明组织资格。
6. **当前版本指针：** `current_version_id` 必须通过 `(organization_id, project_id, candidate_id, current_version_id)` 复合 FK 指向当前候选自己的版本；循环 FK 按“先主体、后版本、再加约束”的顺序创建。
7. **版本不可变：** 普通 API 不得 UPDATE 已创建版本内容；需数据库权限、触发器或仅开放受控服务写入，并测试并发版本号分配。
8. **校验可靠执行：** 当前 validations 字段无法表达核心规则所需的校验分组、Attempt、触发事件幂等和 Worker 租约/恢复；需要补充设计或拆分任务队列表，确认后再冻结。
9. **候选状态派生：** DDL 的候选 status 与版本审核记录语义必须拆开；定义当前版本状态派生规则及记录排序 tie-breaker，不能仅靠 created_at 存在并发同时间戳时任意选最新。
10. **来源多对多待决：** 当前候选仅有一个 `source_batch_point_id`；若产品确认一个候选可来源于多个测试点，应增加 `test_case_candidate_points`，当前不擅自纳入 9 张表。
11. **历史迁移：** 无法映射到明确版本的旧校验/审核/确认记录进入异常清单，不绑定当前最新版本、不伪造审核人或时间；旧批次 Task 关联只能依据真实数据恢复。

### 15.11 本领域第一轮验收结论

| 工作项 | 状态 | 结论 |
|---|---|---|
| 9 张表职责及 API 资源边界 | 第一轮完成（设计文档） | 批次、选点快照、Task 关联、候选、版本、校验及三类审核记录职责明确 |
| 批次选点和版本不可覆盖 | 第一轮完成（设计文档） | 精确绑定测试点历史版本；候选修改创建新版本 |
| Validator / AI Reviewer / 人工审核 / Reviewer 确认 API | 第一轮完成（设计文档） | 明细记录均绑定精确用例版本；状态与 decision 分离 |
| DDL 与字段字典统一 | **未完成，阻断 Schema 冻结** | 9 张表存在字段名、字段集合、类型、可空性、状态及表名漂移 |
| Validator 分组重试与可靠入队 | **未完成，阻断 Validator Schema 冻结** | 核心规则已要求自动入队/幂等重试，但 0005 DDL 缺少分组、Attempt 和触发事件字段 |
| 跨实体归属及执行上下文 | **未完成，阻断 DDL 冻结** | 批次-Task、审核-Task/Attempt/Model/Prompt、Reviewer 确认-审核记录需要复合约束 |
| Reviewer 规则与候选状态派生 | 待确认/待设计 | 多人/重复确认、确认载体、最新记录和状态聚合规则尚未冻结 |
| 用例发布门禁 | **未定义，禁止推断** | 不套用 0004 测试点门禁；需单独业务决策 |
| 多测试点来源 | 待确认 | 当前单一 source_batch_point_id；是否扩展关联表未决定 |
| Pydantic/OpenAPI/服务实现/自动化测试 | 未实施 | 本轮只完成设计文档第一轮核对 |

**本轮边界：** API-01 / 0005 第一轮字段核对完成（设计文档）。字段字典统一、Validator 重试与入队模型、跨实体约束、Reviewer 确认策略、候选状态派生规则仍未冻结。未执行真实 DDL、Alembic、API、Worker 或自动化测试。0005 的发布条件保持待决，不继承 0004 测试点领域的审核策略或发布门禁。


## 16. API-01 逐域字段核对：0006 文件存储领域

**核对范围：** `0006_file_storage` DDL 设计稿、字段字典第四部分（0006～0007）、核心业务规则冻结与 ER 关系模型，以及已冻结的 P1-10 文件删除期限规则。  
**核对状态：** 第一轮完成（设计文档）；API 资源边界与生命周期契约已补齐，DDL/字段字典存在系统性漂移，阻断 Schema 最终冻结。  
**表数量基线：** 0006 仍为 4 张表：`stored_files`、`file_storage_objects`、`file_attachments`、`file_storage_configs`。不新增上传会话表、删除任务表或其他表。

### 16.1 资源职责与 API 字段映射基线

本轮 API 暂以 0006 DDL 设计稿为临时字段映射基线，不把字段字典的旧字段名作为兼容别名，也不擅自统一或修改数据库字段。DTO 与持久化字段分离，响应不得直接暴露 ORM 行、物理路径、对象 Key、凭据或内部租约信息。

| API 资源 | 持久化实体 | 字段与边界 |
|---|---|---|
| 文件 | `stored_files` | 文件身份、原始/展示名称、扩展名、MIME、分类、大小、SHA-256、生命周期状态、上传来源、上传者、元数据和删除期限快照 |
| 物理副本 | `file_storage_objects` | 后端类型、配置 ID、Bucket、Object Key/版本、主副本标记、对象状态、大小/哈希校验、删除尝试/错误/重试时间/租约 |
| 附件关联 | `file_attachments` | 文件 ID、业务对象类型与 ID、用途、展示名称、排序、关联操作者和创建时间 |
| 存储配置 | `file_storage_configs` | 平台级/组织级作用域、后端类型、Endpoint/Region/Bucket/Base Path、凭据引用、后端选项、默认标记和配置状态 |

文件列表/详情 DTO 可返回文件元数据、当前生命周期状态、删除截止时间及业务附件摘要；不向普通用户返回 `object_key`、凭据引用、凭据内容、租约或内部错误堆栈。文件下载必须由服务端完成组织、附件/业务对象访问权限和文件状态校验，再流式传输或签发短时有效下载地址。

### 16.2 文件上传、读取与附件关联 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| POST `/api/v1/files` | 创建上传文件记录 | 请求包含原始文件名、分类、MIME 声明、预期大小等元数据；服务端确定 organization_id、uploaded_by、upload_source 和文件 ID，创建 uploading 文件及待写入物理对象 |
| PUT `/api/v1/files/{file_id}/content` | 上传文件内容 | 采用服务端流式上传，或返回一次性、短时有效的受限上传目标；不得将长期对象存储凭据交给客户端 |
| POST `/api/v1/files/{file_id}/complete` | 完成上传与校验 | 服务端校验真实大小、SHA-256、物理对象状态及必要安全扫描；成功后才允许文件进入 available，失败保留失败记录 |
| GET `/api/v1/files` | 文件列表 | 按认证组织、分类、状态和创建时间分页；不得允许客户端指定其他组织 |
| GET `/api/v1/files/{file_id}` | 文件详情 | 返回文件元数据、状态、删除窗口及可见附件摘要 |
| GET `/api/v1/files/{file_id}/download` | 下载文件 | 服务端校验组织、文件状态、业务对象权限；仅对 available 且存在可访问授权路径的文件提供下载 |
| GET `/api/v1/files/{file_id}/attachments` | 查询文件关联 | 返回该文件当前附件关联摘要 |
| POST `/api/v1/files/{file_id}/attachments` | 建立业务附件关联 | 请求包含受控 resource_type、resource_id、attachment_role、可选展示名/排序；服务端验证业务对象存在、组织一致、操作者权限及文件 available |
| DELETE `/api/v1/file-attachments/{attachment_id}` | 解除附件关联 | 仅解除指定关联，不直接删除物理文件；解除后若无其他有效引用且无运行中处理任务，服务端可在同一生命周期规则下将文件转入 pending_delete |

0006 没有独立上传会话表，因此本轮不承诺可恢复分片上传、持久化 multipart session 或独立上传任务资源。上传初始化记录以 `stored_files` 和 `file_storage_objects` 表达；分片/断点续传如确有需求，须另行评估持久化模型，不能在 API 中虚构数据库状态。上传完成前不得建立可供业务使用的有效附件。

### 16.3 删除、恢复与七天延迟清理 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| DELETE `/api/v1/files/{file_id}` | 发起逻辑删除 | 仅在无有效附件引用且无运行中处理任务时，将文件转入 pending_delete；同一事务写入 deleted_at、delete_grace_period_seconds、physical_delete_after |
| POST `/api/v1/files/{file_id}/restore` | 恢复待删除文件 | 仅在 deleted_at <= 当前数据库时间 < physical_delete_after，且所有物理对象均未进入 deleting/deleted 时允许；恢复为 available 并清空本轮期限字段，不自动重建附件 |
| GET `/api/v1/files/{file_id}/deletion` | 查询删除窗口 | 返回 pending_delete 状态、请求时间、期限秒数快照和截止时间；不暴露 Worker 租约及物理对象内部细节 |

**删除期限与恢复规则（严格沿用已冻结定义）：**

1. 默认 `FILE_DELETE_GRACE_PERIOD_SECONDS=604800`（7 天），部署级配置可调整且必须为正整数。
2. 文件进入 pending_delete 的同一事务读取当时配置，并固化 `delete_grace_period_seconds` 与 `physical_delete_after`；配置修改只影响之后的新删除请求，不追溯修改既有截止时间。
3. `deleted_at` 表示进入 pending_delete 的时间，物理清理完成后仍保留作为审计时间，不得把它改解释为物理删除完成时间。
4. 恢复必须锁定文件主体及其物理对象；截止时间已到、或任何对象已进入 deleting/deleted 时拒绝恢复。成功恢复时清空本轮期限字段；原附件关联保持解除状态，必须显式重新关联。
5. 文件行锁是附件创建、删除请求、恢复和 Worker 清理前检查的共同并发协调点。附件创建必须先锁文件主体并确认 available；pending_delete 文件拒绝新关联。
6. Worker 到期领取后，必须在相同文件行锁协议下重新检查有效附件引用及运行中任务；检查与物理删除不能留出可新增附件的竞态窗口。
7. 所有物理副本（包括迁移遗留副本）逐一幂等删除；对象存储返回对象不存在视为删除成功。只有全部副本均确认删除，才可将逻辑文件标记 deleted。
8. 每个物理对象独立维护 delete_failed、delete_attempt_count、delete_last_error、delete_next_retry_at、delete_lease_until；指数退避最长 24 小时，连续失败 5 次告警但继续重试。Worker 崩溃后租约过期可重新领取。
9. 不新增删除任务表；文件级期限快照只在 `stored_files`，对象级重试状态只在 `file_storage_objects`。

### 16.4 存储配置 API 与安全边界

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/file-storage-configs` | 查询可管理的存储配置 | 仅返回当前管理员有权管理的组织级配置及可见平台默认配置；凭据只返回是否已配置/引用状态，不返回秘密 |
| POST `/api/v1/file-storage-configs` | 新建存储配置 | 仅授权管理员；服务端校验作用域、后端类型、默认配置唯一性和凭据引用 |
| PATCH `/api/v1/file-storage-configs/{config_id}` | 修改存储配置 | 不允许修改后使既有物理对象失去可定位能力；凭据轮换不得回显旧值 |
| POST `/api/v1/file-storage-configs/{config_id}/test` | 测试连接 | 返回脱敏的连接结果；不得输出凭据或完整内部异常 |
| POST `/api/v1/file-storage-configs/{config_id}/deactivate` | 停用配置 | 存在仍使用该配置的物理对象时拒绝停用，或先完成明确的迁移流程；不能破坏历史文件定位 |

存储配置管理属于高权限管理能力；平台级配置仅由平台管理权限操作，组织级配置仅由该组织具备相应权限的管理员操作。默认配置在平台级和组织级分别保证唯一，组织级配置优先级高于平台级默认配置。API 不提供物理副本任意删除、租约修改或 Worker 重试次数修改端点，这些属于内部 Worker/运维能力。

### 16.5 错误码建议

| 错误码 | HTTP | 使用场景 |
|---|---:|---|
| `FILE_NOT_FOUND` | 404 | 文件不存在或不属于当前组织；不得泄露跨组织资源存在性 |
| `FILE_NOT_AVAILABLE` | 409 | 文件尚未完成上传/校验，或状态不允许读取/关联 |
| `FILE_UPLOAD_VALIDATION_FAILED` | 422 | 大小、哈希、内容格式或必要安全扫描校验失败 |
| `FILE_HAS_ACTIVE_REFERENCES` | 409 | 仍存在有效附件引用，不能进入待删除 |
| `FILE_PROCESSING_IN_PROGRESS` | 409 | 仍有运行中处理任务，不能进入待删除/物理清理 |
| `FILE_DELETE_GRACE_PERIOD_ACTIVE` | 409 | 删除窗口尚未结束，当前请求不能执行物理清理 |
| `FILE_RESTORE_WINDOW_EXPIRED` | 409 | 已超过恢复截止时间 |
| `FILE_RESTORE_NOT_POSSIBLE` | 409 | 任一物理对象已进入 deleting/deleted，不能恢复 |
| `FILE_ATTACHMENT_TARGET_INVALID` | 422 | resource_type 不受支持或目标业务对象不存在 |
| `FILE_ATTACHMENT_FORBIDDEN` | 403 | 当前用户无权访问目标业务对象或文件 |
| `FILE_STORAGE_CONFIG_IN_USE` | 409 | 配置仍被物理对象引用，不能停用/删除 |
| `FILE_STORAGE_CONFIG_INVALID` | 422 | 存储后端配置或凭据引用无效 |

删除请求、附件创建/解除、恢复操作应使用服务端事务和统一文件行锁顺序。幂等键、速率限制、分页游标、审计字段及权限矩阵仍由 API-02～API-08 统一冻结，本节不提前声称已经完成。

### 16.6 DDL 与字段字典漂移登记（未修复，阻断 Schema 冻结）

| 对象 | 0006 DDL 设计稿 | 字段字典第四部分 | 结论 |
|---|---|---|---|
| `stored_files` | organization_id NOT NULL；original_name、display_name VARCHAR(500)、extension、file_size、sha256_hash、status、upload_source、uploaded_by、metadata；deleted_at、delete_grace_period_seconds、physical_delete_after | organization_id 可 NULL；original_filename/display_name VARCHAR(512)、file_extension、file_size_bytes、sha256、upload_status、scan_status、is_deleted；同样包含删除期限快照 | 组织作用域可空性、名称/长度、状态字段模型和扩展字段明显漂移；DDL 的 metadata/upload_source 在字典缺失，字典的 scan_status/is_deleted 在 DDL 缺失 |
| `file_storage_objects` | organization_id、file_id、storage_provider、object_version、is_primary、status、stored_size、stored_hash、verified_at 及删除重试/租约字段 | stored_file_id、storage_region、object_size_bytes、object_sha256、object_status、last_error、deleted_at 等；未冗余 organization_id | 组织冗余策略、字段命名、状态枚举和物理删除审计字段漂移；DDL status 为 available 等，字典建议 active/copying/unavailable 等 |
| `file_attachments` | organization_id、file_id、resource_type/resource_id、attachment_role、display_name、sort_order、attached_by、created_at；无 deleted_at | organization_id、stored_file_id、target_type/target_id、attachment_role、attached_by、created_at、deleted_at；无 display_name/sort_order | 多态目标命名、附件撤销模型、展示字段及唯一性策略漂移；DDL 采用删除关联记录/物理删除或需补软删除决策，字典采用 deleted_at |
| `file_storage_configs` | config_name、provider_type、endpoint VARCHAR(500)、region、bucket_name、base_path、credential_reference、provider_options、is_default、status、created_by | name、storage_type、endpoint VARCHAR(1024)、bucket_name、region、base_path、credential_reference、encrypted_credentials、encryption_key_version、is_enabled、is_default | 配置字段名/长度/凭据模型/启停模型漂移；DDL 采用外部凭据引用及 provider_options，字典还列加密凭据字段 |

本轮不修改字段字典、不将两套字段静默合并，也不据此新增表。需要在后续 Schema 统一任务中逐项确认：文件组织作用域是否允许 NULL、上传状态与安全扫描状态是否分离、文件删除状态采用 status 还是 is_deleted、附件解除采用物理删除还是 deleted_at、物理副本是否冗余 organization_id、对象状态枚举、存储凭据采用 Secret 引用还是数据库密文，以及存储配置停用/默认值的唯一约束。

### 16.7 DDL 约束与服务层缺口

1. **组织作用域：** DDL 将 stored_files.organization_id 设为 NOT NULL，字段字典允许 NULL。必须冻结平台级文件是否存在及其授权语义；在此之前 API 按组织级文件处理，不允许客户端创建 NULL 组织文件。
2. **物理对象租户约束：** DDL 的 `(organization_id,file_id)` 复合外键能约束物理对象与文件同组织，但 `storage_config_id` 目前仅描述单列外键，尚需保证配置作用域允许平台配置或同一组织配置，禁止跨组织配置引用。
3. **附件多态目标：** `resource_type + resource_id` 无法由普通 FK 验证目标存在及组织归属；必须由服务端白名单分派校验目标记录、组织/项目和访问权限。强一致的业务关系仍优先使用业务表专用 source_file_id 等 FK。
4. **附件与删除竞态：** 附件创建、最后引用解除、文件删除、恢复和 Worker 清理必须使用同一文件主体行锁协议；只做“先查询引用、再写入”会产生 TOCTOU 竞态。
5. **有效附件定义：** DDL 未包含附件软删除字段，而字段字典有 deleted_at。必须先统一撤销模型，再确定有效引用查询和唯一索引；不得同时混用物理删除与软删除语义。
6. **存储配置生命周期：** 需通过复合约束或服务事务验证 file_storage_objects 所引用的配置属于同组织或平台级；存在对象引用时不得停用/删除配置，配置更新不能使既有对象失去定位能力。
7. **主要副本约束：** 部分唯一索引只能保证最多一个有效主副本；上传完成、迁移切换和故障恢复还需保证至少一个有效主副本，需服务层事务与一致性检查。
8. **文件状态与安全扫描：** DDL 当前没有独立 scan_status；若安全扫描是业务强制门槛，需明确其状态落点和 not_required 策略，不能把文件 available 误当成已完成扫描。
9. **删除重试字段约束：** 需明确 delete_attempt_count、delete_next_retry_at、delete_last_error、delete_lease_until 与对象状态的组合约束、租约领取原子更新、过期回收和退避计算；单有字段不代表 Worker 可靠。
10. **迁移历史删除时间：** 只有能够证明旧记录删除请求时间及当时期限时，才迁移 deleted_at/期限快照；无法证明的历史记录不得按当前 7 天配置倒推，应进入迁移异常清单。
11. **历史文件及附件归属：** 无法证明文件组织、业务对象或物理路径归属的数据进入异常清单；不得根据文件名、路径片段或当前组织推测并挂接。
12. **幂等与并发：** 上传完成、附件创建/解除、删除请求和恢复需要明确幂等键/重复请求结果，并执行并发测试；统一规则由 API-02 细化。

### 16.8 本领域第一轮验收结论

| 工作项 | 当前状态 | 结论与阻断 |
|---|---|---|
| 4 张表职责与 API 资源边界 | 第一轮完成（设计文档） | 文件、物理副本、附件关联、存储配置职责明确 |
| 上传、下载与附件关联 API | 第一轮完成（设计文档） | 服务端校验组织/业务对象权限；不暴露长期凭据或物理定位信息 |
| 七天延迟删除、恢复与物理清理契约 | 第一轮完成（设计文档） | 期限快照、恢复窗口、同一行锁协议、逐副本幂等删除和持续重试保持既有冻结规则 |
| DDL 与字段字典统一 | **未完成，阻断 Schema 冻结** | 四张表字段名、可空性、状态模型、附件撤销和凭据方案存在漂移 |
| 附件多态关系与租户约束 | **未完成，阻断 DDL 冻结** | 目标对象组织归属、存储配置作用域及物理对象配置归属仍需复合约束/服务事务 |
| 上传安全扫描状态 | 待确认/待设计 | 字段字典有 scan_status，DDL 无对应字段；不可静默假定扫描已完成 |
| 删除/附件并发一致性 | **未完成，阻断生命周期实现冻结** | 文件行锁协议、有效引用定义、Worker 与附件创建竞态需工程化并发验收 |
| 历史文件迁移 | 未验收 | 删除时间、组织归属、文件哈希及真实物理路径须有证据；无法证明的数据进入异常清单 |
| Pydantic/OpenAPI/服务/Worker/自动化测试 | 未实施 | 本轮仅为设计文档第一轮，不代表文件服务或物理清理已实现 |

**本轮边界：** API-01 / 0006 第一轮字段核对完成（设计文档层面）。字段字典统一、附件撤销语义、跨组织存储配置约束、扫描状态模型和删除并发机制仍阻断 Schema/API 最终冻结。未执行真实 PostgreSQL DDL、Alembic、文件服务、对象存储、Worker 或自动化测试。


## 17. API-01 逐域字段核对：0007 AI Prompt 模板与版本管理领域

**核对范围：** `0007_ai_prompt_domain` DDL 设计稿、字段字典第四部分（0006～0007）、核心业务规则冻结与 ER 关系模型、现有 AI Task/Attempt API。  
**核对状态：** 第一轮完成（设计文档）；模板、版本、变量、执行快照四类资源的 API 边界已补充。DDL 与字段字典存在系统性漂移，执行快照与 Attempt 的基数/重试复用规则存在文档内冲突，PR-01～PR-07 仍待业务冻结，均阻断 Schema/API 最终冻结。  
**表数量基线：** 0007 仍为 4 张表：`ai_prompt_templates`、`ai_prompt_versions`、`ai_prompt_variables`、`ai_prompt_execution_snapshots`。本轮不新增表。

### 17.1 领域资源与字段映射基线

本轮 API 暂以 0007 DDL 设计稿作为持久化字段映射基线；字段字典冲突只登记，不静默合并。DTO 与数据库字段分离，API 不直接返回 ORM 行、内部 Secret、原始敏感变量、完整内部渲染内容或模型凭据。

| API 资源 | 持久化实体 | 字段职责 |
|---|---|---|
| Prompt 模板 | `ai_prompt_templates` | `organization_id`、`template_key`、`name`、`description`、`scene`、`scope`、`status`、`current_published_version_id`、创建/更新操作者 |
| Prompt 版本 | `ai_prompt_versions` | `template_id`、`organization_id`、`version_number`、System/User Prompt 正文、输出 Schema、模型参数、变更说明、版本状态、发布人/时间 |
| 版本变量 | `ai_prompt_variables` | 所属模板/版本、变量 Key、显示名称、数据类型、必填、默认值、校验 Schema、敏感级别、启用状态和排序 |
| 执行快照 | `ai_prompt_execution_snapshots` | Task/Attempt、模板/版本、来源快照、脱敏变量值、输入/渲染摘要、模型配置与有效参数快照、脱敏元数据 |

模板主体不保存 Prompt 正文；Prompt 正文、输出 Schema 和模型参数属于具体版本。变量定义绑定具体版本，不能仅绑定模板。执行快照记录一次业务执行实际采用的版本与输入上下文，历史快照不得因模板发布指针变化而改变。

### 17.2 Prompt 模板 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/prompt-templates` | 查询可用模板 | 按当前组织权限返回组织模板和可用平台模板；支持 scene、状态及分页过滤；不得允许客户端伪造 organization_id |
| POST `/api/v1/prompt-templates` | 创建组织模板 | 当前组织内授权管理员操作；服务端确定 organization_id 和 scope=organization；平台模板不得通过此端点创建 |
| GET `/api/v1/prompt-templates/{template_id}` | 模板详情 | 返回模板元数据、当前发布版本摘要及可见权限，不返回 Secret |
| PATCH `/api/v1/prompt-templates/{template_id}` | 修改模板元数据 | 仅允许修改名称、描述等主体元数据；不得借此修改 Prompt 正文或版本内容 |
| POST `/api/v1/prompt-templates/{template_id}/disable` | 停用模板 | 阻止新任务选择该模板；历史快照和版本仍可读取 |
| POST `/api/v1/prompt-templates/{template_id}/archive` | 归档模板 | 归档不物理删除版本、变量或执行快照；不得影响历史追溯 |

平台模板的创建、修改、停用、归档必须使用平台管理权限；组织模板操作必须验证 active Membership 和对应组织权限。组织用户不能修改平台模板，也不能通过传入其他 organization_id 越权创建或读取模板。

### 17.3 Prompt 版本与变量 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/prompt-templates/{template_id}/versions` | 版本列表 | 按 version_number 排序，返回版本状态、变更说明、创建/发布时间 |
| POST `/api/v1/prompt-templates/{template_id}/versions` | 创建 Draft | 创建新的 version_number；版本号由服务端在模板行锁事务内分配，客户端不得指定或复用 |
| GET `/api/v1/prompt-versions/{version_id}` | 版本详情 | 返回有权限查看的 Prompt 正文、Schema、模型参数和变量定义；敏感信息按权限控制 |
| PATCH `/api/v1/prompt-versions/{version_id}` | 修改 Draft | 仅 draft 可修改；published/retired 均拒绝原地修改；使用 expected_content_hash 或等价并发条件防止覆盖 |
| GET `/api/v1/prompt-versions/{version_id}/variables` | 查询版本变量 | 变量集合仅属于指定版本；返回敏感级别与校验规则，不返回实际执行值 |
| POST `/api/v1/prompt-versions/{version_id}/variables` | 新增变量 | 仅 draft 可变更；检查 variable_key 唯一、data_type、默认值及 validation_schema |
| PATCH `/api/v1/prompt-variables/{variable_id}` | 修改变量定义 | 仅所属版本为 draft 时允许；不得改变已发布版本变量 |
| DELETE `/api/v1/prompt-variables/{variable_id}` | 删除 Draft 变量 | 仅 draft 可删除；已发布版本变量不可删除 |

版本号唯一约束为 `UNIQUE (template_id, version_number)`。创建版本时必须锁定模板主体并分配下一个版本号，避免并发创建重复版本。Prompt 正文、输出 Schema、模型参数、变量定义快照及 content hash 应在版本发布后不可变；如需调整必须创建新版本。

### 17.4 发布、回滚与预览 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| POST `/api/v1/prompt-versions/{version_id}/publish` | 发布指定版本 | 事务锁定模板主体，校验模板可用、版本归属、Prompt 正文、变量定义、输出 Schema、模型参数及发布权限，再更新当前发布版本指针 |
| POST `/api/v1/prompt-templates/{template_id}/rollback` | 回滚到历史版本 | 请求指定目标 version_id；必须验证目标版本属于该模板且内容完整；回滚只改变发布指针/发布生命周期，不修改历史正文 |
| POST `/api/v1/prompt-versions/{version_id}/preview` | 预览渲染结果 | 不创建正式 AI Task/Attempt，不产生正式执行快照；对输入变量执行相同类型、必填和 Schema 校验；默认不持久化原始敏感输入 |
| GET `/api/v1/prompt-templates/{template_id}/publication` | 查询当前发布状态 | 返回当前发布版本及发布时间；不将当前指针误作历史任务使用版本 |

发布事务建议按以下顺序执行：锁模板主体 → 校验调用者发布权限 → 校验模板状态和目标版本归属 → 校验 Prompt 正文/变量/输出 Schema/模型参数 → 校验内容哈希 → 更新版本发布状态和发布时间/发布人 → 更新模板当前发布版本指针 → 写审计记录 → 提交。并发发布必须串行化。

**回滚语义尚未冻结：** DDL 版本状态包含 draft/published/retired，而文档允许将指针回滚到旧版本，但没有明确旧版本从 retired 恢复为 published 的状态转换、原当前版本如何处理、是否允许回滚到任意历史版本。API 先定义目标版本参数与事务边界，不提前确定这些状态转换。

### 17.5 执行快照与 AI Task/Attempt 关联 API

执行快照属于服务端执行上下文，不开放客户端任意创建、修改或删除快照的通用 CRUD。

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/ai-tasks/{task_id}/prompt-snapshots` | 查询 Task 的 Prompt 快照 | 按当前任务权限返回模板/版本引用、输入摘要、有效参数摘要、创建时间和脱敏状态；敏感原文需额外授权 |
| GET `/api/v1/prompt-execution-snapshots/{snapshot_id}` | 查询指定执行快照 | 验证快照、Task、组织及 Attempt 的归属；默认只返回脱敏数据和摘要 |
| POST `/api/v1/ai-tasks/{task_id}/prompt-preview` | Task 上下文预览 | 仅用于创建正式执行前校验，不启动模型调用；不得改变 Task 已固定的执行上下文 |

正式业务流程（例如需求分析、测试点生成、测试用例生成）创建 AI Task/Attempt 时，由服务端按场景选择模板、固定 Prompt 版本、验证变量并生成快照。不得开放绕过具体业务流程的通用 Task 创建接口。

模板选择建议顺序为：当前组织启用的自定义模板优先，平台默认模板兜底；两者均不可用时拒绝创建执行上下文并返回明确错误。选择结果必须固定到快照，技术重试不得重新读取当前发布指针或重新执行模板优先级选择。组织自定义模板停用后回退平台默认模板的规则沿用 0007 设计建议，但 PR-01/PR-02 仍需正式冻结。

### 17.6 MERGE-01 决策：每个 Attempt 一条独立快照记录（已冻结）

**唯一采用模型：** 每个 Prompt-managed Attempt 对应一条独立的 `ai_prompt_execution_snapshots` 记录。Snapshot 的 `attempt_id` NOT NULL 且 UNIQUE；Attempt 不保存反向 `prompt_snapshot_id`，也不重复保存 `prompt_version_id`。Prompt 版本及执行上下文的唯一权威来源是 Snapshot。

关系示意：

```
AI Task A
  ├── Attempt 1 ── Snapshot S1 (root, source_snapshot_id = NULL)
  ├── Attempt 2 ── Snapshot S2 (source_snapshot_id = S1)
  └── Attempt 3 ── Snapshot S3 (source_snapshot_id = S1)
```

具体规则：

1. 首次 Attempt 创建根快照，`source_snapshot_id=NULL`。
2. 每次技术重试创建新 Attempt 和新 Snapshot 行；新快照的 `source_snapshot_id` 直接指向首次 Attempt 根快照，不指向前一轮重试。
3. 重试快照必须复制根快照的模板 ID、Prompt 版本 ID、脱敏变量值、渲染 Prompt 哈希、规范化输入哈希、模型配置快照、有效执行参数和脱敏元数据；这些上下文必须一致，不重新读取模板发布指针、不重新渲染输入、不重新选择模板或模型参数。
4. 每次 Attempt 的状态、错误、请求/响应快照、耗时和 Usage 独立保存；上下文相同不意味着模型响应或 Usage 相同。
5. Snapshot 通过 `(organization_id, ai_task_id, attempt_id)` 复合外键引用同组织同 Task 的 Attempt；`source_snapshot_id` 通过同组织同 Task 的复合自引用指向根快照。
6. 0003 `ai_task_attempts` 增加候选键 `UNIQUE (organization_id, task_id, id)`；不增加 `prompt_snapshot_id` 或重复的 `prompt_version_id`。
7. Prompt-managed Attempt 的创建、Snapshot 创建、Task 当前 Attempt 指针更新和可靠入队记录按统一事务提交。数据库唯一约束保证每个 Attempt 最多一条快照，服务事务保证新 Attempt 至少一条。
8. 用户主动重新生成创建新的业务 Task 和新的根快照，不引用旧 Task 的 Snapshot。
9. 历史 Attempt 若缺乏可验证 Prompt 证据，不补造 Snapshot，也不得将当前 Prompt 版本冒充历史执行版本。

此决策统一替代本节此前 A/B 两方案讨论，以及 0007 中“Attempt 共享同一 Snapshot 行”的旧表述。0003 仍 6 张表、0007 仍 4 张表，不新增表。

**尚未完成的工程验收：** 复合外键/自引用约束、快照不可变保护、根快照上下文复制一致性触发器或等价服务事务、并发重试、旧历史迁移和自动化测试仍须实施；不因设计决策冻结而视为代码或数据库已完成。

### 17.7 敏感变量与快照读取边界

1. `normal` 变量可按业务权限保存经必要过滤的值；`sensitive` 变量必须按场景脱敏或只保存受控引用；`secret` 变量不得以明文写入快照、日志或审计摘要。
2. `input_snapshot`、`variable_values_snapshot`、Prompt 正文及渲染内容均可能包含商业机密或个人信息；普通任务读取权限不自动等于敏感快照原文读取权限。
3. API 默认返回输入/渲染摘要、字段脱敏状态和 redaction metadata，不返回 Secret、访问令牌或完整原始敏感输入。
4. `input_hash`、`rendered_prompt_hash` 和参数 hash 仅用于一致性校验，不是访问控制机制。
5. 预览接口不得将敏感原始输入写入持久化执行快照；如未来需要保存预览审计，应只保存操作者、模板/版本、时间和脱敏摘要。
6. 历史快照被 Task、Attempt、审核或审计引用时不得因模板停用/归档而不可读；保留期限与敏感原文加密规则仍待 PR-05/PR-06 冻结。

### 17.8 错误码建议

| 错误码 | HTTP | 使用场景 |
|---|---:|---|
| `PROMPT_TEMPLATE_NOT_FOUND` | 404 | 模板不存在或调用者无权访问 |
| `PROMPT_TEMPLATE_DISABLED` | 409 | 模板已停用，不能用于新执行 |
| `PROMPT_TEMPLATE_ARCHIVED` | 409 | 模板已归档，不能用于新执行 |
| `PROMPT_VERSION_NOT_FOUND` | 404 | 版本不存在或无权访问 |
| `PROMPT_VERSION_CONFLICT` | 409 | 版本状态/内容哈希与修改前提不一致 |
| `PROMPT_VERSION_IMMUTABLE` | 409 | 尝试修改已发布或已退役版本 |
| `PROMPT_VERSION_NOT_PUBLISHABLE` | 409 | 版本校验未通过或不满足发布条件 |
| `PROMPT_VERSION_TEMPLATE_MISMATCH` | 422 | 目标版本不属于指定模板 |
| `PROMPT_VARIABLE_INVALID` | 422 | 变量类型、默认值或 Schema 不合法 |
| `PROMPT_REQUIRED_VARIABLE_MISSING` | 422 | 缺少必填变量 |
| `PROMPT_RENDER_FAILED` | 422 | 模板渲染失败或占位符不匹配 |
| `PROMPT_OUTPUT_SCHEMA_INVALID` | 422 | 输出 JSON Schema 无效 |
| `PROMPT_MODEL_PARAMETERS_INVALID` | 422 | 模型参数不符合允许范围 |
| `PROMPT_SNAPSHOT_NOT_FOUND` | 404 | 快照不存在或无权访问 |
| `PROMPT_SNAPSHOT_IMMUTABLE` | 409 | 尝试修改/删除已创建的执行快照 |
| `PROMPT_SNAPSHOT_ATTEMPT_MISMATCH` | 409 | 快照与 Task/Attempt 归属不一致 |
| `PROMPT_SENSITIVE_DATA_FORBIDDEN` | 403 | 当前调用者无权读取敏感快照内容 |
| `PROMPT_DEFAULT_UNAVAILABLE` | 409 | 组织模板和平台默认模板均不可用于新执行 |

### 17.9 DDL 与字段字典漂移登记（未修复，阻断 Schema 冻结）

| 对象 | 0007 DDL 设计稿 | 字段字典第四部分 | 结论 |
|---|---|---|---|
| `ai_prompt_templates` | `template_key VARCHAR(120)`、`name VARCHAR(160)`、`scene VARCHAR(80)`、`scope`、`status`、`current_published_version_id`、created_by/updated_by | `template_key VARCHAR(128)`、`display_name VARCHAR(255)`、`scenario VARCHAR(64)`、`is_enabled`、`published_version_id`、`archived_at`；缺 scope/status/created_by/updated_by | 名称、长度、场景字段、生命周期模型、发布指针和操作者字段不一致；AUTH-06 要求的四个历史操作者外键策略须同步正式 DDL/字典 |
| `ai_prompt_versions` | DDL 使用 `organization_id`、`system_prompt NOT NULL`、`status`、`change_summary`、发布/创建人；未定义字典中的全部快照字段 | 字典使用 `system_prompt NULL`、`version_status`、`change_summary`、`variable_schema`、`content_hash`；未列 organization_id | 正文可空性、状态字段名、组织冗余及版本内容快照/hash字段存在漂移 |
| `ai_prompt_variables` | `organization_id`、`template_id`、`prompt_version_id`、`is_sensitive`、`is_active`、`sort_order`；data_type VARCHAR(30) | `template_version_id`、`sensitivity_level`、`display_order`；data_type VARCHAR(32)；无 organization_id/template_id/is_active | 版本归属表达、敏感级别枚举/字段、启用状态、排序和长度不一致；复合归属 FK 设计不能直接互换 |
| `ai_prompt_execution_snapshots` | `organization_id`、`ai_task_id`、必填 `attempt_id`、`template_id`、`prompt_version_id`、`variable_values`、`rendered_prompt_hash`、`input_snapshot_hash`、`model_config_snapshot`、`execution_parameters`、`redaction_metadata` | `organization_id`、`ai_task_id`、`prompt_template_id`、`prompt_version_id`、`input_snapshot`、`input_hash`、`effective_parameters`、`effective_parameters_hash`、`variable_values_snapshot`、`snapshot_status`；无 attempt_id/rendered_prompt_hash/model_config_snapshot/redaction_metadata | 字段集合、命名、模型配置快照、Attempt 归属及状态模型明显漂移；同时与重试复用基数冲突 |

本轮不修改字段字典、不静默合并字段，也不新增第五张表。字段统一时必须逐项决定：模板生命周期用 status 还是 is_enabled/archived_at；模板发布指针字段名；版本 status 与 version_status；system_prompt 可空性；content_hash/variable_schema 是否进入最终 DDL；变量表采用复合归属字段还是单版本 FK；sensitivity_level 与 is_sensitive 的统一表达；快照字段命名/状态/Attempt 关系和哈希定义。

### 17.10 DDL 约束与跨领域缺口

1. **模板发布指针循环 FK：** 必须使用 `(template_id, id)` 复合唯一键确保当前发布版本属于当前模板；循环外键需在两张表创建后补充。不能只引用版本 ID。
2. **模板作用域：** platform 必须与 organization_id NULL 同时成立，organization 必须与非 NULL organization_id 同时成立；平台模板与组织模板分别建立部分唯一索引，避免 NULL 唯一性漏洞。
3. **版本/变量归属：** 变量必须属于指定模板的指定版本；版本、变量的 organization_id/template_id 冗余字段必须由复合 FK 或服务事务保证一致。平台级 NULL 作用域不得被普通复合 FK 的 NULL 行为误判为已验证。
4. **Task/Attempt 归属：** 快照的 Task、Attempt 必须属于同一组织，Attempt 必须属于该 Task；0003 需要提供相应复合唯一键/FK，且与本节 17.6 的快照基数方案一致。
5. **快照模板/版本归属：** `(template_id,prompt_version_id)` 必须指向同一模板版本；快照的 organization_id、Task 组织及模板作用域必须通过明确规则验证。
6. **版本不可变：** API 拒绝修改不能代替数据库保护；正式实施需通过受控写入权限、trigger 或等价数据库机制阻止 published/retired 内容和变量定义被更新/删除，并测试并发发布。
7. **版本号并发：** 在模板主体行锁事务内分配版本号，唯一约束作为最终防线；并发创建不得产生重复序号。
8. **变量定义双重保存：** `ai_prompt_variables` 与版本 `variable_schema` 同时存在时，必须冻结唯一权威来源及发布时一致性校验，不能出现变量表已改、版本快照未改的漂移。
9. **内容哈希：** 明确 content_hash 的规范化输入范围、编码、算法和重算时机；渲染 Prompt、输入快照和有效模型参数的 hash 需分别定义，不能混为一个 hash。
10. **发布与回滚状态：** 必须明确旧当前版本在新版本发布后是否 retired、回滚时目标版本如何恢复可发布/当前状态、并发发布锁顺序和审计快照。
11. **执行快照不可变：** 快照创建后不允许覆盖模板/版本/输入/参数/脱敏元数据；保留期限和敏感原文加密策略待冻结。
12. **旧历史执行迁移：** 旧任务没有真实 Prompt 版本证据时不得将当前版本冒充历史版本；可标记 legacy_unversioned，但该状态应置于迁移映射/审计元数据，不能伪造 Prompt 版本或执行快照。
13. **历史操作者外键：** 模板 created_by/updated_by、版本 created_by/published_by 均允许 NULL，正式 DDL 需按 AUTH-06 使用 ON DELETE RESTRICT；逻辑删除 User 后保留历史操作者 UUID。
14. **平台模板复制与覆盖：** 组织能否复制平台模板、平台升级是否影响组织模板、覆盖选择与停用回退规则必须由 PR-01/PR-02 等业务决策冻结。
15. **预览与审计：** 预览是否写审计、审计保存哪些摘要、是否执行模型调用及敏感输入保留规则必须明确；预览不能隐式创建正式 Task/快照。

### 17.11 待业务冻结事项（沿用 0007 PR-01～PR-07）

| 编号 | 待冻结事项 | 当前建议/缺口 | 对 API/DDL 的影响 |
|---|---|---|---|
| PR-01 | 平台模板与组织模板覆盖/复制规则 | 组织优先、平台兜底；组织复制平台模板后独立维护尚待确认 | 模板创建、选择和权限 |
| PR-02 | 平台模板升级、停用及回滚 | 不自动覆盖组织模板；回滚旧版本但版本状态转换未定义 | 发布指针、状态机、选择回退 |
| PR-03 | 变量定义权威来源 | 变量表作为编辑来源、版本 variable_schema 作为发布快照；发布一致性机制待确认 | 版本/变量双重存储与校验 |
| PR-04 | 普通技术重试模型参数 | 建议完全复用原有效参数，不允许重试偷偷切换 | Attempt/快照基数与幂等 |
| PR-05 | 敏感输入持久化 | 建议只存脱敏内容和外部引用；是否允许加密原文待确认 | 快照 DTO、加密和权限 |
| PR-06 | Prompt 快照保留期限 | 按审计和客户部署要求确定 | 清理策略、数据保留和引用保护 |
| PR-07 | Prompt 发布审批 | 第一版建议权限控制，是否需要独立审批流程待确认 | 发布 API、角色权限、审计流程 |

上述事项在业务确认前保持待决，不视为已冻结；任何未确认决策均阻断对应 Schema/API 最终冻结。

### 17.12 本领域第一轮验收结论

| 工作项 | 当前状态 | 结论与阻断 |
|---|---|---|
| 4 张表职责与 API 资源边界 | 第一轮完成（设计文档） | 模板、版本、变量、执行快照职责明确 |
| 模板/版本/变量管理 API | 第一轮完成（设计文档） | Draft 可编辑、发布版本不可变、变量绑定具体版本 |
| 发布、回滚与预览 API | 第一轮完成（设计文档） | 已定义事务边界；回滚状态转换和 PR-01～PR-07 尚未冻结 |
| Prompt 执行快照追溯 API | 第一轮完成（设计文档） | 服务端创建、默认脱敏读取；每个 Prompt-managed Attempt 一条独立快照行，技术重试新建行并指向根快照 |
| DDL 与字段字典统一 | **未完成，阻断 Schema 冻结** | 四张表字段名、字段集合、可空性、状态和约束存在系统性漂移 |
| 技术重试快照模型 | **已解决（设计层面）** | 每 Attempt 独立快照行；技术重试复制根快照上下文并以 source_snapshot_id 指向根快照；工程约束和自动化测试待实施 |
| 跨领域租户与版本归属约束 | **未完成，阻断 DDL 冻结** | 模板/版本/变量/Task/Attempt/快照复合归属约束需统一 |
| 发布/回滚状态机及变量快照权威来源 | 待业务冻结/待设计 | retired 回滚、变量表与 variable_schema 一致性未完全定义 |
| 敏感快照与保留期限 | 待业务冻结 | 加密原文、脱敏、审计和保留期限未冻结 |
| Pydantic/OpenAPI/服务/Worker/自动化测试 | 未实施 | 本轮仅完成设计文档第一轮，不代表 Prompt 管理与执行快照已实现 |

**本轮边界：** API-01 / 0007 第一轮字段核对完成（设计文档层面）。字段字典统一、快照与 Attempt 基数、跨领域复合约束、发布/回滚状态机及 PR-01～PR-07 仍阻断最终冻结。0007 仍为 4 张表；未执行真实 PostgreSQL DDL、Alembic、Prompt 管理服务、执行快照写入、权限审计或自动化测试。


## 18. API-01 逐域字段核对：0008 操作审计、AI 使用量与系统配置领域

**核对范围：** 0008 DDL 设计稿、字段字典第五部分、0003 `ai_usage_records` DDL/API、核心业务规则第十章及现有 API 目录。  
**核对状态：** 第一轮完成（设计文档）；审计查询、组织配置、用户偏好、平台配置及 AI 使用量查询 API 边界已补充。0008 DDL 与字段字典存在字段级漂移；0003 Usage DDL/字典/API 字段也不一致；审计必记事件、保留策略、配置历史/审批及多租户约束仍有待冻结，阻断最终 Schema/API 冻结。  
**表数量基线：** 0008 新增 4 张表：`audit_logs`、`organization_settings`、`user_preferences`、`system_settings`。`ai_usage_records` 继续复用 0003，禁止在 0008 重复建表。

### 18.1 领域职责与边界

| 资源 | 权威数据源 | 粒度与职责 |
|---|---|---|
| 操作审计 | `audit_logs` | 一次重要业务/系统操作；记录操作者、组织、动作、目标、结果和追踪信息 |
| AI 使用量 | 0003 `ai_usage_records` | 一次真实模型调用；记录模型、Token、费用、币种、耗时和调用来源 |
| Task 执行事件 | 0003 `ai_task_events` | AI Task 生命周期时间线；不替代操作审计或 Usage |
| 组织配置 | `organization_settings` | 组织级业务默认值和允许覆盖的配置 |
| 用户偏好 | `user_preferences` | 用户个人 UI/交互偏好，不承载权限、安全、计费配置 |
| 平台配置 | `system_settings` | 平台级运行配置和全局默认值 |

一个 Attempt 可以有多次真实模型调用，因此可以关联多条 Usage；技术重试发生新的真实模型调用时追加新 Usage。Usage 只能服务端追加，客户端不得创建、修改或删除 Token、成本、模型或调用记录。Usage 不是财务结算账本。

审计日志不是需求/测试点/用例版本历史，也不是 AI Task Event。审计只记录关键操作摘要和结果，不复制完整业务正文、Prompt 输入、文件内容或敏感请求体。

### 18.2 操作审计 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/audit-logs` | 查询当前授权范围的审计记录 | 支持 action、actor_user_id、resource_type、resource_id、result、request_id、correlation_id、task_id、时间范围及游标分页；组织范围从已验证上下文派生 |
| GET `/api/v1/audit-logs/{audit_log_id}` | 查询单条审计记录 | 验证平台/组织审计权限；返回脱敏 metadata |

约束：

1. 不开放 POST/PATCH/DELETE 审计日志通用接口。审计记录只能由受信任服务端业务流程追加；修改、归档、清理只能由独立维护流程按保留策略执行。
2. 普通组织审计查询必须验证 active Membership 和独立审计读取权限；普通项目读取权限不自动授予组织全量审计权限。
3. 平台级审计记录允许 organization_id 为 NULL，只能由平台审计权限查询；组织查询不得包含 NULL 组织记录。
4. 关键操作失败、拒绝和部分成功也应按审计策略记录；不得将审计写入失败的关键操作错误地报告为成功。
5. 高风险业务变更若要求强制审计，业务变更和审计 INSERT 应在同一数据库事务内提交；若异步投递，必须另行设计可靠 Outbox/补偿。
6. metadata 仅允许白名单字段和脱敏摘要；禁止密码、验证码、Cookie、Session/Access/Refresh Token、API Key、Secret、对象存储凭据、完整 Prompt/模型输入、完整文件内容。
7. 审计查询本身是否需要写入审计，以及如何避免查询审计导致无限递归，纳入 AU-04 冻结。

### 18.3 AI 使用量查询 API（复用 0003）

0003 已有 API 目录，本节统一其使用量管理边界，不创建重复路由或数据表：

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/ai/tasks/{task_id}/usage` | 查询 Task Usage | 校验 Task 组织归属；稳定排序和分页 |
| GET `/api/v1/ai/attempts/{attempt_id}/usage` | 查询 Attempt Usage | 验证 Attempt 属于当前组织及其 Task；允许多条调用记录 |
| GET `/api/v1/ai/usage` | 组织级用量查询 | 需要独立 usage/billing read 权限；支持项目、Task、Attempt、Provider、模型、scene、时间范围和分页 |

Usage DTO 暂按 0003 DDL/API 白名单：组织、Task、Attempt、Provider/Model 非敏感摘要、模型名称快照、调用类型、Token 分类、成本、币种、延迟、request_id、usage_source、created_at。密钥、Secret、完整请求/响应正文不得出现在 DTO。组织/项目/用户范围从 Task/Attempt 真实归属派生，不能依赖客户端过滤参数授权。

费用使用 NUMERIC 定点数；币种随金额返回，不同币种不得直接相加。历史费用不得随当前 Model Config 价格变化而覆盖。若要求可审计复算，需保存调用时价格快照或价格版本关联；当前 0003 DDL 尚缺明确价格快照（AIU-01 待冻结）。provider、estimated、manual 等来源必须区分，估算数据不得伪装成真实 Provider 用量。

### 18.4 组织配置 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/organizations/{organization_id}/settings` | 查询当前组织允许查看的配置 | 仅返回当前组织授权可见键；敏感值返回脱敏状态/Secret 引用摘要 |
| GET `/api/v1/organizations/{organization_id}/settings/{setting_key}` | 查询单项配置 | 服务端确认配置键允许组织管理/读取 |
| PUT `/api/v1/organizations/{organization_id}/settings/{setting_key}` | 创建或替换单项配置 | 请求含 setting_value 和可选 expected_updated_at/version；服务端确定 organization_id/updated_by |
| DELETE `/api/v1/organizations/{organization_id}/settings/{setting_key}` | 删除组织覆盖项 | 仅对明确允许删除并回退平台默认值的配置键开放 |

写入必须验证 active Membership、配置管理权限、setting_key 注册表、JSON Schema、配置分类和可覆盖范围。配置更新和对应审计记录应在同一事务中完成。组织配置不得覆盖平台强制安全策略、认证策略、权限模型或计费边界；未知配置键默认拒绝。

### 18.5 用户个人偏好 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/users/me/preferences` | 查询当前用户偏好 | 仅访问当前 Session 对应 User；无记录时返回经确认的应用默认值 |
| PUT `/api/v1/users/me/preferences` | 创建或整体更新偏好 | 仅允许 theme、language、timezone、density 和白名单 preferences；不接受 user_id、角色、权限或 Secret |

theme 仅允许 system/light/dark；density 仅允许 comfortable/compact。timezone 使用 IANA 名称，不得根据 IP 强制覆盖用户选择。preferences 必须通过白名单和版本化 Schema 校验，不得存权限、Token、API Key、安全策略或组织业务数据。用户只能修改自己的偏好；组织管理员不得通过普通组织设置强制覆盖用户主题。

### 18.6 平台系统配置 API

| Method / Path | 用途 | 请求/响应边界 |
|---|---|---|
| GET `/api/v1/admin/system-settings` | 查询平台配置 | 仅平台配置读取权限；敏感值只返回脱敏状态或 Secret 引用 |
| GET `/api/v1/admin/system-settings/{setting_key}` | 查询单项平台配置 | 不回显 Secret 明文 |
| PUT `/api/v1/admin/system-settings/{setting_key}` | 修改平台配置 | 仅平台管理员/对应权限；校验 is_editable、Schema、部署级覆盖和生效策略；写入审计 |

`is_editable=false` 的配置不能通过普通管理 API 修改。平台配置变更必须校验平台权限、配置键注册表和 Schema；不得由普通组织管理员访问或修改。部署级环境变量/密钥注入和不可覆盖的安全基线优先于数据库平台配置。配置更新后按类别执行缓存失效，并明确即时生效或仅新任务生效。

### 18.7 配置解析优先级与安全边界

不得把“平台 → 组织 → 用户”理解为所有键都能逐层覆盖。有效配置由注册表按类别决定：

| 配置类别 | 有效值来源 |
|---|---|
| UI 主题、密度等个人体验偏好 | 用户偏好优先，平台默认兜底 |
| 语言、时区 | 用户偏好可覆盖允许的默认值 |
| AI Provider/模型和业务生成参数 | 组织允许的配置覆盖平台默认；用户偏好不得覆盖 |
| Session、安全、权限、计费及强制策略 | 平台/部署安全基线；组织和用户不可覆盖 |
| 平台功能开关 | 平台决定；组织只能在明确授权范围内覆盖 |
| Secret/凭据 | 外部 Secret Manager 或加密引用；普通 JSON 配置不存明文 |

每个配置键必须有注册的类型、Schema、可修改范围、敏感等级、覆盖策略、生效范围和审计要求。is_sensitive 只是分类标记，不等于加密已实现；is_editable 不能代替端点权限检查。

### 18.8 DDL 与字段字典漂移登记（未修复，阻断 Schema 冻结）

| 对象 | 0008 DDL 设计稿 | 字段字典第五部分 | 结论 |
|---|---|---|---|
| `audit_logs` 操作者类型 | actor_type VARCHAR(30)，user/system/worker/api | VARCHAR(32)，user/system/service/worker | api 与 service 语义不一致；长度和枚举需统一 |
| `audit_logs` 操作结果 | result VARCHAR(20)，success/failure | VARCHAR(32)，success/failure/denied/partial | 字典包含 denied/partial，DDL 未覆盖 |
| `audit_logs` 资源字段 | resource_type NOT NULL VARCHAR(80)，resource_id VARCHAR(128) | resource_type NULL VARCHAR(64)，resource_id UUID NULL | 必填性、长度和资源 ID 类型冲突；多态资源不能假设均为 UUID |
| `audit_logs` 请求追踪 | request_id VARCHAR(128)、task_id UUID | request_id、correlation_id，缺 task_id | DDL 缺 correlation_id；字典缺 task_id |
| `audit_logs` 来源字段 | ip_address INET | source_ip INET | 命名不一致 |
| `audit_logs` 摘要/metadata | metadata JSONB NOT NULL；无 summary | summary TEXT、metadata JSONB NULL | 摘要字段缺失，metadata 可空性冲突 |
| `audit_logs` 索引 | organization/time、actor/time、resource/time、action/time、request_id | 另有 correlation_id 索引 | 缺 correlation_id 索引；需复核 task_id 检索索引 |
| `organization_settings` | setting_key VARCHAR(160)、value_type VARCHAR(30)、is_sensitive | setting_key VARCHAR(128)、value_type VARCHAR(32)，无 is_sensitive | 长度冲突；敏感标记仅 DDL 存在 |
| `organization_settings` 索引 | UNIQUE(org,key)，INDEX(org,updated_at DESC) | UNIQUE(org,key)，INDEX(org,key) | 普通索引不一致；需检查冗余 |
| `user_preferences` | theme/language/timezone/density 长度 20/20/80/20；preferences NOT NULL | 16/16/64/16；preferences NULL | 长度和 JSON 可空性冲突 |
| `user_preferences` 字段集合 | 无 date_format、sidebar_collapsed | 有 date_format、sidebar_collapsed | 字典字段未进入 DDL |
| `user_preferences` 默认值 | timezone Asia/Taipei；preferences NOT NULL | timezone UTC；preferences NULL | 默认时区和可空性冲突 |
| `system_settings` | setting_key VARCHAR(160)、value_type VARCHAR(30)、is_editable | setting_key VARCHAR(128)、value_type VARCHAR(32)，无 is_editable | 长度冲突；is_editable 字典缺失 |
| `system_settings` 索引 | UNIQUE(setting_key)，INDEX(updated_at DESC) | UNIQUE(setting_key)，INDEX(setting_key) | 唯一索引已覆盖 setting_key 前缀；需复核冗余索引 |

本轮不修改 DDL 或字段字典。字段统一时必须确认：审计 actor_type/result 枚举、resource_type/resource_id 空值与类型、request_id/correlation_id/task_id、ip_address/source_ip、summary/metadata 空值、组织配置敏感标记、用户偏好日期格式/侧栏字段、时区默认值、平台 is_editable，以及冗余索引。

### 18.9 0003 AI Usage DDL/字典/API 差异与结构阻断

0008 字段字典的 Usage 复核字段不能覆盖或重建 0003。现有差异包括：

- DDL 使用 provider/model name snapshot；字典要求 model_code_snapshot。
- DDL 的 cached_input_tokens、reasoning_tokens 为 NOT NULL DEFAULT 0；字典 cached_tokens nullable 且未完整列出 reasoning_tokens。
- DDL 使用 input_cost/output_cost/total_cost；字典使用单一 cost_amount。
- DDL 使用 latency_ms；字典使用 duration_ms。
- DDL 有 usage_source 等字段；字典另列 usage_status、request_count 等字段，语义需统一。
- DDL 分别引用 Task 与 Attempt，但尚未保证 Attempt 属于同一 Task；Provider 与 Model 的作用域/归属也需复合约束。
- 当前 DDL 未保存调用时价格快照，历史费用可审计复算能力不足。

API 暂按 0003 DDL 白名单映射，不复制字段字典中的冲突字段。最终统一必须同步 0003 DDL、字段字典、API DTO、Pydantic 模型、统计查询和迁移测试。

### 18.10 跨领域约束与不可变性缺口

1. **审计组织与 Task 归属：** audit_logs 同时具有 organization_id 与 task_id 时，必须保证 Task 属于该组织；不能只用 task_id 单列 FK。平台级事件和系统事件需定义 NULL 组织/操作者组合规则。
2. **审计操作者：** actor_user_id 可为空（system/worker/service），非空时 FK 使用 ON DELETE RESTRICT；不能因 User 物理删除级联删除审计记录。组织/平台配置 updated_by 也需保留历史操作者。
3. **组织配置修改人：** 普通成员修改时，服务层验证 Membership active 且拥有该配置键写权限，不能只验证 users.id 存在。
4. **审计追加保护：** 数据库运行账号不应拥有普通 UPDATE/DELETE 权限；维护清理使用独立身份和可审计流程。哈希链/外部不可变存储由 AU-02 决策。
5. **配置 Schema 注册表：** JSONB setting_key 必须映射后端版本化 Schema、数据类型、敏感等级、允许作用域、覆盖策略和生效范围；未知键默认拒绝。
6. **配置更新并发：** 使用 expected_updated_at/版本条件防止覆盖；配置更新、缓存失效事件和强制审计须保证一致性，缓存失效失败要可重试。
7. **Secret 生命周期：** is_sensitive 不是加密机制；凭据使用外部 Secret Manager 或加密引用，API 不回显密文，审计只记引用/轮换摘要。
8. **用户偏好删除：** User 逻辑删除时按同一事务清理偏好；偏好可随 User 物理删除 CASCADE，但 audit_logs 必须 RESTRICT 保留。
9. **Usage 归属：** organization_id、task_id、attempt_id、provider_id、model_config_id 必须彼此一致；Attempt 必须属于同 Task，Model 必须属于记录的 Provider 和允许的组织作用域。
10. **历史 Usage 不可变：** Usage 只能追加；价格/模型配置变化不能改写既有调用成本；费用更正采用追加式调整/独立修正机制。
11. **审计/Usage 保留与分区：** 确定保留期限、归档/清理流程、分区键及分区表约束；不能把“未来可分区”当作当前 DDL 已实现。

### 18.11 待业务冻结事项（沿用 0008）

| 编号 | 待冻结事项 | 当前建议/缺口 | 对 API/DDL 的影响 |
|---|---|---|---|
| AU-01 | 审计日志保留期限 | 按部署类型、客户合同和合规要求配置 | 查询边界、归档/清理和存储成本 |
| AU-02 | 哈希链/外部不可变存储 | 第一版数据库权限隔离+追加式记录；增强防篡改待决定 | DDL、Worker、完整性验证 |
| AU-03 | 审计日志分区 | 按写入量和保留期限评估 | 分区键、索引、唯一性和 FK 限制 |
| AU-04 | 必须强制审计的业务操作 | 登录失败、权限变更、发布、删除、配置变更等优先；最终清单待确认 | 服务事务、Outbox、失败补偿和测试 |
| US-01 | 用户时区默认值 | DDL Asia/Taipei 与字典 UTC 冲突 | DDL default、API 默认值、初始化数据 |
| US-02 | 组织是否强制主题 | 当前建议不覆盖用户主题选择 | 配置覆盖和偏好 API |
| OR-01 | 组织配置版本历史 | 第一版可由审计追踪；是否保存配置历史快照待定 | 更新模型、审计元数据、回滚能力 |
| OR-02 | 组织配置审批 | 第一版不强制引入审批流 | 写 API、状态机和权限 |
| SY-01 | 系统配置灰度生效 | 高风险配置可后续增加 | 配置版本、生效 API |
| SY-02 | Secret 管理方式 | 优先外部 Secret 管理；密钥轮换策略待定 | 配置 DTO、密钥引用和部署要求 |
| AIU-01 | Token 价格历史/价格快照 | 建议记录调用时价格快照 | Usage DDL、费用复核和报表 |
| AIU-02 | 多币种展示与结算 | 存储 ISO 4217 币种；换算规则待定 | 汇总 API、汇率来源和统计时点 |

上述事项尚未被用户确认前保持待决，不得将建议写成已冻结；未确认事项继续阻断相关 Schema/API 最终冻结。

### 18.12 本领域第一轮验收结论

| 工作项 | 当前状态 | 结论与阻断 |
|---|---|---|
| 审计日志查询 API | 第一轮完成（设计文档） | 只读、权限过滤、脱敏和追踪字段已定义 |
| AI Usage 查询 API | 第一轮完成（设计文档） | 复用 0003；一个 Attempt 多条 Usage；字段冲突阻断最终统一 |
| 组织配置 API | 第一轮完成（设计文档） | 配置键注册、Schema 校验、权限和审计事务边界已定义 |
| 用户偏好 API | 第一轮完成（设计文档） | 仅当前用户读写，UI 偏好与权限/安全配置分离 |
| 平台系统配置 API | 第一轮完成（设计文档） | 平台权限、is_editable、Secret 脱敏和部署级覆盖已定义 |
| 0008 DDL 与字段字典统一 | **未完成，阻断 Schema 冻结** | 四张表均有字段命名、长度、可空性、默认值或字段集合差异 |
| 0003 Usage 字段统一 | **未完成，阻断 Usage DTO/Schema 冻结** | 成本、Token、模型快照、耗时、状态及归属约束不一致 |
| 审计必记清单与保留/防篡改 | 待业务冻结 | AU-01～AU-04 未确认 |
| 配置历史/审批/灰度/Secret | 待业务冻结 | OR-01/02、SY-01/02 未确认 |
| 价格快照和多币种规则 | 待业务冻结 | AIU-01/02 未确认 |
| Pydantic/OpenAPI/服务/审计写入/报表/自动化测试 | 未实施 | 本轮仅完成设计文档第一轮，不代表审计或配置服务已实现 |

**本轮边界：** API-01 / 0008 第一轮字段核对完成（设计文档层面）。0008 仍为 4 张新表；0003 `ai_usage_records` 继续复用，不重复建表。DDL/字典字段统一、Usage 归属复合约束、审计保留/防篡改、配置变更可靠审计和 AU/US/OR/SY/AIU 待决事项仍阻断最终冻结。未执行真实 PostgreSQL DDL、Alembic、审计写入服务、配置管理服务、Usage 报表、Pydantic/OpenAPI 生成或自动化测试。


## 19. API-01 全领域合并核验记录（0001～0008）

**核验分支：** `release/v2.0.0`  
**核验日期：** 2026-12-02  
**核验范围：** 0001～0008 DDL 设计稿、字段字典第一至第五部分、全库字段约束总矩阵、最终 ER 第九部分、最终业务规则第十部分、核心业务规则、阶段 0 审查清单及本 API 契约第 11～18 节。  
**核验结论：** 八个领域第一轮 API 字段核对均已完成；全领域合并核验发现并修正了部分文档基线残留。MERGE-01 已完成设计层面决策与文档同步，剩余 MERGE-02～MERGE-13 共 12 项仍阻断。**API-01 当前不能标记为最终冻结或验收通过，阶段 0 仍不得进入阶段 1。**

### 19.1 当前全库表数量基线（统一为 54 张）

经逐一读取 0001～0008 DDL 设计稿及 ER 第九部分，当前目标表数量为：

| 迁移领域 | 表数 | 核验结果 |
|---|---:|---|
| 0001 身份与组织 | 10 | 与 DDL 一致 |
| 0002 项目与需求 | 6 | 与 DDL 一致 |
| 0003 AI 平台与任务 | 6 | 与 DDL 一致 |
| 0004 测试点 | 11 | 含 `ai_task_regeneration_sources` |
| 0005 测试用例 | 9 | 与 DDL 一致 |
| 0006 文件存储 | 4 | 与 DDL 一致 |
| 0007 AI Prompt | 4 | 与 DDL 一致 |
| 0008 审计与系统配置 | 4 | Usage 继续复用 0003，不重复建表 |
| **合计** | **54** | **当前有效设计基线** |

已修正文档残留：
- 全库字段字典第六部分原写 53 张、0004 写 10 张，已更新为 54 张、0004 写 11 张，并补入 `ai_task_regeneration_sources`。
- 最终业务规则第十部分原写 48/47 张、文件删除 24 小时建议，已更新当前基线为 54 张，并以已确认的 7 天可配置规则覆盖旧建议。
- ER 第九部分、0004 DDL、0003～0004 字段字典第二部分及阶段 0 后续修订记录已使用 54 张/0004 11 张。
- 54 张是设计目标表数，不代表数据库已建成或迁移已执行。

### 19.2 API 路径与版本前缀一致性

全局 API 规范在第 2.1 节规定版本化路径前缀为 `/api/v1`。此前第 14～18 节部分资源端点只写相对路径，容易被误读为无版本路由。本次已将第 14～18 节中明确列出的 HTTP 方法路径统一补全为 `/api/v1/...`。

约束：
1. 新增 API 端点必须完整写出 `/api/v1`，不得混用相对路径和完整路径。
2. 第 13 节的 `POST /ai/tasks` 是“禁止开放通用 Task 创建接口”的反例，不是可实现路由；真实业务创建入口仍由各业务域提供。
3. 所有资源查询仍必须从认证 Session 和已验证的组织上下文派生租户范围；客户端传入 organization_id 不能作为授权依据。
4. 路径统一仅修正文档表达，不代表 OpenAPI 文件或服务路由已经生成。

### 19.3 跨领域关键关系与剩余阻断清单

| 编号 | 严重级别 | 跨领域问题 | 当前结论与必须完成事项 |
|---|---|---|---|
| MERGE-01 | **已解决（设计层面）** | Prompt Snapshot 与 Attempt 基数冲突 | 已统一为每个 Prompt-managed Attempt 一条独立 Snapshot 行；技术重试创建新快照行并复制根快照上下文，source_snapshot_id 直接指向首次 Attempt 根快照。Attempt 不保存反向 prompt_snapshot_id/prompt_version_id；0003/0007 DDL、字段字典、ER 与 API 已同步。真实数据库约束、事务、触发器及自动化测试仍待实施。 |
| MERGE-02 | **部分完成，仍阻断** | 全库多租户复合外键与租户作用域矩阵 | 已新增字段字典第十一部分，覆盖 54 张表、T0～T7 作用域模式、候选键、复合 FK、平台 NULL-safe 触发器、多态引用例外、ON DELETE 与 Alembic 顺序；0001/0003/0004/0005/0006/0007/0008 领域补充已盘点。仍需将矩阵逐项落实到最终 DDL/字段字典并解决 MERGE-10 字段命名差异；0004 batch-task 已有 project_id 与项目级复合 FK 设计，0005 的 task_id/ai_task_id、version_id/test_case_version_id 仍需统一；0006 多态附件已补目标删除/组织迁移反向保护设计；仍需将保护触发器/服务事务纳入最终 DDL 并执行 PostgreSQL 约束/并发/负向测试。 |
| MERGE-03 | **阻断** | AI Task/Attempt/Usage/Provider/Model 归属约束不完整 | 0003 已明确 Attempt 与 Task 同组织、Usage 每次真实模型调用一条、Attempt 可有多条 Usage、Provider/Model 必须一致；仍需落地 Attempt→Task、Attempt→Model/Provider、Usage→Attempt/Task/Model/Provider 的复合约束，并保证 Model 属于 Provider、组织或平台作用域正确。Usage 不得对 attempt_id 加 UNIQUE。 |
| MERGE-04 | **阻断** | AI 调度可靠性字段与 API 行为尚未闭环 | 0003 的 Worker lease、heartbeat、timeout、retry、redelivery、Transactional Outbox、Task current_attempt_id 等仍有缺口。业务 API 创建 Task、批次关联、队列投递必须原子可靠；不得只靠进程内回调或客户端轮询弥补。 |
| MERGE-05 | **阻断** | 需求分析结果、Job、文档当前指针与问题门禁必须一致 | Job 固定绑定组织/项目/文档/版本；一个 Job 最多一条最终 Analysis；只有最新成功完成 Analysis 切换 current pointer。测试点生成只读取当前有效 Analysis，且该 Analysis 所有 Open Questions 的最新 revision 必须全部为 confirmed；pending/rejected/deferred/needs_more_information 均阻断。必须由服务端在一致性事务/锁协议下校验，不得由前端过滤或只检查问题总数。 |
| MERGE-06 | **阻断** | 测试点审核策略与测试用例审核策略不可混用 | 0004 测试点已有 Validator、AI Reviewer、多人确认、人工审核及项目级发布门禁；0005 测试用例仍有 Reviewer 确认参与者/轮次、候选状态派生和发布资格等未决项。严禁将 0004 的全员通过规则或三个项目审核策略字段直接套用到 0005。 |
| MERGE-07 | **阻断** | 版本指针和版本级状态必须保持归属一致 | 需求文档 current_version/current_analysis、测试点 current_history、测试用例 current_version、Prompt current_published_version 均需复合归属约束；测试点状态汇总必须与 history 一对一。任何新版本不得继承旧版本 Validator/Reviewer/人工审核结果。循环外键必须安排分阶段创建，不能以删约束解决迁移顺序。 |
| MERGE-08 | **阻断** | 文件多态附件和删除并发保护尚未成为数据库/服务闭环 | file_attachments 的 target_type/target_id 无法用普通 FK 保证目标存在及租户一致，必须有按类型分派的服务校验或明确关系表。文件附件创建、解除关联、pending_delete、恢复和 Worker 物理删除必须统一锁定 stored_files 行；pending_delete 后禁止新附件；7 天期限快照与逐物理副本删除重试规则必须保留。 |
| MERGE-09 | **阻断** | Usage 成本审计字段未统一 | 0003 DDL 与字段字典在模型快照、cached/reasoning Token、input/output/total cost vs cost_amount、latency_ms vs duration_ms、usage_source/status 等字段上有差异；当前 DDL 缺调用时价格快照。需统一币种、十进制精度、价格版本/快照、estimated 与 provider 真实用量区分，历史成本不可因价格更新而重写。 |
| MERGE-10 | **阻断** | DDL 与字段字典系统性漂移 | 0001 身份字段、0003 Usage、0004 新增审核/校验/状态/来源关系、0005 Validator/Reviewer、0006 文件字段、0007 Prompt 字段、0008 审计与配置字段均存在已登记差异。需建立唯一字段主表，逐字段确定名称、类型、长度、NULL、默认值、枚举、唯一键、FK、索引和删除策略；不得只改 API DTO 掩盖数据库差异。 |
| MERGE-11 | **阻断** | 审计记录不可篡改与关键操作事务可靠性未验收 | audit_logs 必须追加式写入、普通业务账号禁止 UPDATE/DELETE；操作者历史外键 RESTRICT；关键业务变更与强制审计同事务或使用可靠 Outbox。审计保留期限、分区、哈希链/外部不可变存储仍待业务冻结。 |
| MERGE-12 | **阻断** | 配置覆盖和 Secret 安全策略仍需注册表化 | platform/org/user 不是所有配置都可覆盖的通用优先级链。每个 setting_key 必须声明 Schema、敏感等级、可编辑权限、允许作用域、覆盖策略和生效范围；is_sensitive 不等于加密，is_editable 不等于授权。缓存失效、并发更新和审计必须一致。 |
| MERGE-13 | **阻断** | 历史数据迁移证据不足 | 旧 SQLite 16 张表需逐表真实盘点、字段/索引/记录数/文件哈希核验；无法证明归属的审核、校验、确认、Prompt 历史不得绑定当前版本或伪造操作者/时间。迁移异常清单与恢复/对账流程需验收。 |

### 19.4 各领域的合并边界

| 领域 | 合并核验的权威规则 | 不得发生的跨域误用 |
|---|---|---|
| 0001 身份/组织 | Membership active、User active、角色权限与 Owner 事务保护；历史操作者外键保留 | 不得因 User 删除级联删除审计、审核、确认历史 |
| 0002 项目/需求 | 文档版本自动成为 current；Analysis Job 固定版本；仅最新成功 Analysis 切换 current；问题最新 revision 全 confirmed 才放行 | 不得把 AI Reviewer approved 当作需求问题 confirmed |
| 0003 AI 平台/任务 | Job、Task、Attempt 三层；技术 retry 只新建 Attempt；Usage 每次真实调用一条 | 不得把用户主动重新生成当技术 retry；不得把 Usage 与 Task Event 混用 |
| 0004 测试点 | 一个历史版本多来源；人工修改自动新版本+Validator 入队；四状态维度分离；项目审核策略 fail-closed | 不得把主体生命周期状态当版本审核状态；不得绕过版本发布门禁 |
| 0005 测试用例 | 选点保存精确历史快照；Candidate 与 Version 分离；所有校验/审核记录绑定精确版本 | 不得直接复用 0004 的项目审核策略、确认轮次或发布门禁 |
| 0006 文件 | 文件元数据/物理对象/业务附件三层分离；默认 7 天延迟删除可配置 | 不得把逻辑删除当物理删除；不得忽略附件引用并发 |
| 0007 Prompt | 模板/不可变版本/变量/执行快照分离；技术 retry 固定 Prompt/输入/有效参数 | Snapshot 与 Attempt 基数已按每 Attempt 一行冻结；复合 FK/根快照复制一致性仍待工程验收 |
| 0008 审计/配置 | 审计与 Task Event/版本历史分离；组织配置、用户偏好、平台配置分权 | 不得让用户偏好覆盖安全/权限/计费策略；不得在 API 或日志回显 Secret |

### 19.5 API-01 字段和契约一致性检查

当前八个领域均有第一轮 API 设计，但尚未形成一份由字段字典和 DDL 共同约束的最终 DTO 主表。下一轮统一字段时，每个 API 字段必须归入以下一种来源：
- 数据库持久化字段；
- 服务端派生字段；
- 请求命令字段（不直接映射数据库）；
- 只读快照/脱敏字段；
- 游标/追踪/并发控制元数据。

必须特别核对：
1. 请求 DTO 不得允许客户端写入 organization_id、actor_user_id、created_by、审核人、Task 状态、Attempt 编号、Usage 成本或发布资格等服务端权威字段。
2. PATCH 必须有明确部分更新语义；版本化资源需使用 expected_current_* 或 If-Match，冲突返回稳定错误码。
3. 异步创建响应必须明确 task_id、job_id、batch_id、初始状态、事件查询/订阅地址和幂等键语义。
4. 错误码在全局目录唯一；同一业务阻断不得在不同领域使用互相矛盾的 HTTP 状态和错误码。
5. 所有组织级资源先验证 Session、Membership active、权限，再执行对象归属校验；不得以资源 ID 是否存在泄露其他租户数据。
6. 所有 API 的 OpenAPI Schema、Pydantic 模型、服务层校验和数据库约束必须有自动化一致性测试。

### 19.6 当前已确认规则与仍待冻结事项

**必须保留的已确认规则：**
- 只有当前有效 Analysis 的所有 Open Questions 最新 revision 均为 `confirmed` 才允许生成测试点；`pending`、`rejected`、`deferred`、`needs_more_information` 均阻断。
- 需求文档新版本自动成为当前版本，不提供手动回退旧版本为当前版本。
- 只有最新成功完成的 Analysis 切换 current pointer；失败/取消/未完成不得切换。
- 技术重试只新增 Attempt；用户主动重新生成创建新的业务 Task，并保存来源追溯。
- 同一测试点主体在同一用例批次只能选一个历史版本。
- 测试点人工修改自动新建版本并同事务创建 Validator queued 记录。
- 测试点项目审核策略未配置 fail-closed；必需环节必须通过；发布资格按指定历史版本实时派生。
- 文件删除默认 7 天且可配置；删除请求固化期限快照，配置修改不追溯既有请求。
- 只有 `confirmed` 才算需求问题已解决；其他状态均阻断测试点生成。

**仍待冻结或工程验收的事项：**
- MERGE-01 已完成设计决策；待真实 PostgreSQL 复合外键、快照不可变/复制一致性保护、事务并发和自动化测试验收。
- 0005 Reviewer 确认轮次、参与者固定、重复确认/撤销与候选状态派生；不得挪用 0004 规则。
- 0005 是否存在任何发布动作/发布资格，以及其独立业务策略；当前不得假定存在。
- 0003 Outbox、Worker lease/heartbeat、timeout、retry/redelivery、Task current_attempt_id。
- 0003 Usage 价格快照、多币种汇总与估算用量的审计口径。
- 0006 文件扫描门禁、附件撤销语义、跨组织物理去重与物理副本完整性。
- 0007 PR-01～PR-07：平台模板覆盖/复制升级、变量权威来源、重试参数、敏感输入保存、快照保留期限、发布审批。
- 0008 AU-01～AU-04、US-01～US-02、OR-01～OR-02、SY-01～SY-02、AIU-01～AIU-02。
- 0001～0008 DDL/字段字典统一、完整复合外键矩阵、Pydantic/OpenAPI 生成、真实服务和自动化测试。

### 19.7 API-01 合并核验验收结论

| 验收项 | 状态 | 说明 |
|---|---|---|
| 0001～0008 领域第一轮 API 核对 | 完成（文档） | 八个领域章节已存在 |
| 全库目标表数量与 0004 表清单 | 已修正文档残留 | 当前 54 张；仍需正式 DDL 生成前机器校验 |
| API 路径版本前缀 | 已修正文档表达 | 第 14～18 节补齐 /api/v1；尚未生成 OpenAPI/路由 |
| 跨领域业务边界 | 已核对并登记 | 明确 Task/Attempt、Analysis 门禁、版本审核、文件、Prompt、审计边界 |
| Prompt Snapshot 基数 | **设计层面已通过** | 每个 Prompt-managed Attempt 一条快照行；重试新建行并复制根快照上下文；工程约束与测试待实施 |
| 全库字段字典与 DDL 一致性 | **未通过，阻断** | MERGE-10 |
| 多租户复合外键与平台级作用域 | **未通过，阻断** | MERGE-02/MERGE-03 |
| API DTO/Pydantic/OpenAPI 完整一致性 | 未实施 | 仍需统一字段主表与自动化校验 |
| 旧 SQLite 迁移核验 | 未完成 | MERGE-13 |
| 服务、Worker、审计、配置与自动化测试 | 未实施/未验收 | 不能以设计文档完成替代工程验收 |

**最终结论：API-01 全领域合并核验第一轮完成（文档层面），但 API-01 不通过最终冻结验收。** 当前工作应继续留在阶段 0；先解决 MERGE-02～MERGE-13 中的结构与业务阻断，完成字段主表、复合外键矩阵和待决事项确认，再进入正式 OpenAPI/Pydantic 生成与工程验收。不得开始生产 DDL 或进入阶段 1。

## 20. MERGE-02：全库多租户复合外键矩阵

### 20.1 核验发现

对 0001～0008 共 54 张目标表逐域核对后，确认：Membership/Invitation 已补角色作用域触发器设计；AI Event/Usage 已改为同 Task Attempt 复合 FK；Provider/Model/Storage Config/Prompt 资产的 NULL 作用域不能仅依赖默认 MATCH SIMPLE 复合 FK；test_point_batch_tasks 已补 project_id 与项目级复合 FK；0005 测试用例九表已补字段级复合 FK 矩阵，仍需逐项校验字段字典与可执行 DDL；audit_logs.task_id 已补组织复合归属设计；文件附件为多态引用。

### 20.2 统一规则

- 组织级关系使用 (organization_id,parent_id) 复合 FK；项目级关系进一步包含 project_id；版本/审核/校验/确认必须包含精确父主体 ID。
- User 是全局身份。历史操作者使用 User FK + RESTRICT；只有业务要求当前组织成员资格时才额外引用 Membership。
- 平台资源 organization_id NULL 不等于免校验。可空作用域采用单列 ID FK + CHECK + NULL-safe 触发器（IS NOT DISTINCT FROM）；不得依赖默认 MATCH SIMPLE。
- 可选 Attempt 引用必须整组全空或全有效；两个独立 FK 不等于同一 Task 归属证明。
- 多态资源引用明确为 FK 例外，必须由类型触发器或同事务服务校验。

### 20.3 产物与状态

已在全库 ER 第九部分新增第十八章，覆盖 54 张表逐领域关系、候选键、NULL 作用域、删除策略和 Alembic 顺序；并同步修订 0001、0003、0004、0006、0007、0008 的 DDL 设计补充及相关字段字典。

**MERGE-02：部分完成，仍阻断。** 已新增字段字典第十一部分作为 54 张表跨领域矩阵；仍需逐项将候选键/FK/触发器纳入正式 DDL 与字段字典，并完成真实 PostgreSQL 约束、并发和跨租户负向测试后才能关闭。


### 20.4 本轮 MERGE-02 矩阵产物

新增文件：字段字典第十一部分《全库多租户复合外键与租户作用域矩阵（MERGE-02）》。该文件覆盖 0001～0008 共 54 张目标表，明确 T0～T7 约束模式、全局身份与 Membership 区别、平台 NULL-safe 作用域、父候选键、精确父主体引用、可选复合列组、ON DELETE 与 Alembic 创建顺序。该矩阵是设计审查产物，不代表所有条目已进入最终 CREATE TABLE/ALTER TABLE 脚本。

**仍未关闭的关键集成点：** 0002 current_version/current_analysis 循环复合 FK；0004 test_point_batch_tasks.project_id 与来源关系；0005 九表字段级候选键/FK 与可选 AI Attempt 引用；0006 多态附件目标白名单完整性；0003/0007 NULL-safe 触发器并发保护；所有 FK 的实际 PostgreSQL 可创建性和历史数据 VALIDATE。
