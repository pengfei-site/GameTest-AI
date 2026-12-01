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
| 身份、组织与权限 | 10 | 10/10 表名已核实；第二轮问题处理中 |
| 项目与需求 | 6 | 已复核 |
| AI 平台与任务 | 6 | 已复核 |
| 测试点管理 | 5 | 已复核 |
| 测试用例与审核 | 9 | 已复核 |
| 文件存储与关联 | 4 | 已复核 |
| AI Prompt 管理 | 4 | 已复核 |
| 操作审计与系统配置 | 4 | 已复核 |
| **合计** | **48** | **已完成 8 个模块的第一轮复核** |

### 2.1 已列入本复核 48 张目标表清单的表名

**身份、组织与权限（10/10）：**

1. `users`
2. `organizations`
3. `memberships`
4. `roles`
5. `permissions`
6. `role_permissions`
7. `user_sessions`
8. `email_verification_tokens`
9. `password_reset_tokens`
10. `organization_invitations`

10 张表名已通过身份模块 DDL 草案、全库字段字典和最终设计基线交叉确认。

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
- `test_case_reviewer_confirmations`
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

> 除 `requirement_analysis_jobs` 外，其余目标表名称可在当前模块设计或全库清单中找到依据。该表已列入本复核记录的 48 张目标表及 ARCH-001 规则，但尚未出现在 47 张全库清单和当前 0002 DDL 的建表定义中；因此不能表述为 48 张表均已完成正式设计交叉确认。该差异登记为 REQ-08。

### 2.2 与当前正式设计文件的交叉核对

本节记录目标清单与模块设计之间的实际差异，避免把本复核记录中的目标表清单误当成所有正式设计文件均已同步。

| 核对项 | 当前证据 | 复核结论 |
|---|---|---|
| 目标表总数 | 本记录按 48 张统计；全库字段字典第六部分仍标注 47 张，0002 模块按 5 张统计 | 48 张作为本记录当前目标基线；须通过 REQ-08 将第 48 张表补入正式清单及设计文件 |
| 需求分析 Job | 本记录列出 `requirement_analysis_jobs`；当前 0002 DDL 仅定义 projects、requirement_documents、requirement_document_versions、requirement_analyses、requirement_question_resolutions 五张表 | 独立 Job 表尚未在 0002 DDL 落地，不能标记为正式设计已闭环 |
| Reviewer 确认表名 | 当前 0005 DDL 使用 `test_case_reviewer_confirmations`；全库 47 张清单仍使用 `test_case_review_confirmations` | 以当前 0005 领域设计名称为准，待同步全库清单，见 TC-08 |
| Prompt 执行快照 | 当前 0007 已包含 `attempt_id`，但同时声明 `UNIQUE (attempt_id)` | 字段已关联 Attempt，但唯一约束与“一 Attempt 多 Snapshot”冲突，见 PR-03 |
| Session User 外键 | 当前 0001 DDL 的 `user_sessions.user_id` 使用 `ON DELETE RESTRICT` | 与保留 Session 历史及 User UUID 的方案 A 一致；本记录中早期 CASCADE 冲突描述已更新 |

---

## 3. 已冻结的跨模块架构约束

以下是复核时必须遵守的既有决策，不在模块复核中重复发起业务讨论：

1. 目标表总数固定为 48 张；不得因复核发现字段或关系缺口而擅自新增表。
2. 组织级业务表必须有非空 `organization_id`；跨表关联应使用组织维度的复合约束，防止跨组织引用。
3. 用户身份独立于组织；用户可加入多个组织，并在不同组织具有不同角色。
4. 一个组织允许存在多个 Owner；不得设置“每个组织只能有一个 Owner”的唯一约束。
5. 最后一个有效 Owner 不得被删除、禁用或降权；有效 Owner 定义为 Membership 状态为 `active`、所属 User 账户状态为 `active` 且当前角色为 Owner；并发保护属于事务/实现约束。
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

**状态：** 第一轮关系与约束复核已完成；AUTH-01 已解决，10/10 张表名均有正式设计资料依据。

### AUTH-02 第二轮处理结论

- **用户已确认：** 采用平台级与组织级双作用域 Role 模型。
- `roles.organization_id IS NULL` 表示平台级角色；非 NULL 表示组织级角色。
- 平台级角色使用 `is_system = TRUE`；组织级角色使用 `is_system = FALSE`。
- 平台级角色通过 `UNIQUE (code) WHERE organization_id IS NULL` 保证编码唯一；组织级角色通过 `UNIQUE (organization_id, code) WHERE organization_id IS NOT NULL` 保证组织内编码唯一。
- 第一版五种固定角色继续作为平台预置角色；第一版暂不开放组织自定义角色管理界面，但保留数据模型扩展能力。
- 字段级设计和全库字段字典已有双作用域方向；`0001_identity_organization` DDL 草案仍需补齐 `organization_id`、`is_system` 默认值/约束及两条部分唯一索引。**本次只更新复核记录，未修改正式 DDL 或字段级设计文件。**

### AUTH-03 第二轮处理结论

- **用户已确认：** `permissions.scope` 定义为 `organization` / `platform` 两类，并采用 Role 与 Permission 的作用域分配规则。
- `permissions` 作为全局权限目录，新增 `scope` 字段；`organization` 表示组织业务权限（例如 `project.create`），`platform` 表示平台管理权限。
- 五种平台预置业务角色（Owner、Admin、Test Lead、Tester、Viewer）只允许关联 `organization` 权限；组织自定义角色只允许关联 `organization` 权限；真正的平台管理角色只允许关联 `platform` 权限。
- Role 的作用域与 Permission 的作用域是两个独立维度：平台预置角色定义不意味着其自动拥有平台运维权限。
- `role_permissions` 必须强制校验 Role 与 Permission 的 scope 组合合法，不能仅依赖前端或普通服务层约定；具体数据库/受控写入实现方式待 DDL 与实现阶段细化。
- **本次只更新复核记录，未修改正式 ER、字段级设计、DDL、迁移脚本或数据库。**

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
| AUTH-01 | 身份模块 10 张目标表的名称缺口已通过 `0001_identity_organization` DDL 设计（第 13～26 行）、全库字段字典（身份领域第 3.8～3.10 节）及 47 张目标表清单（第 15～40 行）交叉确认；缺失表为 `email_verification_tokens`、`password_reset_tokens` | 清单缺口 | 已解决 |
| AUTH-02 | 已确认采用平台级与组织级双作用域 Role 模型：`organization_id IS NULL` 表示平台角色，非 NULL 表示组织角色；平台角色 `is_system=TRUE`，组织角色 `is_system=FALSE`；平台 `code` 全局唯一、组织内 `(organization_id, code)` 唯一，使用两条部分唯一索引 | 字段/约束设计 | 已确认，待同步 |
| AUTH-03 | 已确认 `permissions.scope` 使用 `organization` / `platform` 两类；五种平台预置业务角色及组织自定义角色只关联组织权限，真正的平台管理角色只关联平台权限；`role_permissions` 需强制校验作用域组合，具体约束实现待细化 | 关系约束不足 | 已确认，待同步 |
| AUTH-04 | 已确认有效 Owner 定义：Membership 为 `active`、所属 User 为 `active`、当前角色为 Owner；保护范围覆盖角色降级、成员移除/停用、用户账户停用/删除等影响入口，且账户停用/删除需检查该用户所属的全部组织 | 定义已确认；并发与入口实现待细化 | 已确认规则，待实现细化 |
| AUTH-05 | 已确认有效待处理邀请唯一性、重新发送策略、默认 7 天有效期、四态状态机、已有 Membership 的接受处理规则、字段命名/补充方案、状态与时间字段一致性规则，以及并发控制与事务边界方案 | 正式设计同步缺口 | 业务规则及并发方案已确认，待同步正式 ER/字段字典/DDL 并完成实现细化 |
| AUTH-06 | Session 生命周期、账户状态联动、单 Token、固定 7 天有效期、登出语义及历史保留规则已确认；当前 0001 DDL 的 User 外键已采用 RESTRICT | 生命周期/文档同步 | 规则已确认，服务实现与全库物理删除准入仍待细化 |

### AUTH-05 第二轮处理结论（字段命名与字段补充）

- **字段命名与字段补充方案已由用户确认采纳：** 邀请邮箱字段统一为 `invited_email`、`invited_email_normalized`；邀请人字段统一为 `invited_by_user_id`；增加 `status` 字段承载 `pending`、`accepted`、`revoked`、`expired` 四种状态；增加 `updated_at` 记录邀请记录最近更新时间。
- DDL、全库字段字典与 ER 应统一采用上述字段名称和字段集合，不保留 `email` / `normalized_email` / `invited_by` 等并行命名。
- 本项是已确认的设计基线；正式 DDL、字段字典和 ER 尚未在本次操作中修改，需在后续正式设计同步阶段落实。

### AUTH-05 第二轮处理结论（生命周期、状态与并发方案）

