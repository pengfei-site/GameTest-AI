# 第十一部分：全库多租户复合外键与租户作用域矩阵（MERGE-02）

**适用分支：** release/v2.0.0  
**核验日期：** 2026-12-02  
**范围：** 0001～0008 共 54 张目标表；涵盖组织、项目、父子资源、历史版本、AI 执行链、Prompt 资产、文件、审计和个人/系统配置。  
**定位：** 本文是 MERGE-02 的跨领域权威矩阵。各领域 DDL 中的 MERGE-02 补充条款继续保留为详细 SQL/触发器实现规范；本矩阵统一列出必须成立的关系、候选键、作用域判定和剩余工程验收。

---

## 1. 总体原则

### 1.1 不把 organization_id 机械添加到所有表

数据分为四种作用域：

| 类型 | 语义 | 典型对象 | 约束方式 |
|---|---|---|---|
| 全局身份/平台资源 | 不属于某个组织 | users、organizations、permissions、平台 Provider/Model/Prompt、system_settings | 全局主键/唯一键；被组织资源引用时显式校验作用域 |
| 组织资源 | 明确属于一个组织 | projects、AI Tasks、测试点/用例、文件、organization_settings | organization_id NOT NULL；组织复合候选键与复合 FK |
| 可共享平台资产 | organization_id NULL 表示平台级，非 NULL 表示组织级 | AI Provider/Model、Storage Config、Prompt Template/Version/Variable | 单列 FK 保证存在 + NULL-safe 作用域触发器；禁止依赖默认 MATCH SIMPLE |
| 用户个人资源/历史操作者 | 属于全局 User，不因当前组织成员资格变化而改变历史归属 | user_sessions、user_preferences、审计 actor、历史 created_by/reviewer | User 全局 FK；需要“当前组织成员”语义的业务动作另引用 Membership |

### 1.2 复合外键的标准层级

- **T0 全局实体：** 单列 FK → 全局实体主键。
- **T1 组织实体：** UNIQUE(organization_id, id) + FK(organization_id, parent_id)。
- **T2 项目实体：** UNIQUE(organization_id, project_id, id) + 同组织同项目复合 FK。
- **T3 版本/子资源实体：** 将父实体身份一并带入 FK，例如 (organization_id, project_id, test_point_id, history_id)。
- **T4 执行上下文：** 同时校验 Task、Attempt、Provider、Model、Prompt Snapshot 等执行链上下文；可空关联组必须整组为空或整组有效。
- **NULL 作用域资源：** 允许平台级和组织级共存的引用，采用单列 FK + 数据库触发器使用 IS NOT DISTINCT FROM / 明确平台可共享规则；不得用普通复合 FK 的 MATCH SIMPLE 代替 NULL-safe 作用域检查。

### 1.3 通用约束规则

1. 任何组织级子记录引用组织级父记录，必须同时验证 organization_id。
2. 项目级子记录引用项目级父记录，必须同时验证 organization_id 与 project_id。
3. 引用版本、历史或审核记录时，必须同时验证其主体、父批次/Task 和版本归属，不能只验证 UUID 存在。
4. 所有可选复合引用必须增加 CHECK，确保引用列整组 NULL 或整组非 NULL；不得因 MATCH SIMPLE 的部分 NULL 绕过校验。
5. 历史、审计、审核、Usage、执行快照和来源链默认 ON DELETE RESTRICT；不得以 CASCADE 清除可追溯记录。
6. User 是全局身份。历史操作者只要求 User 存在并 RESTRICT；需要当前成员资格的 Reviewer/审批行为另以 (organization_id,user_id) 引用 Membership。Membership FK 只证明该用户有该组织的成员记录；执行审核/确认动作时还必须在同一业务事务验证 Membership.status=active 和所需权限，removed/suspended 历史行仅用于保留归属，不赋予当前操作权。
7. 复合 FK 的父列组合必须有真实 UNIQUE/PRIMARY KEY 候选键。不能引用“看起来唯一”但未建唯一约束的列组合。
8. 触发器必须覆盖 INSERT 和所有可能改变作用域的 UPDATE；父作用域行应使用 FOR SHARE 等锁定方式，防止子表写入与父作用域变更并发穿透。
9. 已被引用的组织作用域、Provider/Model 归属、Prompt 资产归属、Storage Config 归属不得原位迁移；应创建新资源并保留旧引用。
10. 任何触发器或服务校验都不能替代可表达的普通复合 FK；反之，普通 FK 也不能替代平台 NULL-safe、Membership 有效性或多态资源存在性校验。

