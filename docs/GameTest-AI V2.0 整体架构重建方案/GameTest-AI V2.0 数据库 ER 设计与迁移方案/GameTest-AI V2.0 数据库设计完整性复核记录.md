# GameTest-AI V2.0 数据库设计完整性复核记录

> **复核基线分支：** `release/v2.0.0`  
> **目标表数量：** 48 张（数量已冻结）  
> **当前用途：** 记录数据库设计完整性复核结论、差异和待处理事项。  
> **范围约束：** 本记录只登记复核结果，不代表已修改原始 ER、DDL、迁移脚本或数据库。

---

## 1. 复核规则

每完成一个模块，立即更新本文件，再进入下一个模块。后续复核应优先检查新发现的问题和跨模块冲突，不重复讨论已经冻结的架构决策。

问题分类：

- **清单缺口：** 正式目标表名称或数量无法从基线证据确认。
- **字段遗漏：** 已确认业务规则，但正式字段模型未表达。
- **关系约束不足：** 外键、唯一性、组织隔离或一致性约束表达不足。
- **文档同步缺口：** 原始 ER、迁移方案与后续冻结基线不一致。
- **迁移映射缺口：** 旧数据到新模型的映射不符合已确认规则。
- **实现阶段待细化：** 设计方向已确认，需在 DDL、事务或迁移实现阶段落实。
- **待决策：** 现有材料不足以确定，需要用户作出新的业务决策。

状态含义：

- **已确认：** 有已冻结规则或明确基线支持。
- **待同步：** 设计决策已确认，但原始设计/迁移文档需要同步。
- **待细化：** 规则方向已知，字段或实现细节尚未完成。
- **待核实：** 当前证据不足，不能作为正式结论。
- **待决策：** 需要新的业务决策。

---

## 2. 48 张目标表清单与进度

| 模块 | 目标数量 | 当前核对状态 |
|---|---:|---|
| 身份、组织与权限 | 10 | 已复核关系；仍有 2 个表名待核实 |
| 项目与需求 | 6 | 已复核 |
| AI 平台与任务 | 6 | 已复核 |
| 测试点管理 | 5 | 待复核 |
| 测试用例与审核 | 9 | 待复核 |
| 文件存储与关联 | 4 | 待复核 |
| AI Prompt 管理 | 4 | 待复核 |
| 操作审计与系统配置 | 4 | 待复核 |
| **合计** | **48** | **已完成 3 个模块的第一轮复核** |

### 2.1 已能确认名称的表

**身份、组织与权限（目前直接确认 8/10）：**

1. `users`
2. `organizations`
3. `memberships`
4. `roles`
5. `permissions`
6. `role_permissions`
7. `user_sessions`
8. `organization_invitations`

身份模块剩余 2 张表名尚无可靠证据。不得根据数量或常见设计自行补名；须继续从正式基线、其他设计文档或迁移/代码证据核实。

**项目与需求（6/6）：**

- `projects`
- `requirement_documents`
- `requirement_document_versions`
- `requirement_analyses`
- `requirement_analysis_jobs`
- `requirement_question_resolutions`

**AI 平台与任务（6/6）：**

- `ai_providers`
- `ai_model_configs`
- `ai_tasks`
- `ai_task_attempts`
- `ai_task_events`
- `ai_usage_records`

**测试点管理（5/5）：**

- `test_point_batches`
- `test_points`
- `test_point_histories`
- `test_point_sources`
- `test_point_batch_tasks`

**测试用例与审核（9/9）：**

- `test_case_generation_batches`
- `test_case_batch_points`
- `test_case_candidates`
- `test_case_versions`
- `test_case_validations`
- `test_case_review_records`
- `test_case_manual_reviews`
- `test_case_review_confirmations`
- `test_case_generation_batch_tasks`

**文件存储与关联（4/4）：**

- `stored_files`
- `file_storage_objects`
- `file_attachments`
- `file_storage_configs`

**AI Prompt 管理（4/4）：**

- `ai_prompt_templates`
- `ai_prompt_versions`
- `ai_prompt_variables`
- `ai_prompt_execution_snapshots`

**操作审计与系统配置（4/4）：**

- `audit_logs`
- `organization_settings`
- `user_preferences`
- `system_settings`

> 除身份模块外，其余模块的名称来自当前已确认的目标清单；模块级关系和字段仍需逐项复核。身份模块缺失的两个名称未补猜，因此当前可明确列名的目标表为 46 张。

---

## 3. 已冻结的跨模块架构约束

以下是复核时必须遵守的既有决策，不在模块复核中重复发起业务讨论：