- **用户已确认采纳建议：** 同一组织、同一规范化邮箱在同一时间只允许存在一条有效的待处理邀请。
- 重新发送邀请时，创建新的邀请记录和新的随机 Token；旧的待处理邀请标记为已撤销并保留历史记录，不覆盖旧记录、不复用旧 Token。
- 新邀请必须具有独立的 `token_hash` 和新的 `expires_at`。
- 并发创建或重新发送邀请时，必须通过事务与数据库约束/受控写入机制保证唯一有效待处理邀请，不能只依赖应用层先查后写。
- **用户已确认：** 邀请默认有效期为 7 天；创建邀请时基于数据库时间计算 `expires_at`，接受邀请时以数据库时间判断是否过期，不依赖客户端倒计时；重新发送创建新邀请时重新计算 7 天有效期。
- **用户已确认采纳：** 邀请状态采用 `pending`、`accepted`、`revoked`、`expired` 四种值。创建邀请时为 `pending`；成功接受时由 `pending` 转为 `accepted`；主动撤销或重新发送时由 `pending` 转为 `revoked`；超过 `expires_at` 后逻辑上失效，并由受控状态维护流程将 `pending` 更新为 `expired`。
- `accepted`、`revoked`、`expired` 均为终态，不允许重新转回 `pending`。接受邀请时必须以数据库时间校验 `expires_at`；即使状态尚未被定时/后台流程更新为 `expired`，已过期邀请也不得接受。
- **用户已确认采纳：** 接受邀请时按目标组织中现有 Membership 状态处理：若不存在则创建 active Membership，角色使用邀请中的 `role_id`；若已有 active Membership，则拒绝通过邀请重复加入，不修改现有角色；若已有 removed Membership，则恢复原记录为 active，更新角色为邀请中的 `role_id`，保留原 `joined_at`，并更新 `updated_at`；若已有 suspended Membership，则拒绝自动恢复，需由组织管理员先通过正常成员管理流程解除停用。
- 接受邀请不得绕过正常角色变更或成员恢复流程；同一组织同一用户仍只保留一条 Membership，不得重复创建。
- 本规则与邀请接受、Membership 创建/恢复及邀请状态更新必须在同一事务内落实；并发处理和失败回滚要求待 DDL/服务实现阶段细化。
- **用户已确认采纳状态与时间字段一致性规则：**
  - `status` 仅允许 `pending`、`accepted`、`revoked`、`expired`。
  - `pending`：`accepted_at IS NULL` 且 `revoked_at IS NULL`。即使已超过 `expires_at`、后台状态维护尚未执行，也允许暂时保留 `pending`；但接受操作必须即时按数据库时间判断过期并拒绝接受。
  - `accepted`：`accepted_at IS NOT NULL` 且 `revoked_at IS NULL`。
  - `revoked`：`revoked_at IS NOT NULL` 且 `accepted_at IS NULL`。
  - `expired`：`accepted_at IS NULL` 且 `revoked_at IS NULL`；转换为该状态时必须已达到或超过 `expires_at`。
  - `expires_at` 必须非空；`accepted_at`、`revoked_at` 使用数据库时间写入。
  - 静态 CHECK 约束负责状态枚举及状态与时间戳的对应/互斥关系；不得在 CHECK 中使用依赖当前时间的表达式（例如 `now()`）判断是否过期。过期状态转换由受控事务/状态维护流程校验数据库时间；邀请接受动作也必须独立校验数据库时间。
- **用户已确认采纳邀请生命周期并发控制与事务边界方案：**
  - 所有针对同一 `organization_id + invited_email_normalized` 的邀请创建、重新发送、接受、主动撤销和后台过期处理，统一先获取相同的事务级 Advisory Lock；锁在事务提交或回滚时释放。
  - 获取对象级互斥锁后，再锁定目标邀请记录（`SELECT ... FOR UPDATE`），并重新校验 Token Hash、状态、邮箱和有效期。邀请状态变更采用带原状态及有效期条件的 UPDATE，并检查受影响行数，避免重复接受或基于过期状态完成操作。
  - 接受邀请时，邀请接受、Membership 创建/恢复及邀请状态更新必须在同一事务内完成。Membership 按 `organization_id + user_id` 定位并锁定已有记录，遵循已确认的 `active / removed / suspended` 处理规则；不存在时创建 active Membership。
  - `UNIQUE (organization_id, user_id)` 是 Membership 防重的最终数据库保障。若并发插入发生唯一键冲突，必须在受控事务处理中重新读取并锁定现有 Membership，再按状态规则处理，不得直接覆盖角色或状态。
  - 增加部分唯一索引，保证同一组织同一规范化邮箱最多存在一条 `pending` 邀请：
    ```sql
    CREATE UNIQUE INDEX uq_org_invitation_pending_email
    ON organization_invitations (
        organization_id,
        invited_email_normalized
    )
    WHERE status = 'pending';
    ```
  - 创建/重新发送前，在对象锁保护下处理旧邀请：已过期的 `pending` 更新为 `expired`；仍有效的 `pending` 在重新发送时更新为 `revoked`；随后创建独立的新邀请记录及 Token。
  - 邀请生命周期操作统一遵循加锁顺序：邀请对象 Advisory Lock → 邀请行锁 → Membership 行锁。涉及同一用户多个组织的其他业务流程若需要额外锁，应在实现阶段明确统一顺序，避免死锁。
  - 接受邀请的有效期判断必须在取得相关锁之后使用数据库当前时间重新校验，避免等待锁期间邀请过期却仍被接受。状态更新时间也使用数据库时间。
  - 接受、撤销、重新发送等并发操作由先取得对象锁并成功提交的一方决定旧邀请最终状态；后续事务必须重新读取状态并据此成功或拒绝。任何 Membership 写入失败均回滚整个事务，不能留下已接受但未建立成员关系的邀请。
- **AUTH-05 业务规则、状态约束及并发控制方案均已由用户确认；待正式设计同步与实现细化。**
- **本次仅更新复核记录；未修改正式 ER、字段级设计、DDL、迁移脚本或数据库。**

### AUTH-06 Session 撤销及失效机制处理结论

- **用户已确认采纳 Session 有效性及 User 状态联动规则：** Session 必须同时满足记录存在、Token Hash 匹配、`revoked_at IS NULL`、`expires_at` 晚于数据库当前时间，以及所属 User 的 `status = 'active'`，才可通过认证。
- 每次认证请求均须校验所属 User 当前状态，不能只依赖账户状态变更时的批量撤销任务；用户被停用后，即使 Session 尚未完成批量撤销，也不得继续通过认证。
- User 从 `active` 转为 `suspended` 或 `deleted` 时，应在同一事务内撤销该用户全部尚未撤销的 Session。用户恢复为 `active` 后，不恢复历史 Session，须重新登录创建新会话。
- Session 为用户级会话，不绑定单一 Organization；用户的组织访问权限仍通过 Membership 在具体业务请求中判断。
- 保持只存储随机 Session Token 的 Hash，不保存可直接使用的原始 Token。**用户已确认第一版登出语义：单设备登出仅撤销当前 Session；全设备登出撤销该用户全部尚未撤销的 Session，完成后所有设备均须重新登录。** 过期清理任务仅负责历史记录清理，不能替代认证时的过期判断。
- **用户已确认字段命名统一采用 `last_used_at`。** DDL 草案中的 `last_seen_at` 应在正式设计同步时改为 `last_used_at`，与全库字段字典保持一致。
- 早期 DDL 草案曾将 `user_sessions.user_id` 设为 `ON DELETE CASCADE`，这与 Session 历史保留规则冲突；当前分支的 `0001_identity_organization` DDL 已调整为 `ON DELETE RESTRICT`，与保留 User UUID、阻止仍有历史引用时物理删除 User 的方案 A 一致。User 逻辑删除仍须先撤销全部尚未撤销的 Session；该外键策略不替代 90 天历史清理规则。
- **用户已确认采用方案 A：User 删除采用逻辑删除，不立即物理删除 User 主记录。** 删除操作将 User 状态更新为 `deleted`，并在同一事务内撤销该用户全部尚未撤销的 Session；保留 User UUID 及满足历史关联所需的主记录/关联关系，使 `user_sessions.user_id` 在 Session 历史保留期内仍可维持外键完整性。对个人信息执行必要匿名化；Session 历史达到 90 天保留期限后由既定清理任务删除。User 主记录的最终物理删除应由独立流程处理，且必须先确认其他业务表、审计记录及外键依赖均允许删除。
- **方案 A 的边界：** 逻辑删除、必要去标识化、保留 User UUID/历史关联及延后最终物理删除的原则已确认；当前 `user_sessions.user_id ON DELETE RESTRICT` 已与该原则对齐。最终物理删除准入条件仍须结合全库全部 User 外键依赖、数据保留期限和合法清理条件核实；不得仅因 Session 满 90 天清理完成就自动准入。
- **用户已确认：第一版不单独设计 Refresh Token，采用单 Token Session 模型。** 一个 Session 对应一个随机、不可预测的 Session Token；该 Token 直接用于认证，数据库仅保存其 `token_hash`，不区分 Access Token 与 Refresh Token。
- 第一版不新增独立 Refresh Token 字段或表，也不引入独立 Refresh Token 的有效期、轮换、重放检测及撤销机制。若未来出现移动端多端令牌体系、第三方 API 无状态认证等明确需求，再单独评估双 Token 架构。
- **用户已确认采纳方案 A：第一版采用固定有效期，不自动续期。** 创建 Session 时使用数据库时间计算并写入 `expires_at`；普通认证请求不延长 `expires_at`；Session 到期后立即失效，用户需要重新登录；不因用户持续活跃而自动延长会话。
- 过期 Session 的清理任务仅负责历史记录清理，不参与认证有效性判断。认证请求仍须独立校验 `expires_at` 是否晚于数据库当前时间。
- **用户已确认：第一版 Session 固定有效期为 7 天。** 创建 Session 时以数据库当前时间为基准计算 `expires_at`，即 `expires_at = 数据库当前时间 + 7 天`；认证请求按数据库当前时间校验是否过期。该 7 天是第一版已确认规则，后续如需配置化或调整时长，应另行评估并明确版本策略。
- 固定有效期模式下，第一版不需要为普通认证请求更新 `expires_at`。
- **用户已确认：`last_used_at` 采用 5 分钟节流更新。** 认证成功后，只有当距离该 Session 上次记录的 `last_used_at` 已超过 5 分钟时，才更新为数据库当前时间；未超过 5 分钟则不写入。该字段用于记录最近使用时间，不参与 Session 是否有效的判断。
- **用户已确认 `last_used_at` 的原子更新与并发方案：** 认证通过基础 Session 校验后，采用单条条件 `UPDATE` 实现 5 分钟节流，不采用先 `SELECT` 判断再 `UPDATE` 的两步写法。条件以数据库实际当前时间判断 `last_used_at` 是否早于当前时间减 5 分钟；满足条件时将 `last_used_at` 更新为数据库当前时间。
- 时间函数采用 PostgreSQL `clock_timestamp()`，避免使用代表事务开始时间的 `CURRENT_TIMESTAMP` 作为 5 分钟节流判断时钟。参考实现：
```sql
UPDATE user_sessions
SET last_used_at = clock_timestamp()
WHERE id = :session_id
  AND revoked_at IS NULL
  AND expires_at > clock_timestamp()
  AND last_used_at < clock_timestamp() - INTERVAL '5 minutes';
```
- 并发请求依靠 PostgreSQL 行级更新锁及 `READ COMMITTED` 下等待后对 UPDATE 条件的重新检查保证节流正确性；同一 Session 的并发请求中，先成功更新并提交的请求刷新时间，后续请求重新检查后通常不再满足 5 分钟条件。
- Session 创建时必须将 `last_used_at` 初始化为数据库当前时间，避免 NULL 导致节流条件不成立。条件 UPDATE 影响行数为 0 仅表示本次未执行更新时间刷新（例如尚未超过 5 分钟，或记录已撤销/过期）；不能仅凭该结果判定认证失败。Session 的完整认证判定仍须独立校验 Token Hash、Session 撤销/过期状态及所属 User 当前状态。
- 上述 SQL 为原子更新方案的参考形式；参数绑定、实际认证事务边界及执行位置在服务实现阶段落实。
- **用户已确认第一版 Session 历史记录保留与清理策略：** 已撤销或已过期的 Session 历史记录保留 90 天，超过保留期后由定期清理任务物理删除；尚未过期且未撤销的有效 Session 不得被清理。清理任务每天执行一次，每批最多删除 1000 条符合条件的历史 Session；若待清理记录超过单批上限，后续执行继续分批处理。
- 清理资格仅限已撤销或已过期且相应 90 天保留期限已届满的 Session；有效 Session 不得进入删除批次。撤销记录与过期记录应分别依据其对应的撤销时间/过期时间判断保留期。具体 SQL、任务调度时区、批次排序、失败重试及并发控制在实现阶段细化。
- 该清理任务仅负责历史记录清理，不替代认证时对 Token Hash、撤销状态、过期时间及 User 状态的实时校验。
- **AUTH-06 当前已确认范围包括：** Session 有效性、用户状态联动、用户级作用域、`last_used_at` 命名、第一版采用单 Token Session 模型、固定 7 天有效期且不自动续期、`last_used_at` 采用 5 分钟节流及单条条件 UPDATE 原子并发方案、单设备/全设备登出的行为语义、已撤销/已过期 Session 历史记录保留 90 天、每天执行一次且每批最多 1000 条的历史清理策略，以及 User 逻辑删除、必要匿名化、保留 UUID/历史关联和延后最终物理删除的原则。匿名化字段清单、最终物理删除准入条件、其他业务表的历史关联策略及外键依赖核查、登出接口细节和清理任务的具体实现仍需后续细化。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、DDL、迁移脚本或数据库。**