---

## 2. 0001 身份与组织（10 张）

| 表 | 作用域 | 必须成立的引用/候选键 | 说明 |
|---|---|---|---|
| users | 全局 | PK(id)、UNIQUE(email_normalized) | User 不带 organization_id |
| organizations | 全局根实体 | PK(id)、UNIQUE(slug) | 组织边界根 |
| roles | 平台或组织 | organization_id NULL=平台；非 NULL→organizations(id) | 组织角色和平台预置角色并存 |
| permissions | 全局权限定义 | UNIQUE(scope,code) | scope 由数据库规则限制 |
| memberships | 组织 | UNIQUE(org,user)、UNIQUE(org,id)；org→organizations；user→users；role→roles | role 作用域必须为平台 NULL 或等于 Membership.organization_id |
| role_permissions | 角色权限关联 | PK(role_id,permission_id)；role→roles；permission→permissions | 触发器校验 Role 与 Permission 的 scope 兼容 |
| user_sessions | 全局 User | user_id→users(id) | Session 不伪造组织归属 |
| email_verification_tokens | 全局 User | user_id→users(id) | Token 生命周期按既定规则 |
| password_reset_tokens | 全局 User | user_id→users(id) | Token 生命周期按既定规则 |
| organization_invitations | 组织 | org→organizations；role→roles；inviter→users | role 作用域必须为平台 NULL 或当前组织 |

**已冻结的作用域保护：**

- Membership 与 Invitation 的 role_id 单列 FK 只保证角色存在；由 enforce_organization_role_scope 触发器保证角色属于平台或当前组织。
- 已被 Membership、Invitation 或 role_permissions 引用的 Role，不得原位改变 organization_id/is_system。
- 已被 role_permissions 引用的 Permission，不得原位改变 scope。
- User 历史操作者不要求当前 Membership；Reviewer 业务动作须另行引用 Membership。
- 不允许把跨组织用户的全局身份误判为跨租户资源泄漏；租户隔离依赖业务资源的 organization_id 和授权检查。

---

## 3. 0002 项目与需求（6 张）

| 表 | 作用域 | 必须成立的父子关系 |
|---|---|---|
| projects | 组织 | UNIQUE(org,id)；organization_id→organizations |
| requirement_documents | 组织/项目 | UNIQUE(org,project,id)；(org,project)→projects(org,id) |
| requirement_document_versions | 组织/文档 | UNIQUE(org,document,id)、UNIQUE(org,document,version_number)；(org,document)→documents(org,id) |
| requirement_analysis_jobs | 组织/项目/文档/文档版本 | (org,project,document)→documents；(org,document,document_version)→versions；Job 与项目/文档组合必须一致 |
| requirement_analyses | 组织/项目/文档/Job | (org,project,job_id)→Jobs；(org,project,document)→Documents；(org,document,document_version)→Versions；job_id 唯一约束保证一个 Job 最多一条最终 Analysis |
| requirement_question_resolutions | 组织/项目/Analysis | (org,project)→Projects；(org,project,analysis_id)→Analyses；resolved_by→全局 Users |

**当前指针：**

- requirement_documents.current_version_id 必须通过包含 document_id 的复合 FK 绑定该文档自己的版本；不得只用 (organization_id,current_version_id) 允许误指向同组织另一文档的版本。
- projects/current_analysis 指针（若由项目保存）必须通过 organization_id、project_id、document_id 等完整父级上下文绑定 Analysis；不能只校验 Analysis UUID。
- 循环指针 FK 在所有相关表创建后分阶段添加；不得为了迁移顺序删除约束。
- 版本/Analysis/问题解决记录均 RESTRICT 保留历史。

---

## 4. 0003 AI 平台与任务调度（6 张）