1. 目标表总数固定为 48 张；不得因复核发现字段或关系缺口而擅自新增表。
2. 组织级业务表必须有非空 `organization_id`；跨表关联应使用组织维度的复合约束，防止跨组织引用。
3. 用户身份独立于组织；用户可加入多个组织，并在不同组织具有不同角色。
4. 一个组织允许存在多个 Owner；不得设置“每个组织只能有一个 Owner”的唯一约束。
5. 最后一个有效 Owner 不得被删除、禁用或降权；并发保护属于事务/实现约束。
6. 需求文档主体与版本分离；历史版本保留，分析结果绑定精确文档版本。
7. `requirement_analysis_jobs` 保留独立业务 Job，与 `ai_tasks` 一对一；Job 管业务生命周期，AI Task 管统一执行，Attempt 管技术重试（ARCH-001）。
8. 一个业务批次可以关联多个 AI Task；通过已冻结的批次任务关联表表达，不得把批次与 Task 固定为一对一。
9. AI Task、Attempt、业务批次必须区分：自动重试、用户主动重试、用户主动重新生成具有不同语义。
10. Usage Record 按一次实际模型调用记录，并归属具体 Attempt。
11. Prompt Execution Snapshot 必须能追溯到具体执行 Attempt；保留执行时 Prompt 版本/内容快照。
12. 数据库循环外键可通过 Alembic 分阶段迁移添加；不得为了避免循环依赖而删除已确认的当前版本/当前分析指针。

---

## 4. 模块复核记录

## 4.1 身份、组织与权限（10 张）

**状态：** 第一轮关系与约束复核已完成；清单名称仍有缺口。

### 已确认结论

- User 独立于 Organization；用户可加入多个组织，并在不同组织拥有不同角色。
- Membership 表示 User 与 Organization 的成员关系。
- Organization 允许多个 Owner。
- 组织创建者成为 Owner；Owner 可邀请成员；成员接受邀请后建立 Membership。
- 第一版固定角色包括 Owner、Admin、Test Lead、Tester、Viewer。
- 权限通过权限码控制，业务代码不应硬编码角色名称。
- Role 可涉及系统预置角色和组织范围角色；作用域需要在字段层清楚表达。
- 已确认的候选唯一性约束：
  - `users.email`
  - `organizations.slug`
  - `memberships(organization_id, user_id)`
  - `roles(code)`（需结合系统/组织作用域设计，不能不加区分地全局唯一）
  - `permissions(code)`
  - `role_permissions(role_id, permission_id)`

### 问题登记

| 编号 | 问题 | 分类 | 状态 |
|---|---|---|---|
| AUTH-01 | 身份模块目标 10 张，目前只能从现有材料直接确认 8 个名称 | 清单缺口 | 待核实 |
| AUTH-02 | Role 的系统/组织作用域需要字段级明确 | 字段遗漏/待细化 | 待细化 |
| AUTH-03 | Role 与 Permission 的作用域一致性需约束 | 关系约束不足 | 待细化 |
| AUTH-04 | 最后一个有效 Owner 的并发保护需落实 | 实现阶段待细化 | 已确认规则，待实现细化 |
| AUTH-05 | 邀请生命周期字段尚需完整核对 | 字段遗漏 | 待细化 |
| AUTH-06 | Session 撤销及失效机制尚需完整核对 | 字段遗漏 | 待细化 |

### 后续设计核对要求

- `memberships(organization_id, user_id)` 唯一。
- 不限制一个组织只能有一个 Owner。
- 最后一个有效 Owner 的保护必须具备事务级并发控制。
- 邀请接受后建立 Membership。
- `role_permissions` 需要联合唯一/联合主键，并校验两端外键和作用域一致性。
- `user_sessions` 至少核对 `user_id`、`token_hash`、`expires_at`，以及撤销、失效机制。
- 不因 AUTH-01 的清单缺口新增表或猜测表名。

---

## 4.2 项目与需求（6 张）

**状态：** 第一轮关系、版本指针和迁移规则复核已完成。

### 已确认结论

- `projects` 属于 Organization；组织级业务记录应以 `organization_id` 隔离。
- 需求文档主体与版本分离；每次更新创建新版本，不覆盖历史版本。
- `requirement_documents.current_version_id` 指向当前文档版本。
- `requirement_document_versions.current_analysis_id` 指向该版本当前有效分析。
- `requirement_analyses` 必须保留 `document_id` 和 `document_version_id`，并保持 `organization_id`、`project_id`、`document_id`、`document_version_id` 之间一致。
- 分析绑定精确文档版本。
- `requirement_analysis_jobs` 是独立业务实体，与 `ai_tasks` 一对一，`ai_task_id` UNIQUE。
- 分析结果持久化与 Job 完成状态必须同事务提交。
- 两组循环指针外键可以通过 Alembic 后续迁移分阶段添加。
- 旧 Job 迁移必须保留 Job，不能直接转换成 AI Task + Attempt 而丢失业务实体。

### 迁移规则

- 旧 documents 按 `project_id + document_key` 分组。
- 每条旧文档记录创建一个新版本；旧 ID 映射到新版本 ID。
- 当前版本取最大未删除版本；保留旧 `is_active` 原值。
- 旧 analyses 按 `document_id` 分组，按 `created_at DESC, rowid DESC` 选取当前有效记录；保留旧 `is_active`。
- Job 保留独立业务实体，并建立与 AI Task 的关系。

### 问题登记