### AUTH-04 第二轮处理结论

- **用户已确认采纳建议。** 有效 Owner 必须同时满足：Membership 的 `status = 'active'`、所属 User 的 `status = 'active'`、Membership 当前角色为 Owner。
- 组织状态不参与有效 Owner 数量计算；组织归档走独立归档流程，不将组织状态混入 Owner 身份判定。
- 保护规则覆盖所有可能导致 Owner 失效的入口，至少包括角色降级、Membership 移除或停用、User 账户停用或删除。
- User 账户停用或删除时，必须检查该用户所属的全部组织；不能只检查当前请求上下文中的单个组织。
- **用户已确认采纳并发保护实现建议。** 并发保护采用 PostgreSQL `READ COMMITTED` 隔离级别；不得仅依赖数据库默认值而不显式核实连接/事务配置。
- 在同一事务中将“锁定组织记录”和“统计有效 Owner”拆成先后两条独立 SQL：先执行 `SELECT ... FOR UPDATE` 锁定对应 Organization 行；锁成功取得后，再以新的 SQL 语句统计有效 Owner。不得将锁定与 Owner 统计合并为同一条 CTE/单语句并假设其快照会自动刷新。
- 在 `READ COMMITTED` 下，每条语句使用其开始时的新快照；因此后续 Owner 统计语句可看到此前等待锁期间已提交的并发变更。所有可能影响 Owner 有效性的写操作，必须先遵循同一组织行锁协议，再执行检查和写入。
- User 账户停用/删除涉及多个组织时，先确定受影响组织集合，再按稳定且统一的顺序（建议按 Organization 主键升序）逐一锁定所有组织行；全部锁定后，再重新统计各组织有效 Owner。任何相关入口不得采用不同加锁顺序或绕过组织锁。
- AUTH-04 的该保护事务统一使用 `READ COMMITTED`。若实现选择 `REPEATABLE READ` 或 `SERIALIZABLE`，不得沿用上述“新语句即可取得最新提交快照”的假设；必须将序列化失败视为事务失败，回滚并从事务起点完整重试。对于死锁等可重试并发错误，也必须回滚整个事务后按受控策略重试，不能只重跑 Owner 统计语句。
- **技术依据：** PostgreSQL 官方文档说明，`READ COMMITTED` 是默认隔离级别且每条命令取得新快照；`SELECT FOR UPDATE` 在等待并发锁后会锁定并返回已提交的最新行版本；`REPEATABLE READ` 的后续查询仍使用事务快照，并发更新可能导致序列化失败。参考：[Transaction Isolation](https://www.postgresql.org/docs/current/transaction-iso.html)、[Explicit Locking](https://www.postgresql.org/docs/current/explicit-locking.html)、[SET TRANSACTION](https://www.postgresql.org/docs/current/sql-set-transaction.html)。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、DDL、迁移脚本或数据库。**

### 后续设计核对要求

- `memberships(organization_id, user_id)` 唯一。
- 不限制一个组织只能有一个 Owner。
- 最后一个有效 Owner 的保护必须具备事务级并发控制。
- 邀请接受后建立 Membership。
- `role_permissions` 需要联合唯一/联合主键，并校验两端外键和作用域一致性；AUTH-03 已确认 Permission 的 `scope` 分类及 Role/Permission 分配规则，数据库强制约束方式待实现阶段细化。
- `user_sessions` 至少核对 `user_id`、`token_hash`、`expires_at`，以及撤销、失效机制。
- AUTH-01 已关闭：`email_verification_tokens` 与 `password_reset_tokens` 是既有 10 张身份表中的正式目标表，不新增表、不合并两种令牌用途。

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
| REQ-08 | 本复核基线将 `requirement_analysis_jobs` 纳入 0002 项目与需求模块并计入 48 张目标表，且 ARCH-001 要求其作为独立业务 Job 与 `ai_tasks` 一对一；但 47 张全库清单仍将 0002 计为 5 张且未列该表，当前 `0002_project_requirement` DDL 也没有该表的 `CREATE TABLE` 定义。必须同步目标表清单、ER、字段字典和 0002 DDL，不能只在复核记录中计数 | 清单/正式设计同步缺口 | 待同步 |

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


## 4.4 测试点管理（5 张）

**状态：** 第一轮关系、历史、批次有效性及迁移规则复核已完成；原始 ER 与后续冻结基线存在多处未同步内容。

### 已确认结论

- 测试点主体 `test_points` 保存当前资产；`test_point_histories` 保存历史事件和版本快照；`test_point_batches` 保存生成批次。
- 测试点允许关联多个需求分析来源；来源关系由 `test_point_sources` 表达，并且必须绑定到具体测试点历史版本，而不是只绑定测试点主体。
- 一个测试点不能跨项目关联来源；来源分析与测试点历史必须属于同一组织和项目。
- 一个测试点生成批次可以关联多个 AI Task，通过 `test_point_batch_tasks` 表达；不能在批次表中只放单个 `ai_task_id`。
- `test_point_batches.effectiveness_status` 与 `final_status` 分离。有效性只允许 `effective`、`obsolete`；同一 `organization_id + project_id + requirement_document_version_id` 最多一个有效批次，使用部分唯一索引并在事务中切换。
- 测试点人工审核状态与 AI 审查状态分离；增加 `manual_review_source` 区分真实人工审批、旧系统自动审批和无法确认来源的旧记录。
- 测试点历史只追加，不允许普通业务更新或删除；测试点主体采用软删除，历史外键使用 `ON DELETE RESTRICT` 或等效的 `NO ACTION`。
- 历史事件使用 `event_key` 做幂等；同一业务操作重试复用同一键，不按相同事件类型限制唯一。
- 历史事件类型使用 VARCHAR + CHECK，初始值为 `created`、`batch_approved`、`deleted`、`restored`。
- 历史快照保存完整的 `before_data` / `after_data`，不可被兼容转换覆盖；`snapshot_schema_version` 使用 SMALLINT，`0` 表示旧版/未知或无法验证的历史结构，正式版本使用正整数。
- 旧历史的 `occurred_at` 保留原始业务时间语义，不推断时区；`created_at` 表示写入 V2 的时间；`source_occurred_at_raw` 保留旧时间原文。
- 不增加新表；测试点管理模块目标 5 张表均已确认。

### 已知迁移基线事实

- 旧系统有 253 条测试点、480 条历史记录。
- 221 条历史记录有真实的 `batch_approved` 事件；32 条没有该事件，不能从当前 approved 状态反推审批事件。
- 253 条当前测试点的 `manual_review_status` 均为 approved；32 条缺少审批历史的记录，`manual_review_source` 应标记为 `legacy_unknown`，不得补造审批人、时间、意见或审批历史。
- 历史记录中有 3 条删除、3 条恢复事件；`before_data` 非空 227 条，`after_data` 非空 480 条。
- 旧系统 5 个测试点生成批次均为 `obsolete`；其语义是被同一旧 `document_id` 下的新批次取代，不代表失败、删除或归档。
- 迁移不得合并相似历史事件；每条旧历史记录独立生成 `event_key`。无法验证快照版本的旧记录使用版本 `0`，不得猜测。

### 问题登记

| 编号 | 问题 | 分类 | 状态 |
|---|---|---|---|
| TP-01 | 原始 ER 未列出 `test_point_sources`，也未表达来源绑定测试点历史版本；当前模型无法完整还原每个测试点版本的多需求来源 | 文档关系遗漏 | 待同步 |
| TP-02 | 原始 ER 未列出 `test_point_batch_tasks`，且 `test_point_batches` 仍直接保存单个 `ai_task_id`，与批次可关联多个 Task 的冻结规则冲突 | 文档关系冲突 | 待同步 |
| TP-03 | 原始 ER 未表达 `effectiveness_status`、`requirement_document_version_id` 及按组织/项目/文档版本限制唯一有效批次的部分唯一索引 | 字段/约束遗漏 | 待同步 |
| TP-04 | 原始 ER 的历史表字段仍使用 `action_type`、`operated_by`、单一 `created_at` 等早期表达，未完整同步冻结的事件、操作者、来源批次和原始时间字段语义 | 字段/文档同步缺口 | 待同步 |
| TP-05 | 原始 ER 未完整表达历史版本号联合唯一性、`event_key` 幂等、事件类型 CHECK、快照 Schema 版本及 before/after 空值约束 | 字段/约束遗漏 | 待同步 |
| TP-06 | 原始 ER 未表达 `manual_review_source`；旧数据中 32 条 approved 记录缺少审批事件，不能伪造审批来源 | 字段/迁移规则遗漏 | 待同步 |
| TP-07 | 测试点来源、批次任务和历史记录的组织/项目一致性需要落实为复合外键；不能只依赖单列 ID 外键 | 关系约束不足 | 待细化 |
| TP-08 | 历史只追加、软删除、RESTRICT 删除策略、完整快照不可变及迁移异常保留规则需要进入正式字段/约束/迁移说明 | 实现/迁移约束待细化 | 待细化 |

### 后续设计核对要求

- `test_point_sources` 至少要能关联 `test_point_histories` 与 `requirement_analyses`，并通过复合外键校验组织和项目一致；同一历史版本不得重复关联同一来源分析。
- `test_point_batch_tasks` 应有明确的批次、AI Task、组织维度外键及唯一性约束；一个批次可关联多个 Task。
- `test_point_batches` 必须能追溯其精确需求文档版本，并落实部分唯一索引及事务切换流程。
- `test_point_histories` 的版本号、事件幂等键、事件类型、快照版本、时间字段、操作者和来源批次字段应与冻结决策统一命名和定义。
- `test_points` 的 AI 审查状态、人工审核状态、人工审核来源不能混为一个状态字段。
- 复核测试用例模块时，继续检查用例批次选点快照是否引用具体测试点历史版本，确保测试点后续修改不改变已生成用例的历史输入。

---


## 4.5 测试用例与审核（9 张）

**状态：** 第一轮业务关系、版本生命周期和审核链路复核已完成；发现原始 ER 与补充基线、冻结规则之间存在字段和关系同步差异。

### 已确认结论

- `test_case_generation_batches` 表示一次用例生成业务批次；一个批次可关联多个 AI Task，必须通过 `test_case_generation_batch_tasks` 关联。
- `test_case_batch_points` 保存生成时的测试点内容快照，并应同时引用测试点历史版本，保证能够还原 AI 实际接收的输入。
- `test_case_candidates` 表示长期存在的候选用例；`test_case_versions` 保存不可覆盖的具体内容版本。
- 候选用例只维护当前版本指针及必要的业务状态；每个版本独立保留自己的校验、AI Reviewer 和人工审核结果。
- Python 校验、AI Reviewer、人工审核、Reviewer 确认是四种独立行为，不能合并为单一审核字段。
- 每条版本级校验/审核记录必须同时绑定组织、候选用例和具体版本，不能只绑定候选用例。
- 新版本不继承旧版本的审核通过状态。人工修改创建新版本；新版本重新进入待校验状态；旧版本审核结果继续保留。
- Reviewer 确认必须对应具体 Reviewer 记录，并且该 Reviewer 记录与确认记录的候选用例、版本完全一致。
- 目标 9 张表名称已全部确认；不需要新增表。

### 问题登记

| 编号 | 问题 | 分类 | 状态 |
|---|---|---|---|
| TC-01 | 原始 ER 的 `test_case_batch_points` 只有 `test_point_id`，未列出冻结规则要求的 `test_point_history_id`；仅保存 JSON 快照不足以建立历史版本级引用 | 字段/关系遗漏 | 待同步 |
| TC-02 | 原始 ER 的 `test_case_generation_batches` 仍直接保存单个 `ai_task_id`，与补充基线的一批次多 Task 及 `test_case_generation_batch_tasks` 关联表冲突 | 文档关系冲突 | 待同步 |
| TC-03 | 原始 ER 的候选表使用整数 `current_version`，未表达当前版本 ID 指针；ER-05 已要求使用复合外键确保当前版本确实属于该候选 | 字段/约束遗漏 | 待同步 |
| TC-04 | `test_case_validations`、`test_case_review_records`、`test_case_manual_reviews` 虽已列出 `candidate_id` 与 `version_id`，但需将组织维度的复合外键落实到 DDL，保证 `version_id` 确实属于该候选及组织 | 关系约束待细化 | 待细化 |
| TC-05 | `test_case_reviewer_confirmations` 同时保存 `review_record_id`、`candidate_id`、`version_id`；必须以复合外键保证 Reviewer 记录与确认记录指向同一候选、同一版本、同一组织，不能只分别校验单列外键 | 关系约束待细化 | 待细化 |
| TC-06 | 候选当前状态与版本级审核状态的派生/更新规则尚未完整落实；切换当前版本时必须避免旧版本审核结果被误用于新版本 | 状态一致性待细化 | 待细化 |
| TC-07 | 批次、选点快照、候选、版本及审核记录之间的组织/项目一致性需要落实为复合外键，避免合法 ID 被错误跨组织组合 | 关系约束待细化 | 待细化 |
| TC-08 | 当前 0005 DDL 将 Reviewer 确认表命名为 `test_case_reviewer_confirmations`，但 47 张全库清单仍写为 `test_case_review_confirmations`；本复核记录及跨模块引用应统一采用 0005 正式领域设计中的名称，并同步全库清单/字段字典 | 表名/文档同步缺口 | 待同步 |

### 后续设计核对要求

- `test_case_batch_points` 增加精确的测试点历史版本引用，并保留生成时的内容快照；两者分别承担版本追溯和输入还原职责。
- `test_case_generation_batch_tasks` 应承载批次与多个 AI Task 的关系；核对关联表的组织维度复合外键和唯一性，批次表不再以单个 `ai_task_id` 代表完整关系。
- 候选当前版本应采用明确的版本 ID 指针，并以 `(organization_id, candidate_id, current_version_id)` 等等价复合约束确保指针指向本候选的版本；版本号唯一性按 `(organization_id, candidate_id, version_no)` 保证。
- Python 校验、AI Reviewer、人工审核均保留独立记录，并绑定具体版本；允许同一版本存在多次校验/审核记录时，不应误设成每版本只能一条。
- Reviewer 确认通过复合关系约束确保确认对象与 Reviewer 记录的候选、版本和组织完全一致。
- 当前候选状态必须明确是当前版本状态的投影/缓存还是独立业务状态；若为缓存，版本切换和审核结果更新必须保持事务一致。
- 不覆盖历史版本和历史审核记录；删除策略不得级联删除版本及其审核证据。

---


## 4.6 文件存储与关联（4 张）

**状态：** 第一轮字段、对象存储、业务附件、访问控制和清理生命周期复核已完成。已找到独立的文件存储字段级设计；原始总 ER、字段级设计与架构决策之间仍有同步及约束落实差异。

### 已确认结论

- `stored_files` 管逻辑文件元数据，不保存文件二进制或实际存储路径。
- `file_storage_objects` 管实际物理对象位置及对象级校验状态；一个文件可扩展多个存储副本，第一版使用一个主存储对象。
- `file_attachments` 管文件与业务资源之间的关联；一个文件可被多个业务对象引用。
- `file_storage_configs` 管组织级存储配置；Secret 不得明文保存，`credential_reference` 只保存密钥引用。
- 支持 local、MinIO、S3 兼容存储；下载必须经过后端权限校验，不能只凭文件 ID 获取文件。
- 文件元数据与物理对象分离；文件删除采用软删除、引用检查和延迟物理清理。仍有引用时只解除当前附件关联，不删除物理文件。
- ARCH-007 已确认：迁移时逐个检查实际文件、可读性和 SHA-256；文件状态至少区分 `pending`、`available`、`missing`、`unreadable`、`checksum_mismatch`。缺失文件仍保留元数据、路径、哈希、解析文本和分析历史；补齐后可重新校验并保留校验轨迹。
- `file_attachments(resource_type, resource_id)` 是多态关联，PostgreSQL 普通外键无法验证目标业务表记录；既有基线明确要求由文件服务验证目标存在性、组织归属和删除关联影响。这是已知设计限制，必须作为服务层强制约束，不应误认为数据库外键已保护。
- 目标 4 张表名称已确认；不增加新表。

### 问题登记

| 编号 | 问题 | 分类 | 状态 |
|---|---|---|---|
| FS-01 | 总 ER 只画出文件表关系，没有展开 4 张文件表的字段定义、关键约束和完整关联；必须以独立文件字段级设计为依据补齐 ER/总览同步 | 文档同步缺口 | 待同步 |
| FS-02 | 文件字段级设计虽含 `organization_id`，但未完整列出文件、物理对象、存储配置之间的组织维度复合唯一键/外键；需防止跨组织文件或存储配置引用 | 关系约束不足 | 待细化 |
| FS-03 | 架构决策要求 `file_storage_objects` 保存 `verification_status`、`verified_at`、`verification_error`、`checksum`；字段级设计仅明确 `verified_at` 和一般 `status`，校验状态及错误/校验和字段未同步 | 字段/文档同步缺口 | 待同步 |
| FS-04 | 默认存储配置唯一、同一文件与同一业务对象避免重复关联、`storage_key` 在存储配置范围内唯一，目前只有文字说明，尚未形成完整的部分唯一索引/唯一约束定义 | 约束遗漏 | 待细化 |
| FS-05 | 文件字段级设计以 `requirement_document_versions.source_file_id` 引用 `stored_files`；原始 ER 中需求文档版本仍使用 `object_key`、`file_hash`，未统一为文件资源引用，存在跨模块模型冲突 | 跨模块字段/关系冲突 | 待同步 |
| FS-06 | `file_attachments` 的 `resource_type/resource_id` 无法使用普通外键保证资源存在及组织一致；需要明确资源类型白名单、服务层事务校验及业务对象删除时的解绑/引用检查流程 | 已知多态关系限制/实现待细化 | 待细化 |
| FS-07 | `stored_files.status` 与 `file_storage_objects.status/verification_status` 的职责及状态转换未完全区分；文件元数据可用状态不能仅由对象记录存在推断，迁移异常状态也不能塞入同一个状态字段 | 状态模型待细化 | 待细化 |
| FS-08 | 上传失败错误记录、对象清理失败重试及重新校验轨迹尚未映射到现有 4 张表字段/任务机制；在 48 张表固定前提下需明确现有字段或审计机制承载方式，不得自行新增表 | 字段/实现待细化 | 待细化 |
| FS-09 | `file_attachments` 类型清单包含 `export_job`，但当前 48 张目标表清单未列出 export job 实体；需确认它是外部/未来资源类型，还是应从当前允许类型中排除 | 目标关联范围待核实 | 待核实 |

### 后续设计核对要求

- 四张表均应有 `UNIQUE (organization_id, id)` 或等价约束；对象到文件、对象到存储配置的外键应携带 organization_id，防止跨组织引用。
- `file_storage_objects` 应落实文件与对象关系唯一性、主对象部分唯一性，以及 `(storage_config_id, storage_key)` 的作用域唯一性；若允许同一文件多个副本，不能错误限制每个文件只能有一条对象记录。
- `file_storage_configs` 每组织最多一个默认配置，应使用 `WHERE is_default = TRUE` 的部分唯一索引。
- `file_attachments` 应对 `(organization_id, file_id, resource_type, resource_id)` 建立去重约束；服务层创建/删除附件时必须在同一业务事务内验证目标资源存在、属于同一组织并检查剩余引用。
- 区分逻辑文件状态、物理对象状态和完整性校验状态；ARCH-007 的五种迁移校验状态应有明确字段承载，不能与上传生命周期状态混用。
- 需求文档版本应通过 `source_file_id` 引用逻辑文件资源；文件丢失时仍保留需求文档版本、解析内容和分析记录。
- 物理清理必须二次检查引用，保留期到期后仍有引用则不得删除；物理删除失败应可重试并记录错误。
- 24 小时保留期在字段级设计中属于建议默认值、可配置项，不应未经确认写成不可变业务规则。
- 核对 `export_job` 的资源类型是否属于当前版本范围，不得因此新增第五张文件表或未批准的业务表。

---


## 4.7 AI Prompt 管理（4 张）

**状态：** 第一轮模板、版本、变量、发布与执行快照复核已完成。独立字段级设计覆盖四张目标表，但原始总 ER 仅表达模板和版本两张表；执行快照与 Attempt 的关系还存在明确冲突。

### 已确认结论

- 目标表为 `ai_prompt_templates`、`ai_prompt_versions`、`ai_prompt_variables`、`ai_prompt_execution_snapshots`，4/4 名称已确认，不新增表。
- 模板是 Prompt 的逻辑身份；版本保存完整 Prompt 内容；变量定义属于具体 Prompt 版本；执行快照保存一次执行实际使用的 Prompt 和输入。
- 支持平台级模板（`organization_id IS NULL`）和组织级模板；组织级模板可覆盖平台模板，但不得修改平台模板，也不得跨组织读取。
- `prompt_key` 是稳定业务标识；平台级与组织级分别唯一。
- Prompt 版本不可覆盖；修改已发布内容必须创建新版本；回滚通过重新指定模板默认版本实现，不篡改历史版本。
- 一个模板可以有多个草稿版本，但同一模板同一时刻只允许一个有效默认发布版本。发布版本与默认版本指针不是同一概念，不能简单限制模板只能存在一个 published 历史版本。
- 变量定义绑定具体版本；变量名在同一版本内唯一；执行前校验必填变量、数据类型和 validation_rules。变量默认值不能替代必需业务输入。
- 执行快照应保留渲染后的 System/User Prompt、实际输入变量、输出 Schema、实际模型参数和内容哈希；敏感信息不得无条件写入快照。
- 根据已冻结 AI 生命周期：AI Task 管业务执行任务，AI Attempt 管一次实际执行尝试；Prompt Snapshot 应归属具体 Attempt。一个 Attempt 允许多个 Prompt Snapshot。
- 普通自动重试和用户主动重试保留原 Prompt 版本及原快照；用户主动重新生成创建新的 AI Task，并产生新的执行快照。
- 当前旧 SQLite 初始化 SQL 没有独立 Prompt 模板/版本表，属于 V2.0 新能力；迁移需从现有代码盘点硬编码 Prompt、变量、拼接逻辑、输出格式/Schema、模型参数及重试策略，不能只搬运 Prompt 字符串。

### 问题登记

| 编号 | 问题 | 分类 | 状态 |
|---|---|---|---|
| PR-01 | 原始总 ER 只定义 `ai_prompt_templates` 与 `ai_prompt_versions` 两张表，缺少变量定义和执行快照两张表的字段实体 | ER 文档同步缺口 | 待同步 |
| PR-02 | 原始总 ER 将 Prompt 关系止于模板到版本，未表达版本到变量、Attempt 到执行快照的完整关系 | ER 关系缺口 | 待同步 |
| PR-03 | 字段级设计已为 `ai_prompt_execution_snapshots` 增加 `attempt_id`，但同时设置 `UNIQUE (attempt_id)`，这会限制每个 Attempt 只能有一条快照，与已确认的“一个 Attempt 可关联多个 Snapshot”规则冲突；应删除该单列唯一限制，并以能保证 Task/Attempt 一致性的复合外键约束关系 | 关系/唯一约束冲突 | 待修正 |
| PR-04 | 模板 `default_version_id` 必须属于同一模板且为有效发布版本；当前仅文字说明，未明确复合外键、发布状态约束及循环指针迁移处理 | 关系/约束不足 | 待细化 |
| PR-05 | 平台级与组织级 `prompt_key` 唯一、模板内 `version_no` 唯一、版本内 `variable_key` 唯一，目前字段级设计提出规则但尚未形成完整约束定义 | 唯一约束待落实 | 待细化 |
| PR-06 | `ai_prompt_versions.organization_id`、`ai_prompt_variables.organization_id` 与所属模板/版本的作用域一致性需要复合外键或等价数据库约束，防止跨组织引用 | 组织隔离约束不足 | 待细化 |
| PR-07 | 已发布版本不可修改、默认发布版本切换及回滚规则尚未明确数据库与服务层各自负责的强制措施；需要避免普通更新接口覆盖历史 Prompt 内容 | 不可变性/发布实现待细化 | 待细化 |
| PR-08 | 变量定义的 JSON 校验规则、必填校验、类型校验及默认值处理需明确运行时校验边界；敏感变量必须脱敏或排除出快照 | 应用层校验/安全规则待细化 | 待细化 |
| PR-09 | 快照不可变、普通重试复用快照、主动重新生成创建新快照的规则需落实到 Attempt 级幂等和执行流程；不能在重试时静默读取最新 Prompt | 生命周期实现待细化 | 待细化 |
| PR-10 | 六种首批业务场景编码虽已列出，但场景代码与模板作用域、模板查找优先级及组织覆盖策略需在配置/服务层统一；不得仅凭名称决定权限 | 场景解析与权限待细化 | 待细化 |

### 后续设计核对要求

- 补齐四张表在总 ER 中的实体字段和关系；快照关系必须以 `ai_task_attempts` 为执行归属，不得只连 `ai_tasks`。
- 一个 Attempt 可有多个快照；快照必须绑定同一组织内相互匹配的模板、版本和 Attempt。模板与版本关系、组织范围应由复合唯一键/外键保护。
- `default_version_id` 指向同模板的版本；发布新版本与更新默认版本指针应在同一事务内完成，并校验版本状态。
- 唯一性按作用域实现：平台模板 `UNIQUE(prompt_key) WHERE organization_id IS NULL`；组织模板 `UNIQUE(organization_id, prompt_key) WHERE organization_id IS NOT NULL`；版本号按模板唯一；变量名按版本唯一。
- 不应把“一个默认发布版本”误实现为“一个模板只能有一条 published 版本”。历史已发布版本可以保留，默认指针决定新任务当前使用哪个版本。
- 发布后版本内容不可变；发布、回滚、停用均需权限校验和审计。数据库约束与应用层内容校验职责需区分。
- Prompt Snapshot 保存实际执行输入与渲染结果；敏感变量脱敏/排除，且不能因后续模板更新而变化。
- 普通重试复用原快照；主动重新生成新建 Task 和快照。若同一 Attempt 内确实有多个 Prompt 执行，应分别留存快照。
- 旧系统迁移以代码盘点和初始平台模板建立为主，不虚构旧表迁移映射；初始版本应记录来源和版本说明。

---


## 4.8 操作审计与系统配置（4 张）

**状态：** 第一轮审计日志、组织配置、个人偏好和平台配置复核已完成。4/4 张目标表名称均可确认；字段级设计已给出主要字段与部分唯一规则，但原始总 ER 未完整呈现本模块实体及关系。

### 已确认结论

- 本模块 4 张目标表为 `audit_logs`、`organization_settings`、`user_preferences`、`system_settings`，4/4 名称确认，不新增表。
- `audit_logs` 采用追加式记录；普通业务接口不得修改或删除已写入记录。关键审计事件由后端统一生成，不依赖前端上报。
- 审计记录支持组织级事件和平台级事件：`organization_id` 可为空；`actor_type` 区分 user、system、ai、api_key；`actor_user_id` 可为空。操作者和资源名称快照用于在原用户/资源改名或删除后保留可读性。
- 审计记录仅保存必要变更摘要，不得记录密码、明文 API Key、Access Token、Refresh Token 等秘密；审计数据遵循组织隔离和数据保留策略。
- 配置分为平台级 `system_settings`、组织级 `organization_settings` 和个人级 `user_preferences`。三层配置并非任意覆盖关系；用户偏好不得覆盖组织权限、安全策略、计费策略或平台强制限制。
- `system_settings.setting_key` 唯一；`organization_settings(organization_id, setting_key)` 唯一；`user_preferences.user_id` 是主键，代表每个用户一份个人偏好。
- 平台设置只保存非敏感配置；敏感配置不得通过普通设置接口返回。部署环境秘密优先使用环境变量或 Secret Manager，不应将明文密钥放入配置 JSON。
- `organization_settings` 不承担 AI Provider 凭证明文存储；Provider 凭证应遵守独立的外部 Secret 引用或应用层加密规范。
- `ai_usage_records` 已归入前序“AI 平台与任务”模块的 6 张表，不重复计入本模块 4 张目标表。

### 问题登记

| 编号 | 问题 | 分类 | 状态 |
|---|---|---|---|
| AS-01 | 操作审计字段级设计的“目标数据表总览”将 `ai_usage_records` 与四张审计/配置表并列为本次重点补充表，容易被误读为本模块 5 张；48 张目标清单则将 AI Usage 归入 AI 平台与任务模块，需统一文档模块边界与统计口径 | 文档同步/模块边界 | 待同步 |
| AS-02 | 原始总 ER 未完整定义 `audit_logs`、`organization_settings`、`user_preferences`、`system_settings` 的实体字段和关系；核心关系图仅有 Organization 到 Audit Log 的概括关系 | ER 文档同步缺口 | 待同步 |
| AS-03 | `audit_logs.actor_type` 与 `actor_user_id` 的组合规则未形成 CHECK/服务层约束；需明确 user 类型必须有用户引用，system/ai/api_key 类型是否允许用户引用，以及平台级事件和组织级事件的操作者校验规则 | 字段/一致性约束待细化 | 待细化 |
| AS-04 | 审计记录 `organization_id`、`actor_user_id` 与操作者 Membership 的组织一致性尚未明确；同时平台级 system/ai 事件可能没有 Membership，需区分用户操作与系统操作的校验路径 | 组织归属约束待细化 | 待细化 |
| AS-05 | 审计资源使用 `resource_type/resource_id` 多态引用，不能依赖普通外键保证目标资源存在；需明确资源类型登记、组织归属校验和资源删除后保留审计快照的规则 | 多态关系/实现待细化 | 待细化 |
| AS-06 | 追加式审计目前主要是字段级设计原则，尚未明确数据库角色权限、禁止 UPDATE/DELETE 的执行机制，以及归档/保留期清理的受控流程 | 不可变性/保留策略待细化 | 待细化 |
| AS-07 | `system_settings.is_sensitive` 与“平台配置只保存非敏感配置”的原则存在边界歧义；需明确敏感项是禁止存入该表，还是允许保存加密密文/Secret 引用，不能保存明文 | 安全策略待明确 | 待细化 |
| AS-08 | `system_settings`、`organization_settings` 的 JSONB `setting_value` 与 `value_type` 之间缺少统一的类型/Schema 校验规则；配置键白名单、默认值、合法范围及不可覆盖策略需由配置注册表或服务层落实 | 配置校验待细化 | 待细化 |
| AS-09 | 组织设置的 `updated_by` 和平台设置的 `updated_by` 尚未明确对应的组织成员/平台管理员权限校验；需防止普通成员越权修改组织或平台配置 | 操作授权待细化 | 待细化 |
| AS-10 | `user_preferences` 使用 `user_id` 主键，但用户删除/停用时的级联或保留策略、默认值初始化及个人偏好是否跨组织共享尚未完全明确 | 生命周期/作用域待细化 | 待细化 |
| AS-11 | 配置修改前后值、修改人和时间可以由 `audit_logs` 追溯，但配置变更是否必须逐次审计、敏感值如何在审计前后快照中脱敏，尚未明确统一强制规则 | 审计覆盖/脱敏待细化 | 待细化 |

### 后续设计核对要求

- 补齐总 ER 的四张表字段和关系；`audit_logs.organization_id` 可空以支持平台事件，`organization_settings.organization_id` 必须非空，`user_preferences.user_id` 应关联用户，`system_settings` 为平台作用域。
- `system_settings.setting_key` 全局唯一；`organization_settings(organization_id, setting_key)` 联合唯一；个人偏好以 `user_id` 主键/唯一键保证每用户一份。
- 对 `audit_logs.actor_type`、`actor_user_id`、`organization_id` 的组合制定 CHECK 与服务层校验；用户操作者须验证其组织 Membership，系统/AI/API Key 操作者按各自身份来源验证，不得错误要求所有平台事件都有用户成员关系。
- 多态资源引用由后端审计服务按资源类型和组织范围验证；资源删除后审计记录及名称快照保留，不因资源删除而级联删除审计历史。
- 追加式通过数据库权限和受控写入路径落实；普通应用角色不得 UPDATE/DELETE。归档和到期清理需有独立、受审计的受控流程。
- 配置键应有注册定义：作用域、值类型、Schema、默认值、可覆盖层级、允许范围和敏感级别；JSONB 内容不能仅依靠 `value_type` 字符串保证有效。
- 用户偏好只用于界面和个人体验；组织策略和平台强制规则在解析配置时优先级更高，不能被用户偏好覆盖。
- 所有配置写操作按平台管理员/组织管理员/用户本人权限执行；配置审计必须脱敏，不记录 Secret 原文、凭证密文或 Token。
- `ai_usage_records` 继续归属 AI 平台与任务模块，避免 48 张表统计重复。

---




### AUTH-06 测试用例领域历史操作者外键策略（第六项确认）

- **用户已确认采纳建议，并坚持 AUTH-06 方案 A：保留历史 User UUID 关联。**
- 0005 测试用例领域本轮识别的五个历史操作者外键统一采用 `ON DELETE RESTRICT`：
  - `test_case_generation_batches.requested_by_user_id`：生成批次发起人。
  - `test_case_candidates.created_by_user_id`：候选用例创建人。
  - `test_case_versions.created_by_user_id`：用例版本创建人。
  - `test_case_manual_reviews.reviewer_user_id`：人工审核人。
  - `test_case_reviewer_confirmations.confirmed_by_user_id`：Reviewer 确认人。
- User 逻辑删除后，上述字段继续保留 User UUID；只要仍有必须保留的测试用例历史记录引用该 User，最终物理删除就应由外键约束阻止。
- `test_case_manual_reviews.reviewer_name_snapshot` 可继续保留审核时的名称快照，但名称快照不能替代 `reviewer_user_id` 的历史关联，也不能据此将审核人外键改为 `ON DELETE SET NULL`。
- 本项覆盖的是本轮字段级设计规范与第三部分字段字典识别出的五个字段；字段字典列出了相关 FK，但未明确列出 `ON DELETE` 行为。正式 DDL 的实际约束仍须在后续同步核对中验证。
- 本项不代表 0005 以外的 User 外键已完成核查，也不授权修改正式字段级设计、字段字典、ER、DDL、迁移脚本或数据库。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、字段字典、DDL、迁移脚本或数据库。**

## 5. 复核变更日志

| 轮次 | 模块 | 记录结果 |
|---|---|---|
| 01 | 身份、组织与权限 | 完成第一轮关系复核；AUTH-01～AUTH-06 登记 |
| 02 | 项目与需求 | 完成第一轮关系及迁移规则复核；REQ-01～REQ-07 登记 |
| 03 | AI 平台与任务 | 完成第一轮生命周期及跨模块关系复核；AI-01～AI-11 登记 |
| 04 | 测试点管理 | 完成第一轮关系、历史、批次有效性与迁移规则复核；TP-01～TP-08 登记 |
| 05 | 测试用例与审核 | 完成第一轮版本生命周期、选点快照和审核关系复核；TC-01～TC-07 登记 |
| 06 | 文件存储与关联 | 完成第一轮字段、对象存储、附件关联和清理生命周期复核；FS-01～FS-09 登记 |
| 07 | AI Prompt 管理 | 完成第一轮模板、版本、变量、发布和 Attempt 快照关系复核；PR-01～PR-10 登记 |
| 08 | 操作审计与系统配置 | 完成第一轮审计日志、组织配置、个人偏好和平台配置复核；AS-01～AS-11 登记 |
| 09 | 身份、组织与权限（AUTH-01） | 从正式 DDL、字段字典和全库目标表清单交叉确认两张令牌表；AUTH-01 关闭 |
| 10 | 身份、组织与权限（AUTH-02） | 用户确认采用平台级/组织级双作用域 Role 模型；记录最终字段语义与唯一性规则，正式设计文件待同步 |
| 11 | 身份、组织与权限（AUTH-03） | 用户确认 `permissions.scope` 为 `organization` / `platform` 两类及 Role/Permission 分配规则；作用域组合强制约束的具体实现待细化，正式设计文件待同步 |
| 12 | 身份、组织与权限（AUTH-04 并发保护） | 用户确认采用 `READ COMMITTED`、独立 SQL 锁定组织后统计 Owner、多组织按固定顺序加锁及并发失败整事务重试规则；仅更新复核记录 |
| 13 | 身份、组织与权限（AUTH-05 邀请生命周期） | 用户确认同一组织同一规范化邮箱仅允许一条有效待处理邀请；重新发送创建新记录并撤销旧邀请、保留历史；默认有效期 7 天，以数据库时间判定过期；确认 pending/accepted/revoked/expired 四态及单向终态转换；确认已有 Membership 不存在/active/removed/suspended 四种接受处理规则；确认字段统一为 invited_email、invited_email_normalized、invited_by_user_id，并补充 status、updated_at；确认状态与时间戳映射、互斥规则及数据库时间过期校验边界；确认邀请对象 Advisory Lock、邀请行锁、Membership 行锁、Membership 唯一约束兜底、pending 部分唯一索引及事务回滚边界；待同步正式设计 |
| 14 | 身份、组织与权限（AUTH-06 Session 生命周期） | 用户确认 Session 认证必须同时校验 Token Hash、未撤销、未过期及 User 当前为 active；用户停用/删除时同一事务撤销全部有效 Session，恢复账户不恢复旧 Session；确认 Session 为用户级且采用 last_used_at；待同步正式设计并细化 Refresh Token、登出接口及清理策略 |
| 15 | 身份、组织与权限（AUTH-06 Refresh Token 方案） | 用户确认第一版不单独设计 Refresh Token，采用单 Token Session 模型；不新增独立 Refresh Token 字段/表或轮换机制；Session 续期、固定/滑动有效期及续期时是否轮换 Token 仍待决策 |
| 16 | 身份、组织与权限（AUTH-06 Session 固定有效期） | 用户确认第一版采用固定有效期，不自动续期；创建时使用数据库时间写入 expires_at，普通认证请求不延长，到期后重新登录；具体有效期时长仍待决策 |
| 17 | 身份、组织与权限（AUTH-06 Session 有效期时长） | 用户确认第一版 Session 固定有效期为 7 天；创建时按数据库当前时间加 7 天计算 expires_at，认证时按数据库时间判断是否过期 |
| 18 | 身份、组织与权限（AUTH-06 last_used_at 更新策略） | 用户确认认证成功后采用 5 分钟节流更新 last_used_at；未超过 5 分钟不写入；该字段不参与 Session 有效性判断，具体原子更新与并发实现待细化 |
| 19 | 身份、组织与权限（AUTH-06 单设备与全设备登出） | 用户确认单设备登出仅撤销当前 Session；全设备登出撤销该用户全部尚未撤销的 Session，完成后所有设备均须重新登录；接口实现细节待细化 |
| 20 | 身份、组织与权限（AUTH-06 Session 历史记录保留） | 用户确认已撤销或已过期的 Session 历史记录保留 90 天，超过保留期由定期任务物理删除；有效 Session 不得清理；清理任务具体实现待细化 |
| 21 | 身份、组织与权限（AUTH-06 User 删除后的 Session 历史保留） | 用户确认 User 删除后，其已撤销或已过期的 Session 历史仍保留至 90 天期限届满；删除事务先撤销全部尚未撤销的 Session；现有 user_sessions.user_id ON DELETE CASCADE 与保留规则冲突，外键关联/匿名化实现待正式设计阶段确定 |
| 22 | 身份、组织与权限（AUTH-06 last_used_at 原子更新与并发） | 用户确认采用单条条件 UPDATE 实现 5 分钟节流；使用 clock_timestamp()；依靠 PostgreSQL 行锁及 READ COMMITTED 条件重新检查处理并发；创建 Session 时初始化 last_used_at；UPDATE 影响 0 行不单独代表认证失败 |
| 23 | 身份、组织与权限（AUTH-06 Session 历史清理执行策略） | 用户确认清理任务每天执行一次，每批最多删除 1000 条符合 90 天保留期的已撤销/已过期 Session；超出批次上限的记录由后续执行继续处理；有效 Session 不得清理；具体 SQL、调度时区、批次排序、失败重试及并发控制待实现阶段细化 |
| 24 | 身份、组织与权限（AUTH-06 User 删除与 Session 历史关联） | 用户确认采用方案 A：User 删除采用逻辑删除并执行必要匿名化，保留 User UUID/历史关联；同一事务撤销其全部尚未撤销的 Session；Session 历史保留满 90 天并清理后，User 最终物理删除由独立流程处理；匿名化字段、最终物理删除准入条件及全库外键依赖仍待正式设计阶段核实 |
| 25 | 身份、组织与权限（AUTH-06 Membership 与邀请记录处理） | 用户确认 User 逻辑删除时将其 active/suspended Membership 更新为 removed 并保留历史；撤销该用户发出的 pending 邀请，保留 accepted/revoked/expired 历史；删除前按 Organization 主键升序锁定全部所属组织并检查有效 Owner，任何组织将失去最后一个有效 Owner 时拒绝删除；所有相关变更须在同一事务内原子执行 |
| 26 | 身份、组织与权限（AUTH-06 User 最终物理删除与历史外键依赖原则） | 用户确认采用方案 A：保留历史 User UUID 关联；必须保留的业务/审计历史继续关联已去标识化 User 主记录；只要仍有必须保留的数据引用该 User，就不得最终物理删除；物理删除为独立受控流程，须完成全库外键依赖和各自保留期限核查，Session 90 天清理仅是其中一项；0001～0002 盘点不代表已覆盖全部 48 张表 |
| 27 | 身份、组织与权限（AUTH-06 历史操作者外键物理删除策略） | 用户确认本轮识别的七个历史操作者外键统一采用 ON DELETE RESTRICT；保留历史 User UUID 关联，存在引用时阻止 User 最终物理删除；字段命名差异留待正式设计同步时统一 |
| 28 | 身份、组织与权限（AUTH-06 测试用例领域历史操作者外键策略） | 用户确认坚持方案 A；0005 测试用例领域识别的五个历史操作者外键统一采用 ON DELETE RESTRICT，保留 User UUID；审核人名称快照不能替代审核人外键；正式 DDL 约束仍待核对 |
| 29 | 文件存储与关联（0006 User 历史操作者外键策略） | 用户确认 stored_files.uploaded_by、file_attachments.attached_by、file_storage_configs.created_by 均为可空 User 外键并采用 ON DELETE RESTRICT；补齐 created_by 的字段字典及 DDL 外键约束遗漏列为正式设计同步事项；仅更新复核记录 |
| 30 | AI Prompt 管理（0007 User 历史操作者外键策略） | 用户确认 ai_prompt_templates.created_by、updated_by 与 ai_prompt_versions.created_by、published_by 均为可空 User 外键并采用 ON DELETE RESTRICT；模板表字段字典遗漏 created_by、updated_by，列为正式设计同步事项；仅更新复核记录 |
| 31 | 审计日志与系统配置（0008 User 外键删除策略） | 用户确认 audit_logs.actor_user_id、organization_settings.updated_by、system_settings.updated_by 采用 ON DELETE RESTRICT；user_preferences.user_id 采用 ON DELETE CASCADE，并在 User 逻辑删除事务中主动清理偏好；仅更新复核记录 |
| 32 | 复核记录自身一致性检查 | 修正 48/47 张表清单冲突的表述、0005 Reviewer 确认表名、测试点历史版本字段名、TC-04/TC-05 字段命名、Prompt Snapshot 的 Attempt 唯一性问题记录、Session 外键删除策略及 AUTH 问题台账表格结构；新增 REQ-08、TC-08 并明确 PR-03 |

---

## 6. 当前边界与下一步

- 本记录是复核问题台账，不是正式 ER 修订版，也不代表问题登记后已自动修改其他设计文件。
- 本文件中各条“本次仅更新复核记录”是对应历史记录形成时的操作范围说明，不代表当前分支的正式设计文件从未发生后续修订。此后 0001～0008 模块 DDL 设计文件已进行过同步修改；每个问题是否关闭，应以当前文件实际内容为准，而不能沿用旧记录中的历史状态。
- 待同步项应按当前正式设计逐项回查；只有目标文件已经完成修改并经回读确认，才可将对应问题关闭。实现阶段待细化项不应误标为设计缺陷，也不能在没有实现证据时标记为已完成。
- 未经证据确认的表名、字段、唯一性和业务规则不得自行补造。
- 第一轮模块复核已完成（8/8）。本次额外完成了本复核记录自身的一致性检查和可确认错误修正；仍未闭环的跨文件事项包括 REQ-08、TC-08、PR-03 及各模块原有待同步/待细化项。


### AUTH-06 User 删除后的去标识化规则（第一项确认）

- **用户已确认同意：** 方案 A 中的“匿名化”明确采用去标识化/伪匿名化方案，以兼顾直接身份信息保护与业务历史、审计关联的可追溯性；不将其表述为不可逆的完全匿名化。
- User 逻辑删除时保留 User UUID、创建时间及删除时间；将邮箱和规范化邮箱替换为不可投递且唯一的占位值；使原密码凭据立即失效并替换为不可登录的值；清除展示名称、头像关联、邮箱验证时间及最近登录时间；更新账号状态为 `deleted` 并写入 `deleted_at`。
- `email` 与 `email_normalized` 当前均为非空字段，且规范化邮箱具有唯一约束，因此不得简单置空；占位值必须满足字段约束并避免与现有账号冲突。
- 清除或按后续确认规则处理个人偏好；保留必要业务历史记录及其 User UUID 关联，不因账号逻辑删除而批量清空历史操作人。
- 审计日志仍须遵循追加式/不可变原则；但 `source_ip`、`user_agent`、`summary`、`metadata` 等可能包含个人信息的字段，尚需单独制定脱敏与保留规则，不能因本项确认而默认永久保留原始个人信息。
- 头像文件的个人信息处理、审计字段脱敏、成员关系和邀请记录的最终物理删除策略，以及所有 User 外键的 ON DELETE 行为，均未在本项中冻结，需继续核查。
- **本项只更新复核记录；未修改正式 ER、字段字典、DDL、迁移脚本或数据库。**


### AUTH-06 审计日志个人信息脱敏规则（第二项确认）

- **用户已确认同意：** User 逻辑删除时，对该用户作为操作者的历史审计记录执行一次受控隐私脱敏。
- 保留审计事件本身、`actor_user_id`、`actor_type`、`action`、资源类型与资源 ID、请求追踪关联 ID，以及原始 `created_at`；不因 User 逻辑删除而删除历史审计事件或清空操作者 UUID。
- 对该用户历史审计记录中的来源 IP（正式设计字段命名尚待统一：DDL 草案为 `ip_address`，字段字典为 `source_ip`）和 `user_agent` 执行脱敏/清除。
- 对 `summary` 与 `metadata` 中可识别个人身份的信息执行脱敏；同时继续禁止记录密码、验证码、Token、API Key、数据库密码、对象存储 Secret 等秘密。
- 脱敏仅允许由受控隐私维护流程执行；普通业务接口及普通应用业务账号不得获得审计记录 UPDATE/DELETE 权限。脱敏动作本身应留下独立审计记录。该受控隐私脱敏是对审计内容字段的严格限定例外，不代表允许修改/删除审计事件主体、操作者关联或事件时间，也不改变普通业务路径的追加式原则。
- 本项不等于冻结审计日志的整体保留期限；安全审计、普通业务审计、AI 使用量等数据的保留期限仍需单独确定。
- 审计日志字段命名及类型差异（例如 `ip_address/source_ip`、`actor_type` 枚举、`resource_id` 类型、`metadata` NULL 约束、`correlation_id` 是否纳入 DDL）仍待正式设计统一。
- **本项只更新复核记录；未修改正式 ER、字段字典、DDL、迁移脚本或数据库。**



### AUTH-06 User 逻辑删除后的 Membership 与邀请处理（第三项确认）

- **用户已确认：** User 逻辑删除时，将该用户所有状态为 `active` 和 `suspended` 的 Membership 更新为 `removed`，保留 Membership 原记录及其历史关联；已经为 `removed` 的 Membership 保持原状态。
- 此规则用于避免已删除 User 的 Membership 继续以活跃或停用成员身份出现在组织成员管理流程中，同时保留成员关系历史；不物理删除 Membership，也不因 User 逻辑删除而删除组织或其他成员数据。
- **用户已确认：** User 逻辑删除时，撤销该用户作为发起人的所有 `pending` Organization Invitation；已 `accepted`、`revoked` 或 `expired` 的邀请记录均保留原状态及历史关联。
- 邀请记录中的发起人 User UUID 保留，不因逻辑删除而清空；待处理邀请撤销应遵循 AUTH-05 已确认的邀请生命周期并发锁、行锁、数据库时间和状态迁移规则。
- **Owner 保护前置条件：** User 删除流程必须先覆盖该用户所属的全部组织，按 Organization 主键稳定升序锁定组织记录，并在锁定后通过独立 SQL 重新统计有效 Owner。若删除该 User 会导致任一组织失去最后一个有效 Owner，则整个删除操作必须拒绝；应先完成 Owner 转移或补充其他有效 Owner。
- Owner 检查、User 状态改为 `deleted`、Membership 状态更新、该用户发起的待处理邀请撤销、Session 撤销及已确认的去标识化/审计脱敏操作，必须在同一事务中保持原子性；任何步骤失败均回滚整个事务，不能留下部分删除状态。
- Membership 及邀请的具体字段、状态约束和外键行为仍须在正式设计同步阶段统一核对；尤其 DDL 草案与字段字典在邀请人字段命名上存在差异（`invited_by` / `invited_by_user_id`），不得将本次确认误认为已完成正式文件修订。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、DDL、迁移脚本或数据库。**


### AUTH-06 User 最终物理删除与历史外键依赖原则（第四项确认）

- **用户已确认采用方案 A：保留历史 User UUID 关联。**
- 历史业务记录中的创建人、上传人、分析发起人、问题确认人等 User 外键，不因 User 逻辑删除而清空；需要保留的业务历史继续关联已去标识化的 User 主记录。
- User 主记录作为历史关联主体保留；只要仍有必须保留的业务或审计数据引用该 User，就不得执行最终物理删除。
- 最终物理删除必须是独立、受控的生命周期流程，不是逻辑删除后的自动步骤；只有全部 User 外键依赖均完成保留期限核查，且依赖数据已依法依规达到清理条件并完成清理或合法解除关联后，才可评估是否准入。
- Session 的 90 天保留期及清理完成只是准入检查的一部分，不代表满足最终物理删除的全部条件。邮箱验证 Token、密码重置 Token、Membership、邀请、项目与需求历史、审计记录、个人偏好及其他模块中的 User 外键均须纳入全库依赖盘点。
- 对非空 User 外键，不得为了满足物理删除而擅自清空、删除或改写历史业务记录；如未来确需解除关联，必须另行提出明确的业务与数据保留依据，并经用户确认。
- 当前已盘点的 0001～0002 字段字典依赖仅为部分范围，不能据此宣称已覆盖全部 48 张目标表。剩余模块的 User 外键、外键删除行为及数据保留期限仍需逐模块核查。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、DDL、迁移脚本或数据库。**


### AUTH-06 历史操作者外键物理删除策略（第五项确认）

- **用户已确认：本轮识别出的七个历史操作者外键统一采用 ON DELETE RESTRICT，落实方案 A 的历史 User UUID 关联保留原则。**
- 涉及字段：
  - ai_providers.created_by
  - ai_providers.updated_by
  - ai_tasks.requested_by
  - test_point_batches.requested_by
  - test_points.created_by
  - test_points.updated_by
  - test_point_histories.created_by
- User 逻辑删除后，上述历史操作者字段继续保留 User UUID；不得因 User 最终物理删除而自动置空。
- 只要上述字段仍存在指向该 User 的记录，最终物理删除就应被数据库外键约束阻止。只有相关历史数据达到各自合法清理条件并完成清理后，才可重新评估 User 的物理删除准入。
- 本确认仅覆盖上述七个字段，不代表其他模块的 User 外键删除策略已经核查或统一；认证 Token、Session 等有独立生命周期的数据仍按各自已确认的保留与清理规则处理。
- 本轮同时发现字段命名差异：DDL 使用 requested_by、created_by、updated_by，字段字典部分位置使用 requested_by_user_id、created_by_user_id。正式设计同步时需统一命名；本次不擅自决定字段重命名。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、DDL、迁移脚本或数据库。**


### 0006 文件存储领域 User 历史操作者外键策略（确认）

- **用户已确认：** 延续 AUTH-06 方案 A，保留历史 User UUID 关联；本轮识别的三个文件存储领域用户操作者字段均采用 `ON DELETE RESTRICT`：
  - `stored_files.uploaded_by`：文件上传人，允许 NULL，外键关联 `users.id`。
  - `file_attachments.attached_by`：文件关联操作人，允许 NULL，外键关联 `users.id`。
  - `file_storage_configs.created_by`：存储配置创建人，允许 NULL，正式确认为外键关联 `users.id`。
- 三个字段允许 NULL，以支持系统生成文件、后台创建附件或自动初始化配置等没有实际用户操作者的场景；一旦记录 User UUID，该历史关联不得因 User 物理删除而自动清空。
- 只要上述字段仍存在指向某 User 的记录，最终物理删除该 User 就应由外键约束阻止；只有相关历史数据达到各自合法清理条件并完成清理后，才可重新评估物理删除准入。
- **正式设计差异：** `file_storage_configs.created_by` 已出现在 0006 字段级设计规范中，但未出现在全库字段字典对应表定义中；同时，字段级设计规范的主键、外键及约束清单未明确声明该字段到 `users.id` 的外键关系。正式设计同步时须将该字段补入全库字段字典，并在字段级设计/DDL 约束定义中明确 User 外键及 `ON DELETE RESTRICT`。
- `stored_files.uploaded_by` 与 `file_attachments.attached_by` 在字段级设计规范和全库字段字典中均已列为 User 外键，但尚未明确 `ON DELETE` 行为；正式设计同步时须补充 `ON DELETE RESTRICT`。
- 本项仅覆盖 0006 本轮识别的三个字段；不代表其他模块的 User 外键已完成核查，也不授权修改正式字段级设计、字段字典、ER、DDL、迁移脚本或数据库。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、字段字典、DDL、迁移脚本或数据库。**


### 0007 AI Prompt 管理领域 User 历史操作者外键策略（确认）

- **用户已确认：** 延续 AUTH-06 方案 A，保留历史 User UUID 关联；本轮识别的四个 AI Prompt 管理领域用户操作者字段统一采用 `ON DELETE RESTRICT`：
  - `ai_prompt_templates.created_by`：模板创建人，允许 NULL，外键关联 `users.id`。
  - `ai_prompt_templates.updated_by`：模板最后修改人，允许 NULL，外键关联 `users.id`。
  - `ai_prompt_versions.created_by`：Prompt 版本创建人，允许 NULL，外键关联 `users.id`。
  - `ai_prompt_versions.published_by`：Prompt 版本发布人，允许 NULL，外键关联 `users.id`。
- 四个字段允许 NULL，以支持系统自动创建、后台维护等没有实际用户操作者的场景；一旦记录 User UUID，该历史关联不得因 User 物理删除而自动清空。
- 只要上述字段仍存在指向某 User 的记录，最终物理删除该 User 就应由外键约束阻止；只有相关历史数据达到各自合法清理条件并完成清理后，才可重新评估物理删除准入。
- **正式设计差异：** `ai_prompt_templates.created_by` 与 `ai_prompt_templates.updated_by` 已出现在 0007 字段级设计规范中，并在其约束章节声明为 `users.id` 外键，但全库字段字典的 `ai_prompt_templates` 字段定义及约束矩阵均未列出这两个字段。正式设计同步时须补入字段字典，并明确其 User 外键及 `ON DELETE RESTRICT`。
- `ai_prompt_versions.created_by` 与 `ai_prompt_versions.published_by` 已在字段级设计规范和全库字段字典中列为 User 外键，但两份文档均未明确 `ON DELETE` 行为；正式设计同步时须补充 `ON DELETE RESTRICT`。
- 本项仅覆盖 0007 本轮识别的四个字段；不代表其他模块的 User 外键已完成核查，也不授权修改正式字段级设计、字段字典、ER、DDL、迁移脚本或数据库。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、字段字典、DDL、迁移脚本或数据库。**


### 0008 审计日志与系统配置领域 User 外键删除策略（确认）

- **用户已确认：** 延续 AUTH-06 历史关联保留原则，以下三个历史操作者字段采用 `ON DELETE RESTRICT`：
  - `audit_logs.actor_user_id`：审计事件操作者，允许 NULL，外键关联 `users.id`。
  - `organization_settings.updated_by`：组织配置最后修改人，允许 NULL，外键关联 `users.id`。
  - `system_settings.updated_by`：平台配置最后修改人，允许 NULL，外键关联 `users.id`。
- 上述三个字段允许 NULL，以支持系统、后台任务或无实际用户操作者的场景；一旦记录 User UUID，必须保留历史关联，不得因 User 物理删除而自动置空。只要仍有必须保留的记录引用该 User，最终物理删除就应被外键约束阻止。
- **用户已确认：** `user_preferences.user_id` 采用 `ON DELETE CASCADE`。用户偏好属于个人体验数据，不作为必须长期保留的业务历史操作者关联。
- User 逻辑删除时，应在同一事务内主动删除该 User 对应的 `user_preferences` 记录；数据库级 `ON DELETE CASCADE` 作为最终物理删除时的额外保障。该偏好记录不应成为 User 最终物理删除的历史关联阻碍。
- **正式设计差异：** 0008 字段级设计规范与全库字段字典均将上述四个字段定义为 User 外键，但未明确其 `ON DELETE` 行为。正式设计同步时须分别补充三项 `RESTRICT` 和一项 `CASCADE`，并明确 User 逻辑删除时偏好记录的事务内清理规则。
- 本项仅覆盖 0008 本轮识别的四个字段；不代表其他模块或全库所有 User 外键的删除行为已完成核查。审计日志的个人信息脱敏、保留期限及字段命名/类型差异仍按此前已确认事项和待同步事项处理，不因本项确认而视为全部闭环。
- **本次仅更新复核记录；未修改正式 ER、字段级设计、全库字段字典、DDL、迁移脚本或数据库。**