| 表 | 作用域 | 必须成立的引用/候选键 |
|---|---|---|
| ai_providers | 平台或组织 | organization_id NULL=平台；非 NULL→organizations；UNIQUE(id,organization_id) 或等效候选键 |
| ai_model_configs | 与 Provider 同作用域 | provider_id→Provider；Model.organization_id 必须与 Provider.organization_id NULL-safe 相等；UNIQUE(org,provider,id) |
| ai_tasks | 组织/项目 | UNIQUE(org,id)、UNIQUE(org,project,id)；(org,project)→Projects；可选 Job 使用 (org,project,job_id)→Analysis Jobs |
| ai_task_attempts | 组织/Task | UNIQUE(org,task,id)、UNIQUE(org,task,attempt_number)；(org,task_id)→Tasks(org,id) |
| ai_task_events | 组织/Task/可选 Attempt | (org,task)→Tasks；可选 (org,task,attempt_id)→Attempts(org,task,id)；attempt_id 与复合键整组 NULL/有效 |
| ai_usage_records | 组织/Task/Attempt | (org,task)→Tasks；(org,task,attempt_id)→Attempts；attempt_id 不得 UNIQUE，一个 Attempt 可有多条 Usage |

**Provider/Model NULL-safe 规则：**

1. Provider.organization_id NULL 表示平台级；非 NULL 表示组织级。
2. Model 必须与 Provider 的 organization_id 使用 IS NOT DISTINCT FROM 比较，且 provider_id 必须指向该 Provider。
3. 组织 Task 可选择平台 Provider/Model 或同组织 Provider/Model；不允许选择其他组织的配置。
4. Task 创建时固定 Provider/Model；Attempt 实际执行配置必须与 Task 固定配置一致。
5. Usage 的 Provider/Model 必须与所属 Attempt 的实际调用配置一致。
6. 作用域检查采用单列 FK 保证存在 + 触发器校验作用域；不能直接使用普通复合 FK 将平台 NULL 错误排除，也不能让 MATCH SIMPLE 跳过检查。
7. Provider.organization_id、Model.organization_id/provider_id 在被引用后不得原位迁移；新配置使用新记录。
8. MERGE-01 已冻结：每个 Prompt-managed Attempt 一条 Snapshot；Snapshot.attempt_id UNIQUE；Attempt 不冗余保存 prompt_snapshot_id/prompt_version_id。

---

## 5. 0004 测试点（11 张）

| 表 | 作用域 | 必须成立的关系 |
|---|---|---|
| test_point_batches | 组织/项目 | UNIQUE(org,project,id)；(org,project)→Projects |
| test_points | 组织/项目 | UNIQUE(org,project,id)；(org,project)→Projects |
| test_point_histories | 组织/项目/测试点 | 精确引用 test_points(org,project,id)；来源 Batch 与来源 Task 必须同项目 |
| test_point_sources | 组织/项目/历史版本 | 精确引用 history；Requirement Analysis 来源必须同组织/项目/文档上下文 |
| test_point_batch_tasks | 组织/项目/批次/Task | project_id NOT NULL；UNIQUE(org,project,batch,task_id)；同时引用同项目 Batch 和 AI Task |
| ai_task_regeneration_sources | 组织/项目/新旧批次与 Task/历史版本 | 新批次/新 Task 与来源批次/来源 Task/来源 History 均同组织同项目；新旧批次 Task 关联必须真实存在 |
| test_point_review_records | 组织/项目/测试点历史/Task | 精确引用 history；可选 ai_task 必须同组织同项目 |
| test_point_manual_reviews | 组织/项目/历史版本/Reviewer | 精确引用 history；reviewer_user_id→memberships(org,user)，动作时另校验 Membership active 与权限 |
| test_point_reviewer_confirmations | 组织/项目/审核记录/Reviewer | 精确引用 Review Record；reviewer_user_id→memberships(org,user) |
| test_point_validations | 组织/项目/历史版本/重试链 | 精确引用 history；retry_of 必须属于同组织/项目/测试点/历史版本/validation_group；triggered_by 需要当前 Membership 时引用 memberships(org,user) |
| test_point_version_statuses | 组织/项目/历史版本 | 与 history 一对一；UNIQUE(org,history_id)，精确绑定同一测试点历史版本 |

**重点：** test_point_batch_tasks 的 project_id 是防止同组织跨项目串接的必要上下文；历史版本来源必须引用该 Batch-Task 关联，而不是分别引用两个“都存在”的父记录。所有历史引用 RESTRICT。

---

## 6. 0005 测试用例（9 张）