| 编号 | 问题 | 分类 | 状态 |
|---|---|---|---|
| REQ-01 | 原始 ER 未完整表达文档当前版本指针 | 文档同步缺口 | 待同步 |
| REQ-02 | 原始 ER 未完整表达版本当前分析指针 | 文档同步缺口 | 待同步 |
| REQ-03 | 原始 ER 的分析实体缺少 `document_id` | 字段遗漏 | 待同步 |
| REQ-04 | 原始 ER 未完整表达独立 Job 与 AI Task 一对一关系 | 关系表达不足 | 待同步 |
| REQ-05 | 旧迁移映射将 Job 直接转成 Task + Attempt，违反 ARCH-001 | 迁移映射缺口 | 待修正 |
| REQ-06 | 循环指针外键的 Alembic 分阶段迁移顺序需写明 | 实现阶段待细化 | 待细化 |
| REQ-07 | 问题确认记录的唯一性、状态及处理历史语义需字段级核对 | 字段/约束待细化 | 待细化 |

---

## 4.3 AI 平台与任务（6 张）

**状态：** 第一轮生命周期和跨模块关系复核已完成；原始 ER 与冻结规则存在多处同步差异。

### 已确认结论

- Provider 与 Model Config 为一对多；两者均需考虑组织作用域。
- AI Task 管统一执行生命周期；Attempt 管单次技术执行和重试。
- 自动重试保留原业务批次和 AI Task，新增 Attempt。
- 用户主动重试失败任务保留原批次、原任务及输入/Prompt 版本，创建新的执行 Attempt，并记录重试来源。
- 用户主动重新生成创建新的业务批次和 AI Task，保留旧批次及结果。
- Usage Record 对应一次实际模型调用，归属具体 Attempt。
- Prompt Execution Snapshot 关联具体 Attempt；一个 Attempt 可关联多个 Snapshot。
- 普通重试默认沿用原执行快照；用户主动重新生成时按新任务配置生成快照。
- 一个业务批次允许关联多个 AI Task，使用 `test_point_batch_tasks`、`test_case_generation_batch_tasks` 关联。

### 问题登记

| 编号 | 问题 | 分类 | 状态 |
|---|---|---|---|
| AI-01 | Provider 与 Model Config 的组织作用域一致性约束未完整表达 | 关系约束不足 | 待细化 |
| AI-02 | Task 幂等键的作用域及唯一性未明确 | 约束待细化 | 待细化 |
| AI-03 | Attempt 对实际模型配置的追溯关系需明确 | 字段/关系遗漏 | 待细化 |
| AI-04 | Attempt 编号唯一性及重试来源需明确 | 约束待细化 | 待细化 |
| AI-05 | Task Event 是否关联具体 Attempt 尚需核对 | 关系待细化 | 待核实 |
| AI-06 | 原始 ER 将 Usage 直接关联 Task；冻结规则要求关联 Attempt | 文档关系冲突 | 待同步 |
| AI-07 | Usage 的 Token、耗时、成本及调用结果字段需完整核对 | 字段遗漏 | 待细化 |
| AI-08 | Usage 与 Model Config 的追溯关系未在原始 ER 完整表达 | 文档关系遗漏 | 待同步 |
| AI-09 | Usage 的 `user_id` 是否纳入正式字段需回查冻结基线 | 待决策/待核实 | 待核实 |
| AI-10 | Prompt Execution Snapshot 与 Attempt 的执行关系未在原始 ER 完整表达 | 跨模块关系遗漏 | 待同步 |
| AI-11 | 原始 ER 在业务批次表直接保存单个 `ai_task_id`，与一批次多 Task 规则冲突 | 文档关系冲突 | 待同步 |

### 后续设计核对要求

- 核对 `(organization_id, task_id, attempt_no)` 唯一性及复合外键。
- 核对 Task 与 Attempt 各自状态机，避免把业务状态和技术执行状态混为一体。
- 明确模型配置历史追溯方式，不能只依赖可变的 Provider/Model 字符串。
- 核对 Usage 是否做到每次实际调用一条记录，并关联具体 Attempt。
- 核对 Prompt Snapshot 的 Attempt 归属、快照内容及敏感信息保护。
- 原始 ER 的批次关系应与两张批次任务关联表一致。

---

## 5. 复核变更日志

| 轮次 | 模块 | 记录结果 |
|---|---|---|
| 01 | 身份、组织与权限 | 完成第一轮关系复核；AUTH-01～AUTH-06 登记 |
| 02 | 项目与需求 | 完成第一轮关系及迁移规则复核；REQ-01～REQ-07 登记 |
| 03 | AI 平台与任务 | 完成第一轮生命周期及跨模块关系复核；AI-01～AI-11 登记 |

---

## 6. 当前边界与下一步

- 本记录是复核问题台账，不是正式 ER 修订版。
- 当前未修改原始 ER、DDL、迁移脚本或数据库。
- 所有待同步项应在后续设计修订阶段统一或按模块修订，并在修订后回查本记录关闭问题。
- 未经证据确认的表名、字段、唯一性和业务规则不得自行补造。
- 下一模块：**测试点管理（5 张表）**。重点核对测试点多来源、历史记录、批次任务关联、组织隔离、状态与审核/生成流程的一致性。