| 表 | 作用域 | 必须成立的关系 |
|---|---|---|
| test_case_generation_batches | 组织/项目 | UNIQUE(org,project,id)；→ Projects(org,id) |
| test_case_batch_points | 组织/项目/批次/测试点历史 | → Batch、Test Point、精确 History；UNIQUE(org,project,batch,test_point) |
| test_case_generation_batch_tasks | 组织/项目/批次/Task | → 同项目 Batch 与 AI Task；UNIQUE(org,project,batch_id,task_id) |
| test_case_candidates | 组织/项目/生成批次/来源选点 | → Batch；可选来源 Batch Point 必须同批次 |
| test_case_versions | 组织/项目/Candidate/来源 Task | → Candidate；可选 source_task→同组织同项目 AI Task；UNIQUE(org,project,candidate,id) |
| test_case_validations | 组织/项目/Candidate/Version | 精确绑定同一 Candidate 的 Version；校验重试链同组同版本 |
| test_case_review_records | 组织/项目/Candidate/Version/AI 执行上下文 | 精确绑定 Version；可选 Task/Attempt 必须同 Task；Model/Prompt 作用域合法 |
| test_case_manual_reviews | 组织/项目/Candidate/Version/Reviewer | 精确绑定 Version；Reviewer 必须引用 Membership(org,user) |
| test_case_reviewer_confirmations | 组织/项目/Candidate/Version/Review Record/Reviewer | Review Record 必须属于同一 Candidate 和 Version；Reviewer 必须引用 Membership(org,user) |

**Candidate.current_version_id：** 使用 (org,project,candidate,current_version_id) → test_case_versions(org,project,candidate,id) 循环复合 FK，后置创建。

**AI Reviewer 上下文：** ai_task_id 与 task_attempt_id 必须整组为空或有效；非空时以 (org,task,attempt) 复合 FK 引用 Attempt。Model/Prompt 使用 0003/0007 的平台/组织 NULL-safe 规则。

本矩阵不定义测试用例审核政策或发布门禁；不得把 0004 的项目级测试点审核策略套用到 0005。

---

## 7. 0006 文件存储（4 张）

| 表 | 作用域 | 必须成立的关系 |
|---|---|---|
| stored_files | 组织 | organization_id NOT NULL；UNIQUE(org,id)；org→organizations |
| file_storage_configs | 平台或组织 | organization_id NULL=平台；非 NULL→organizations；平台/组织默认配置分别使用部分唯一索引 |
| file_storage_objects | 组织/文件/存储配置 | (org,file_id)→stored_files(org,id)；storage_config_id 单列 FK + NULL-safe 作用域触发器 |
| file_attachments | 组织/文件/多态业务资源 | (org,file_id)→stored_files(org,id)；resource_type/resource_id 由严格白名单触发器或同事务服务校验目标存在和组织一致 |

**当前已列出的附件目标白名单：**

- project → projects
- requirement_document → requirement_documents
- requirement_document_version → requirement_document_versions
- test_case_generation_batch → test_case_generation_batches

此白名单是当前已登记范围，不得擅自推断还支持其他资源类型。新增 resource_type 必须同步更新 DDL 白名单触发器、服务校验和自动化测试。多态目标不能被描述成已由普通 FK 保证。由于多态目标没有普通 FK，目标对象删除、归档或 organization_id 变更时必须反向检查 file_attachments：存在有效附件时拒绝删除/迁移，或在同一事务中按业务规则先解绑；附件插入与目标删除/迁移必须使用一致的父行锁协议，避免并发产生孤儿附件。

文件删除、恢复和 7 天默认延迟规则不因本矩阵改变；所有物理对象与附件历史引用 RESTRICT。

---

## 8. 0007 AI Prompt（4 张）

| 表 | 作用域 | 必须成立的关系 |
|---|---|---|
| ai_prompt_templates | 平台或组织 | organization_id NULL=平台；scope 与 NULL 状态一致；组织级模板→organizations |
| ai_prompt_versions | 与 Template 同作用域 | template_id→Template；organization_id 与 Template.organization_id 使用 IS NOT DISTINCT FROM；UNIQUE(template_id,id) |
| ai_prompt_variables | 与 Version/Template 同作用域 | prompt_version_id→Version；template_id、organization_id 必须与 Version/Template 一致 |
| ai_prompt_execution_snapshots | 执行 Task 的组织 | organization_id NOT NULL；(org,task)→Tasks；(org,task,attempt)→Attempts；attempt_id UNIQUE；同 Task 根快照复合自引用 |

**平台资产与执行租户必须区分：**

- 平台 Prompt Template/Version/Variable 的 organization_id 可以 NULL。
- 执行 Snapshot 永远属于执行 Task 的 organization_id，不能因为使用平台 Prompt 而变成 NULL。
- 平台模板可供任意允许使用的平台组织 Task；组织模板只能供同组织 Task 使用。
- Snapshot 的 Prompt Version 必须属于指定 Template，且模板作用域必须允许当前执行组织。
- Snapshot/Attempt 基数遵循 MERGE-01，不得回退为跨 Attempt 共用同一 Snapshot 行。

---

## 9. 0008 审计与系统配置（4 张）

| 表 | 作用域 | 必须成立的关系 |
|---|---|---|
| audit_logs | 平台或组织 | organization_id 可 NULL；task_id 非 NULL 时 organization_id 必须非 NULL，(org,task)→ai_tasks(org,id)；actor_user_id→全局 users |
| organization_settings | 组织 | organization_id NOT NULL→organizations；UNIQUE(org,setting_key)；updated_by→全局 users |
| user_preferences | 全局 User | UNIQUE(user_id)；user_id→users；不添加 organization_id |
| system_settings | 平台 | 不添加 organization_id；updated_by→全局 users |

audit_logs.resource_type/resource_id 是多态资源标识，当前设计由产生审计记录的业务事务保证资源归属与组织上下文一致；不能声称该多态关系已被普通 FK 完整保护。actor_user_id 是历史操作者，不要求当前 Membership。

---

## 10. 全库候选键与复合 FK 实施顺序

### 10.1 父表候选键优先清单

至少保证下列候选键在引用它们的 FK 创建前真实存在：

- organizations(id)；projects(org,id)。
- requirement_documents(org,id)、(org,project,id)；requirement_document_versions(org,id)、(org,document,id)、(org,document,id/version_number)；requirement_analysis_jobs(org,project,id)；requirement_analyses(org,project,id) 及完整文档上下文候选键。
- ai_providers(id,organization_id) 或等效候选键；ai_model_configs(org,provider,id)；ai_tasks(org,id)、(org,project,id)；ai_task_attempts(org,id)、(org,task,id)。
- test_point_batches(org,project,id)；test_points(org,project,id)；test_point_histories(org,project,id)、(org,project,test_point,id)；test_point_batch_tasks(org,project,batch,task)。
- test_case_generation_batches(org,project,id)；test_case_batch_points(org,project,batch,id)；test_case_candidates(org,project,id)；test_case_versions(org,project,candidate,id)；test_case_review_records(org,project,candidate,test_case_version_id,id)。
- stored_files(org,id)；ai_prompt_versions(template,id)；ai_prompt_execution_snapshots(org,task,id)。

以上为跨域引用最低候选键集合。各 DDL 还可保留自身业务唯一键；不得用业务唯一键替代组织/项目上下文候选键。

### 10.2 建议迁移/建表顺序

1. 先创建全局根实体：users、organizations、permissions。
2. 创建组织角色/成员及平台/组织配置资源；先建立普通 PK/UNIQUE，再创建其可表达的 FK。
3. 创建 projects、Provider、Storage Config、Prompt Template 等根资源。
4. 创建文档、批次、Task、文件、Prompt Version 等第一层子资源。
5. 创建 Analysis、Attempt、History、Candidate、Prompt Variable、Storage Object 等第二层资源。
6. 创建 Version、Review、Validation、Confirmation、Usage、Event、Snapshot、Attachment、Audit 等深层引用资源。
7. 所有相关表创建后，后置添加 current pointer 循环 FK、状态汇总 FK、自引用 FK 和跨表复合 FK。
8. 最后安装作用域触发器、父作用域不可变触发器、Membership 资格检查和多态目标分派触发器；实际部署时必须保证触发器先于允许写入的业务流开放。
9. 历史数据回填后再 VALIDATE CONSTRAINT；不允许在未清理异常数据时强行标记约束有效。

### 10.3 可选列组 CHECK 模式

任何包含多个可选业务 ID 的复合 FK（例如 task_id + attempt_id、source_batch_id + source_ai_task_id）必须明确采用以下逻辑等价检查；organization_id/project_id 等必填租户上下文列不纳入此 CHECK：

- 所有可选业务 ID 均 NULL；或
- 所有可选业务 ID 均 NOT NULL。

对于允许平台 NULL 的作用域字段，不使用上述可选业务引用模式，而采用单列 FK + NULL-safe 触发器。

---

## 11. MERGE-02 剩余工程验收清单

- [ ] 将本矩阵中的父候选键与复合 FK 全部落实到最终 PostgreSQL DDL；逐条核对约束名称、列顺序、父列唯一性、ON DELETE 策略。
- [ ] 统一各领域 DDL 补充段与实际 CREATE TABLE/ALTER TABLE 主体，避免“文档末尾有 SQL 但正式迁移脚本未包含”。
- [ ] 0001：Membership/Invitation Role 作用域、Role/Permission scope 不可原位变更并发测试。
- [ ] 0002：Document current_version、Project current_analysis 循环复合 FK 和 Job/Analysis 文档版本一致性测试。
- [ ] 0003：Provider/Model 平台 NULL 与组织作用域组合测试；Task/Attempt/Usage Provider/Model 一致性；Attempt/Usage/Event 跨 Task 串接拒绝测试。
- [ ] 0004：Batch-Task 项目归属、History 来源 Batch/Task、Reviewer Membership、Validation retry chain、Version Status 精确版本归属测试。
- [ ] 0005：九表完整复合 FK、Candidate.current_version、AI Reviewer Attempt、Prompt/Model 作用域和 Membership 测试。
- [ ] 0006：Storage Config 平台/组织作用域、Attachment 白名单目标存在性/组织一致性、目标删除并发测试。
- [ ] 0007：Template/Version/Variable NULL-safe 作用域、Snapshot Task/Attempt/Root Snapshot 一致性测试。
- [ ] 0008：Audit Task 复合归属、平台级审计空组织场景、历史 User 与个人偏好规则测试。
- [ ] 每个负向测试至少覆盖：跨组织引用、同组织跨项目引用、同项目跨父资源引用、部分 NULL 绕过、父作用域并发变更。
- [ ] 对所有触发器验证 INSERT 与 UPDATE 两条路径；并发场景使用真实 PostgreSQL 多事务测试。
- [ ] 历史迁移异常记录进入隔离清单；不能证明归属的旧记录不伪造 organization_id/project_id/操作者或父资源。

**MERGE-02 设计结论：** 全库组织/项目/父子资源作用域规则与候选键/复合引用矩阵已统一；不代表所有约束已经写入最终生产 DDL，也不代表历史数据已通过约束验证。只有完成上述 PostgreSQL DDL 集成、数据回填、VALIDATE CONSTRAINT 和自动化并发/负向测试后，才能关闭工程验收。


### 7.1 多态附件反向完整性

file_attachments 的 INSERT/UPDATE 触发器只保证写入瞬间目标存在且同组织，不能单独阻止目标随后被删除或迁移组织。对当前白名单四类目标，必须补充目标侧 DELETE/organization_id UPDATE 保护，或由受控服务事务对目标行加锁并检查有效附件引用；目标行删除/迁移与附件创建使用一致锁顺序。若后续资源类型无法可靠实现反向保护，应改为显式关联表，而不是接受孤儿附件。


## 0005-D01～D05 字段名同步覆盖（2026-12-02）

- `test_case_generation_batch_tasks` 的 AI Task 引用列统一为 `task_id`；Reviewer 实际执行记录仍使用 `ai_task_id` + `task_attempt_id`。
- 0005 四类校验/审核记录统一使用 `test_case_version_id`，候选上下文复合引用列为 `(organization_id, project_id, candidate_id, test_case_version_id)`。
- Candidate 当前版本循环 FK 的子列必须是 `(organization_id, project_id, id, current_version_id)`，不得使用 Candidate 不存在的 `candidate_id` 列。
- Candidate 来源批次 `generation_batch_id` 必填；可选 `source_batch_point_id` 非空时必须引用同一批次的选点记录。
- Batch 任务关系的 `task_role`、`execution_order`、`relation_status` 是关联表自身字段，不与 AI Task 的类型/状态混用。

本覆盖条款仅统一矩阵中的字段名和列组合。父候选键存在性、全部 FK 的 ON DELETE、可选列组 CHECK、模型/Prompt 作用域触发器及 PostgreSQL 动态测试仍须独立执行验收。
