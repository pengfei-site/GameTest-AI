# GameTest-AI V2.0 数据库最终设计基线与 Alembic 迁移实施规范

*   **项目**：GameTest-AI
*   **设计版本**：V2.0
*   **文档类型**：全库数据库整合审查
*   **覆盖迁移**：0001～0008
*   **目标数据库**：PostgreSQL 16+
*   **目标表数量**：54 张
*   **旧数据库**：SQLite，实际 16 张表
*   **当前状态**：全库整合审查中
*   **实施限制**：当前阶段只进行设计，不修改代码、不执行 DDL、不操作 GitHub

---

# 一、整合目标与设计边界

## 1.1 整合目标

本阶段将 8 个领域的数据库设计合并为一套完整的数据库规范，解决单独设计时可能出现的结构冲突。

重点检查：

1.  全部目标表是否齐全，是否存在重复建表。
2.  主键、外键、复合外键是否统一。
3.  组织级业务数据是否具备完整租户隔离。
4.  跨领域外键是否存在遗漏。
5.  循环外键是否能够按 Alembic 顺序创建。
6.  历史版本和 AI 执行快照是否具备不可变性。
7.  各领域状态是否存在混用。
8.  删除策略是否会意外破坏历史记录。
9.  索引是否覆盖主要查询场景。
10.  旧 SQLite 数据是否能够安全迁移。

## 1.2 目标技术架构

| 层级 | 技术 |
| --- | --- |
| 数据库 | PostgreSQL |
| ORM | SQLAlchemy 2 |
| Schema 迁移 | Alembic |
| 后端 | Python + FastAPI |
| 数据校验 | Pydantic v2 |
| 异步任务 | Redis + Celery |
| 文件存储 | MinIO / S3 兼容存储 |
| 前端 | React + Vite + TypeScript |
| 数据库访问 | 应用服务层统一管理 |

采用模块化单体架构，暂不拆分微服务。

## 1.3 目标部署模式

同一套数据库结构需要支持：

*   SaaS 多组织共享数据库。
*   客户独立部署。
*   客户独立数据库。
*   客户独立服务实例。

数据库设计不能将 SaaS 专属业务规则硬编码为唯一部署方式。

---

# 二、54 张目标表最终清单

## 2.1 0001\_identity\_organization：身份与组织

共 10 张。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 1 | `users` | 用户主体 |
| 2 | `organizations` | 组织主体 |
| 3 | `roles` | 角色定义 |
| 4 | `permissions` | 权限定义 |
| 5 | `memberships` | 用户与组织成员关系 |
| 6 | `role_permissions` | 角色权限关联 |
| 7 | `user_sessions` | 用户会话 |
| 8 | `email_verification_tokens` | 邮箱验证令牌 |
| 9 | `password_reset_tokens` | 密码重置令牌 |
| 10 | `organization_invitations` | 组织邀请 |

## 2.2 0002\_project\_requirement：项目与需求

共 6 张。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 11 | `projects` | 项目主体 |
| 12 | `requirement_documents` | 需求文档主体 |
| 13 | `requirement_document_versions` | 需求文档历史版本 |
| 14 | `requirement_analysis_jobs` | 需求分析业务 Job |
| 15 | `requirement_analyses` | 需求分析记录 |
| 16 | `requirement_question_resolutions` | 需求问题确认记录 |

## 2.3 0003\_ai\_platform\_tasks：AI 平台与任务

共 6 张。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 17 | `ai_providers` | AI 服务提供商 |
| 18 | `ai_model_configs` | 模型配置 |
| 19 | `ai_tasks` | AI 任务主体 |
| 20 | `ai_task_attempts` | AI 任务执行尝试 |
| 21 | `ai_task_events` | AI 任务事件 |
| 22 | `ai_usage_records` | AI 使用量记录 |

## 2.4 0004\_test\_point\_domain：测试点领域

共 11 张。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 23 | test_point_batches | 测试点业务批次 |
| 24 | test_points | 测试点主体 |
| 25 | test_point_histories | 测试点历史版本 |
| 26 | test_point_sources | 测试点需求来源 |
| 27 | test_point_batch_tasks | 测试点批次与 AI Task 关联 |
| 28 | test_point_review_records | 测试点历史版本 AI Reviewer 审核 |
| 29 | test_point_manual_reviews | 测试点历史版本人工审核 |
| 30 | test_point_reviewer_confirmations | AI Reviewer 多人确认 |
| 31 | test_point_validations | 测试点历史版本 Python Validator 校验记录 |
| 32 | test_point_version_statuses | 测试点历史版本审核与质量校验状态汇总 |
| 33 | ai_task_regeneration_sources | 用户主动重新生成的 Task 与来源批次、Task、历史版本追溯 |

## 2.5 0005\_test\_case\_domain：测试用例领域

共 9 张。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 34 | test_case_generation_batches | 用例生成业务批次 |
| 35 | test_case_batch_points | 批次选中的测试点 |
| 36 | test_case_generation_batch_tasks | 用例生成批次与 AI Task 关联 |
| 37 | test_case_candidates | 用例候选主体 |
| 38 | test_case_versions | 用例历史版本 |
| 39 | test_case_validations | 用例校验记录 |
| 40 | test_case_review_records | AI Reviewer 审核记录 |
| 41 | test_case_manual_reviews | 人工审核记录 |
| 42 | test_case_review_confirmations | Reviewer 确认记录 |

## 2.6 0006\_file\_storage：文件存储

共 4 张。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 43 | stored_files | 文件元数据 |
| 44 | file_storage_objects | 物理存储对象 |
| 45 | file_attachments | 文件业务关联 |
| 46 | file_storage_configs | 文件存储配置 |

## 2.7 0007\_ai\_prompt\_domain：Prompt 管理

共 4 张。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 47 | ai_prompt_templates | Prompt 模板 |
| 48 | ai_prompt_versions | Prompt 版本 |
| 49 | ai_prompt_variables | Prompt 变量 |
| 50 | ai_prompt_execution_snapshots | Prompt 执行快照 |

## 2.8 0008\_audit\_system\_config：审计与系统配置

共 4 张。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 51 | audit_logs | 操作审计 |
| 52 | organization_settings | 组织配置 |
| 53 | user_preferences | 用户偏好 |
| 54 | system_settings | 平台配置 |

### 2.9 表数量核对

| 迁移 | 表数量 |
| --- | --- |
| 2 | 10 |
| 3 | 6 |
| 4 | 6 |
| 5 | 9 |
| 6 | 9 |
| 7 | 4 |
| 8 | 4 |
| 9 | 4 |
| **合计** | **52** |

`ai_usage_records` 已在 0003 中设计，0008 只复用，不重复创建。

---

# 三、全库统一字段与类型规范

## 3.1 主键规范

所有核心业务表统一使用 UUID 主键。

建议：

*   Python 层使用 UUID 类型。
*   PostgreSQL 层使用 UUID。
*   ID 在应用层生成，避免迁移和数据导入时依赖数据库自增序列。
*   外键类型必须与目标主键类型一致。

不建议同一领域混用 INTEGER、BIGINT 和 UUID 作为核心业务 ID。

## 3.2 时间字段规范

统一使用 `TIMESTAMPTZ`。

建议字段：

| 字段 | 用途 |
| --- | --- |
| `created_at` | 创建时间 |
| `updated_at` | 最后更新时间 |
| `deleted_at` | 软删除时间 |
| `published_at` | 发布时间 |
| `started_at` | 执行开始时间 |
| `completed_at` | 执行完成时间 |
| `expires_at` | 过期时间 |

规则：

1.  数据库保存带时区时间。
2.  后端统一使用 UTC 处理和存储。
3.  前端根据用户时区展示。
4.  不使用无时区的 TIMESTAMP 保存跨系统业务时间。
5.  历史记录时间不得因用户修改时区而改变。

## 3.3 字符串规范

| 类型 | 使用场景 |
| --- | --- |
| VARCHAR(30) | 状态、类型、枚举 |
| VARCHAR(80) | 场景、资源类型 |
| VARCHAR(120) | 业务标识、变量名称 |
| VARCHAR(160) | 名称、配置键 |
| VARCHAR(255) | 邮箱、文件名等有明确长度限制的字段 |
| TEXT | Prompt、长文本、说明内容 |

不建议所有字符串字段统一使用 TEXT，也不建议为所有字符串设置没有业务依据的长度。

## 3.4 JSONB 规范

JSONB 用于真正具有动态结构的内容：

*   AI 输入快照。
*   Prompt 输出 Schema。
*   Prompt 模型参数。
*   AI 任务事件详情。
*   审计 metadata。
*   文件元数据。
*   可扩展用户偏好。

不应该将具有明确关系的核心业务实体全部放入 JSONB。

例如：

*   用户与组织关系必须使用 memberships。
*   Prompt 版本必须使用独立版本表。
*   文件物理对象必须使用独立存储对象表。
*   测试点历史版本必须使用独立历史表。

## 3.5 数值类型规范

| 数据 | 类型建议 |
| --- | --- |
| Token 数量 | BIGINT |
| 次数、数量 | INTEGER 或 BIGINT |
| 费用 | NUMERIC(20, 10) |
| 百分比 | NUMERIC |
| 耗时毫秒 | BIGINT |
| 排序序号 | INTEGER |

费用、计费金额不允许使用 FLOAT 或 DOUBLE PRECISION。

## 3.6 布尔字段规范

布尔字段必须明确业务含义。

例如：

*   `is_active`
*   `is_required`
*   `is_sensitive`
*   `is_primary`
*   `is_verified`

布尔字段需要明确默认值，不应使用 NULL 表示含义不清的第三种状态。

---

# 四、全库多租户隔离基线

多租户是本项目最重要的基础约束之一。

## 4.1 租户关系

```
users
  │
  └── memberships
          │
          └── organizations
                  │
                  ├── projects
                  ├── requirement_documents
                  ├── ai_tasks
                  ├── test_point_batches
                  ├── test_points
                  ├── test_case_generation_batches
                  ├── stored_files
                  ├── ai_prompt_templates
                  ├── audit_logs
                  └── organization_settings
```

用户与组织通过 memberships 建立多对多关系。

一个用户可以加入多个组织，一个组织可以拥有多个用户。

## 4.2 组织级业务表

所有组织级业务表必须包含：

`organization_id`

至少覆盖：

*   projects
*   requirement\_documents
*   requirement\_analyses
*   ai\_tasks
*   ai\_task\_attempts
*   ai\_task\_events
*   ai\_usage\_records
*   test\_point\_batches
*   test\_points
*   test\_point\_histories
*   test\_point\_sources
*   test\_point\_batch\_tasks
*   test\_case\_generation\_batches
*   test\_case\_batch\_points
*   test\_case\_generation\_batch\_tasks
*   test\_case\_candidates
*   test\_case\_versions
*   test\_case\_validations
*   test\_case\_review\_records
*   test\_case\_manual\_reviews
*   test\_case\_review\_confirmations
*   stored\_files
*   file\_storage\_objects
*   file\_attachments
*   ai\_prompt\_execution\_snapshots
*   audit\_logs

平台级表可以使用 NULL 组织作用域，但必须明确哪些表允许这样做。

## 4.3 复合外键规则

仅有：

`FOREIGN KEY (project_id) REFERENCES projects(id)`

不足以保证租户隔离。

建议使用：

`UNIQUE(organization_id, id)`

再建立：

`FOREIGN KEY (organization_id, project_id) REFERENCES projects(organization_id, id)`

这样能够防止组织 A 的业务记录关联组织 B 的项目。

所有跨组织级业务关系均需要进行同类检查。

## 4.4 必须检查的跨组织关系

| 来源表 | 目标表 | 必须验证 |
| --- | --- | --- |
| requirement\_documents | projects | 同组织 |
| requirement\_analyses | requirement\_document\_versions | 同组织、同文档 |
| ai\_tasks | projects | 同组织 |
| ai\_task\_attempts | ai\_tasks | 同组织、同任务 |
| ai\_usage\_records | ai\_task\_attempts | 同组织、同任务 |
| test\_points | projects | 同组织 |
| test\_point\_histories | test\_points | 同组织、同测试点 |
| test\_point\_sources | test\_point\_histories | 同组织、同历史版本 |
| test\_point\_sources | requirement\_analyses | 同组织、同项目 |
| test\_point\_batch\_tasks | test\_point\_batches | 同组织 |
| test\_point\_batch\_tasks | ai\_tasks | 同组织 |
| test\_case\_batch\_points | test\_case\_generation\_batches | 同组织 |
| test\_case\_batch\_points | test\_point\_histories | 同组织 |
| test\_case\_generation\_batch\_tasks | test\_case\_generation\_batches | 同组织 |
| test\_case\_generation\_batch\_tasks | ai\_tasks | 同组织 |
| test\_case\_versions | test\_case\_candidates | 同组织、同候选 |
| test\_case\_validations | test\_case\_versions | 同组织、同版本 |
| test\_case\_review\_records | test\_case\_versions | 同组织、同版本 |
| file\_attachments | stored\_files | 同组织 |
| ai\_prompt\_variables | ai\_prompt\_versions | 同模板、同组织 |
| ai\_prompt\_execution\_snapshots | ai\_tasks | 同组织、同任务 |
| ai\_prompt\_execution\_snapshots | ai\_task\_attempts | 同任务 |

对于无法使用普通外键强制验证的多态关系，必须在服务层实施统一校验。

## 4.5 NULL 组织作用域风险

PostgreSQL 的普通复合外键对 NULL 的处理，不能自动保证平台级和组织级数据符合预期。

涉及：

*   平台级 Provider。
*   平台级 Prompt。
*   平台级模型配置。
*   平台级审计记录。

需要在最终 DDL 中选择适合的约束方式，例如：

*   `NOT NULL` 业务作用域。
*   部分唯一索引。
*   独立的平台级和组织级关联设计。
*   PostgreSQL 支持的复合外键 NULL 匹配策略。
*   应用层显式作用域校验。

不能仅凭增加 `organization_id` 就认为租户隔离已经完成。

---

# 五、核心业务关系整合

## 5.1 身份与组织

```
users
  └── memberships
        ├── organizations
        └── roles
              └── role_permissions
                    └── permissions
```

已确认规则：

*   一个组织允许多个 Owner。
*   一个用户可以属于多个组织。
*   一个组织允许多个成员。
*   一个成员第一版使用一个主角色。
*   至少保留一个有效 Owner。
*   移除或降级最后一个 Owner 必须被拒绝。

最后一个 Owner 的保护不能只依靠普通 CHECK 约束。

建议在事务中锁定组织记录，再检查有效 Owner 数量并执行角色变更，避免并发操作导致组织失去 Owner。

## 5.2 项目与需求

```
projects
  └── requirement_documents
        └── requirement_document_versions
              └── requirement_analysis_jobs
                    ├── ai_tasks（0..N）
                    │     └── ai_task_attempts（1..N）
                    └── requirement_analyses（0..1）
                          └── requirement_question_resolutions
```

核心规则：

*   需求文档主体与历史版本分离。
*   每次修改生成新版本。
*   需求分析绑定具体文档版本。
*   问题确认采用追加式记录。
*   历史分析不能随着文档更新而改变。

需求待确认问题的稳定标识与测试点生成门禁：

*   每个 `analysis_result.open_questions[]` 项由后端生成 UUID 字符串 `question_key`，并与 `requirement_question_resolutions` 初始记录一一对应。
*   问题确认记录按 `question_key` 追加 revision；**只有最新 revision 为 `confirmed` 才算已解决**；`pending`、`rejected`、`deferred`、`needs_more_information` 均未解决并阻断测试点生成。
*   重新分析创建新的 Analysis 和 question_key；旧 Analysis 的确认历史保留但不能继承到新 Analysis。
*   测试点生成任务创建必须在后端锁定当前文档及 Analysis、核对问题键集合和最新 revision；存在未解决问题或映射缺失时失败关闭。
*   门禁通过后，测试点批次、AI Task、批次关联和 Outbox 必须在同一事务内创建；AI Reviewer 不得替代或绕过需求问题门禁。

需求文档当前版本指针必须通过复合外键确保版本属于当前文档。

当前有效分析由 `requirement_documents.current_analysis_id` 单独指向，不能与 `current_version_id` 混为一谈：

*   `current_analysis_id` 必须通过 `(organization_id, project_id, document_id, current_analysis_id)` 复合外键引用同一文档主体下的 `requirement_analyses`。
*   每条新成功分析写入文档范围内递增的 `completion_sequence`；`requirement_documents.analysis_completion_sequence` 维护该文档的序号计数器。
*   成功完成事务先锁定需求文档主体行，再在同一事务内持久化分析结果、更新 Job/Analysis 成功状态、分配完成序号并切换当前指针。
*   并发完成由文档行锁串行化，完成序号定义权威顺序；失败、取消、未完成分析不得切换当前指针。
*   新文档版本上传只更新 `current_version_id`，不会清空当前有效分析；旧分析持续有效，直到新的分析成功完成。

## 5.3 AI Task 与 Attempt

```
ai_tasks
  ├── ai_task_attempts
  │     ├── ai_task_events
  │     ├── ai_usage_records
  │     └── ai_prompt_execution_snapshots
  │
  └── 业务领域关联表
```

核心规则：

*   AI Task 表示一次业务层 AI 任务。
*   Attempt 表示该任务的一次技术执行尝试。
*   一个 Task 可以有多个 Attempt。
*   技术重试不创建新的 AI Task。
*   一个 Attempt 可以有多次真实模型调用。
*   每次真实模型调用产生一条 Usage 记录。
*   需求分析 Job 与 AI Task 通过 `ai_tasks.requirement_analysis_job_id` 专用外键建立 1:N 关系；测试点、测试用例业务批次继续通过各自专用关联表关联。
*   一个 Job 最多关联一条最终 `requirement_analyses` 结果；结果通过 `job_id` 绑定 Job。

状态必须区分 Task、Attempt 和业务批次，不允许混用。

## 5.4 测试点领域

```
test_point_batches
  ├── test_points
  │     └── test_point_histories
  │            └── test_point_sources
  │
  └── test_point_batch_tasks
         └── ai_tasks
```

已确认规则：

*   一个测试点可以有多个历史版本。
*   每次修改测试点追加历史版本。
*   一个测试点历史版本可以有多个需求分析来源。
*   来源关系必须指向具体历史版本和具体需求分析。
*   一个测试点业务批次可以关联多个 AI Task。
*   Attempt 仍用于管理技术重试。

## 5.5 测试用例领域

```
test_case_generation_batches
  ├── test_case_batch_points
  ├── test_case_generation_batch_tasks
  │      └── ai_tasks
  │
  └── test_case_candidates
         └── test_case_versions
                ├── test_case_validations
                ├── test_case_review_records
                ├── test_case_manual_reviews
                └── test_case_review_confirmations
```

核心规则：

*   批次与 AI Task 分离。
*   批次选点保留测试点历史版本 ID。
*   同时保存 `point_content_snapshot`。
*   同一批次内同一测试点主体只能选择一个历史版本，数据库唯一约束为 `UNIQUE (organization_id, batch_id, test_point_id)`；不同 `test_point_history_id` 不能绕过主体唯一性。
*   候选用例主体与历史版本分离。
*   候选的当前版本必须属于自身。
*   校验、AI 审核、人工审核和 Reviewer 确认必须绑定具体用例版本。
*   审核历史采用追加式记录。

## 5.6 文件存储领域

```
stored_files
  ├── file_storage_objects
  └── file_attachments

file_storage_configs
```

核心规则：

*   文件元数据与物理二进制分离。
*   支持 Local、MinIO、S3。
*   一个逻辑文件可以有多个物理副本。
*   一个逻辑文件可以被多个业务对象引用。
*   文件删除采用逻辑删除和延迟物理清理。
*   解除附件关系不等于删除文件。
*   强一致关系使用专用外键。
*   多态附件关系需要应用层校验。

## 5.7 Prompt 领域

```
ai_prompt_templates
  └── ai_prompt_versions
         └── ai_prompt_variables

ai_prompt_execution_snapshots
  ├── ai_tasks
  ├── ai_task_attempts
  └── ai_prompt_versions
```

核心规则：

*   Prompt 模板与版本分离。
*   已发布版本不可修改。
*   变量定义绑定具体版本。
*   执行快照固定 Prompt 版本和有效执行参数。
*   技术重试复用原始执行快照。
*   主动重新生成创建新的执行上下文。

## 5.8 审计与配置

```
audit_logs

system_settings

organization_settings

users
  └── user_preferences
```

核心规则：

*   审计日志追加式保存。
*   AI 使用量复用 0003 的表。
*   平台、组织、用户配置分层。
*   用户偏好不能覆盖权限、安全和计费规则。
*   Secret 不明文存储。

---

# 六、全库外键与循环依赖审查

本节是正式 DDL 前必须重点处理的部分。

## 6.1 已识别的循环外键

### A. 需求文档与当前版本

```
requirement_documents
  └── current_version_id
          └── requirement_document_versions
                 └── document_id
                        └── requirement_documents
```

处理方式：

1.  先创建 requirement\_documents。
2.  再创建 requirement\_document\_versions。
3.  最后添加 current\_version\_id 复合外键。

### B. 测试点与当前历史版本

```
test_points
  └── current_history_id
          └── test_point_histories
                 └── test_point_id
                        └── test_points
```

处理方式：

1.  先创建 test\_points。
2.  再创建 test\_point\_histories。
3.  最后添加 current\_history\_id 复合外键。

### C. 测试用例候选与当前版本

```
test_case_candidates
  └── current_version_id
          └── test_case_versions
                 └── candidate_id
                        └── test_case_candidates
```

处理方式：

1.  先创建 test\_case\_candidates。
2.  再创建 test\_case\_versions。
3.  最后添加 current\_version\_id 复合外键。

### D. Prompt 模板与当前发布版本

```
ai_prompt_templates
  └── current_published_version_id
          └── ai_prompt_versions
                 └── template_id
                        └── ai_prompt_templates
```

处理方式：

1.  先创建 ai\_prompt\_templates。
2.  再创建 ai\_prompt\_versions。
3.  最后添加当前发布版本外键。

## 6.2 循环外键统一处理原则

所有循环外键统一采用：

**先创建主体表 → 再创建版本表 → 最后补充当前版本指针约束。**

不建议为了绕开循环依赖而删除业务上必要的归属约束。

## 6.3 必须补充的复合唯一约束

以下是复合外键的目标，需要在对应主表创建 UNIQUE：

*   `organizations(organization_id, id)`：不适用，organizations 自身为租户主体，应使用适合的组织主键关系。
*   `projects(organization_id, id)`
*   `requirement_documents(organization_id, id)`
*   `requirement_document_versions(organization_id, document_id, id)`
*   `requirement_analysis_jobs(organization_id, project_id, id)`
*   `requirement_analysis_jobs(organization_id, project_id, document_id, document_version_id, id)`
*   `requirement_analyses(organization_id, project_id, id)`
*   `requirement_analyses(organization_id, project_id, document_id, id)`
*   `requirement_analyses(organization_id, document_id, completion_sequence)`：同一文档的成功完成序号唯一；legacy 未知顺序允许 NULL。
*   `ai_tasks(organization_id, project_id, id)`
*   `ai_task_attempts(organization_id, task_id, id)`
*   `test_points(organization_id, project_id, id)`
*   `test_point_histories(organization_id, test_point_id, id)`
*   `test_case_candidates(organization_id, id)`
*   `test_case_versions(organization_id, candidate_id, id)`
*   `ai_prompt_templates(organization_id, id)`
*   `ai_prompt_versions(organization_id, template_id, id)`

说明：上面是关系约束目标，不代表每张表都必须照抄相同字段组合。最终字段顺序和唯一约束需要与实际 FK 列顺序一致。

---

# 七、状态字段统一审查

状态字段不能为了“统一”而将不同业务生命周期合并成同一套枚举。

## 7.1 AI Task

建议状态：

*   `pending`
*   `queued`
*   `running`
*   `succeeded`
*   `failed`
*   `canceled`

## 7.2 AI Attempt

建议状态：

*   `pending`
*   `running`
*   `succeeded`
*   `failed`
*   `canceled`

Attempt 记录一次技术执行结果，不承担业务批次的整体状态。

## 7.3 Prompt Template

建议状态：

*   `active`
*   `disabled`
*   `archived`

## 7.4 Prompt Version

建议状态：

*   `draft`
*   `published`
*   `retired`

## 7.5 文件

建议区分逻辑文件和物理对象状态。

逻辑文件可以采用：

*   `active`
*   `deleted`

物理对象可以采用：

*   `pending`
*   `available`
*   `failed`
*   `deleting`
*   `deleted`

## 7.6 测试用例审核

审核、校验和人工审核分别保留自己的状态体系。

不能将以下概念混在一个状态字段中：

*   Python 校验是否通过。
*   AI Reviewer 是否通过。
*   人工审核是否通过。
*   Reviewer 是否确认。
*   整个业务批次是否完成。

## 7.7 状态约束要求

所有状态字段需要：

1.  有明确业务定义。
2.  有允许值清单。
3.  有合法状态迁移规则。
4.  有数据库 CHECK 或受控状态校验。
5.  有对应的状态变更审计要求。

不能只在前端下拉框限制状态值。

---

# 八、历史数据与不可变性基线

本项目包含多个需要保留历史上下文的领域。

## 8.1 必须追加历史的领域

| 领域 | 规则 |
| --- | --- |
| 需求文档 | 修改产生新版本 |
| 需求分析 | 绑定具体文档版本 |
| 测试点 | 修改产生新 History |
| 测试用例 | 修改产生新 Version |
| Prompt | 发布版本不可修改 |
| AI Task Event | 追加式事件 |
| AI Usage | 每次调用独立记录 |
| 审计日志 | 追加式保存 |
| 文件 | 逻辑删除与物理清理分离 |

## 8.2 快照与业务数据分离

需要保留快照的关键位置：

*   需求分析绑定的需求文档版本。
*   测试点批次输入。
*   测试用例批次选中的测试点历史版本。
*   AI Task 的输入快照。
*   Prompt 执行快照。
*   AI 模型执行参数。
*   AI Usage 实际调用数据。

业务数据更新不能自动改变历史任务的输入。

## 8.3 不可变性的实现

数据库字段不可变不能只依赖开发人员约定。

需要综合使用：

*   应用层禁止更新。
*   ORM 业务服务限制。
*   数据库触发器或权限控制。
*   审计日志。
*   版本表只允许新增。
*   对历史记录使用受控的删除策略。

具体采用触发器还是数据库角色权限，需要结合部署模式确定。

---

# 九、删除策略整合

全库不建议统一使用 ON DELETE CASCADE。

不同领域应采用不同策略。

| 数据类别 | 删除策略建议 |
| --- | --- |
| 用户 | 软删除或停用 |
| 组织 | 受控删除，先检查关联数据 |
| Membership | 可以解除关联，但不能破坏最后 Owner 规则 |
| 需求文档 | 软删除，历史版本保留 |
| 需求分析 | 保留历史 |
| AI Task | 保留执行历史 |
| Attempt | 保留 |
| AI Usage | 保留 |
| 测试点 | 软删除，History 保留 |
| 测试用例 | 软删除，Version 保留 |
| 审核记录 | 保留 |
| 文件 | 逻辑删除，延迟物理清理 |
| Prompt Template | 停用或归档 |
| Prompt Version | 已发布版本保留 |
| Audit Logs | 受控保留，不允许普通删除 |
| User Preferences | 按用户生命周期清理 |

删除策略需要区分：

*   解除关系。
*   业务软删除。
*   数据归档。
*   物理删除。

这四种操作不能混为一谈。

---

# 十、索引整合基线

## 10.1 所有外键

需要检查外键是否具有合理的查询索引。

PostgreSQL 不会自动为所有外键列创建索引。

## 10.2 常用查询索引

| 表 | 索引方向 |
| --- | --- |
| memberships | organization\_id + user\_id |
| projects | organization\_id + status |
| requirement\_documents | organization\_id + project\_id |
| requirement\_analyses | organization\_id + project\_id + created\_at |
| ai\_tasks | organization\_id + status + created\_at |
| ai\_task\_attempts | task\_id + attempt\_number |
| ai\_task\_events | task\_id + sequence |
| ai\_usage\_records | organization\_id + created\_at |
| test\_point\_batches | organization\_id + project\_id + created\_at |
| test\_points | organization\_id + project\_id + status |
| test\_point\_histories | test\_point\_id + version\_number |
| test\_point\_sources | test\_point\_history\_id |
| test\_case\_generation\_batches | organization\_id + project\_id + created\_at |
| test\_case\_candidates | batch\_id + status |
| test\_case\_versions | candidate\_id + version\_number |
| test\_case\_validations | test\_case\_version\_id + created\_at |
| test\_case\_review\_records | test\_case\_version\_id + created\_at |
| stored\_files | organization\_id + created\_at |
| file\_attachments | resource\_type + resource\_id |
| ai\_prompt\_versions | template\_id + version\_number |
| ai\_prompt\_execution\_snapshots | ai\_task\_id + created\_at |
| audit\_logs | organization\_id + created\_at |

## 10.3 索引设计原则

1.  不为每个字段盲目建立单列索引。
2.  根据真实查询条件设计组合索引。
3.  UNIQUE 约束本身会创建唯一索引。
4.  部分唯一索引用于平台级与组织级数据隔离。
5.  JSONB 查询需要实际查询场景支持后再决定 GIN 索引。
6.  高频写入表避免过度索引。
7.  所有索引需要通过 EXPLAIN ANALYZE 验证。

本阶段只建立索引设计清单，具体 DDL 在字段级最终冻结后编写。

---

# 十一、旧 SQLite 16 张表迁移方案

## 11.1 迁移原则

旧库是业务数据来源，不能简单将 SQLite 表结构直接复制到 PostgreSQL。

迁移过程需要：

1.  盘点旧数据库真实表结构。
2.  盘点每张表的字段、类型和约束。
3.  统计数据数量。
4.  检查主外键关系。
5.  检查空值和异常数据。
6.  建立旧 ID 到新 UUID 的映射。
7.  执行数据迁移。
8.  验证迁移结果。

## 11.2 已知旧表信息

旧数据库实际共有 16 张表。

已知测试用例领域包含以下 8 张旧表：

*   `test_case_generation_batches`
*   `test_case_generation_batch_points`
*   `test_case_candidates`
*   `test_case_candidate_versions`
*   `test_case_validation_records`
*   `test_case_reviewer_records`
*   `test_case_manual_reviews`
*   `test_case_reviewer_confirmations`

旧文件数据中已知存在 `documents`，字段包括：

*   `file_path`
*   `file_type`
*   `file_hash`
*   `page_count`
*   `char_count`
*   `parsed_content`

旧数据库没有独立的 Prompt 管理表。

旧数据库没有独立的文件管理领域表。

## 11.3 旧表到新表迁移方向

| 旧数据领域 | V2 目标 |
| --- | --- |
| 用户与组织数据 | users / organizations / memberships 等 |
| 项目需求数据 | projects / requirement\_documents / versions / analyses |
| AI 执行数据 | ai\_tasks / attempts / events / usage |
| 测试点数据 | test\_points / histories / sources / batches |
| 测试用例数据 | test\_case\_generation\_batches / candidates / versions / reviews |
| documents 文件记录 | stored\_files / file\_storage\_objects / file\_attachments |
| 旧 Prompt 代码 | ai\_prompt\_templates / versions / variables |
| 历史操作记录 | 根据旧库实际字段评估是否可迁移至 audit\_logs |

注意：以上为领域映射，不代表旧库中的每一张表都已经确认与某个新表一一对应。

必须以旧 SQLite 的真实 schema 和数据为准。

## 11.4 ID 映射

建议建立迁移专用 ID 映射表或迁移中间数据：

| 字段 | 说明 |
| --- | --- |
| `source_table` | 旧表名 |
| `source_id` | 旧记录 ID |
| `target_table` | 新表名 |
| `target_id` | 新 UUID |
| `migration_batch_id` | 迁移批次 |
| `migrated_at` | 迁移时间 |

该映射可以作为迁移工具的临时数据，不一定进入正式 54 张业务表。

## 11.5 数据真实性要求

*   缺失的历史版本不能伪造。
*   缺失的审核人不能随意补成管理员。
*   缺失的审核时间不能使用当前时间冒充。
*   缺失的 AI Prompt 历史版本不能用最新 Prompt 替代。
*   不存在的文件不能标记为 available。
*   无法确认的来源关系不能猜测建立。
*   迁移失败的数据需要单独记录和处理。

## 11.6 文件迁移

旧 `documents` 的文件迁移建议：

1.  读取旧 file\_path。
2.  检查文件是否真实存在。
3.  重新计算 SHA-256。
4.  生成新 Object Key。
5.  将二进制文件写入新存储。
6.  创建 stored\_files 元数据。
7.  创建 file\_storage\_objects。
8.  建立对应业务附件关系。
9.  对解析内容和页数进行一致性检查。

文件迁移不能只复制数据库路径字符串。

---

# 十二、Alembic 迁移依赖最终顺序

建议保留 8 个业务迁移模块。

```
0001_identity_organization
          │
          ▼
0002_project_requirement
          │
          ▼
0003_ai_platform_tasks
          │
          ▼
0004_test_point_domain
          │
          ▼
0005_test_case_domain
          │
          ▼
0006_file_storage
          │
          ▼
0007_ai_prompt_domain
          │
          ▼
0008_audit_system_config
```

这是一条便于理解的主线，不代表所有迁移只能串行依赖。

实际迁移中：

*   0002 依赖 0001；在 0002 内创建需求分析 Job、分析结果及其复合外键。
*   0003 依赖 0001、0002；因为 `ai_tasks.requirement_analysis_job_id` 在 0003 引用 0002 创建的 `requirement_analysis_jobs`，不得只依赖 0001。
*   0004 依赖 0001、0002、0003。
*   0005 依赖 0001、0002、0003、0004。
*   0006 依赖 0001。
*   0007 依赖 0001、0003。
*   0008 依赖 0001、0003。

如果希望保留更灵活的迁移图，可以让 Alembic revision 使用多个父 revision，而不是人为制造没有必要的强依赖。

最终以实际 FK 和初始化数据依赖决定迁移顺序。

## 12.1 单个迁移的内部顺序

建议统一采用：

1.  创建基础表。
2.  创建版本表。
3.  创建关联表。
4.  添加普通外键。
5.  添加复合外键。
6.  添加循环引用外键。
7.  添加 UNIQUE。
8.  添加 CHECK。
9.  创建索引。
10.  初始化必要种子数据。
11.  执行迁移后检查。

## 12.2 Revision 命名

建议：

```
0001_identity_organization
0002_project_requirement
0003_ai_platform_tasks
0004_test_point_domain
0005_test_case_domain
0006_file_storage
0007_ai_prompt_domain
0008_audit_system_config
```

实际 Alembic revision ID 可以使用短唯一字符串，文件名与业务迁移编号保持对应即可。

---

# 十三、全库整合发现的问题与修正要求

以下项目必须在正式 DDL 前处理。

| 编号 | 问题 | 修正要求 | 优先级 |
| --- | --- | --- | --- |
| I01 | 平台级 NULL organization\_id 的复合外键语义 | 明确 NULL 处理和作用域校验策略 | P0 |
| I02 | 多处 current\_version\_id 循环引用 | 采用延后添加外键 | P0 |
| I03 | 多领域关联需要组织一致性 | 补齐复合 FK 和应用层检查 | P0 |
| I04 | Attempt 与 Task 关系 | 建立同 Task、同组织复合 FK | P0 |
| I05 | Usage 与 Attempt 关系 | 确保同 Task、同组织 | P0 |
| I06 | Prompt Snapshot 与 Attempt 关系 | 确保 Attempt 属于同一 Task | P0 |
| I07 | 测试用例审核必须绑定具体版本 | 审核表统一关联 test\_case\_version\_id | P0 |
| I08 | 文件附件多态关系无法普通 FK 验证 | 服务层检查目标存在性和租户一致性 | P0 |
| I09 | 删除策略可能破坏历史记录 | 逐表明确 RESTRICT、SET NULL、软删除 | P0 |
| I10 | AI Usage 费用字段精度 | 统一 NUMERIC | P1 |
| I11 | 状态字段存在语义混用风险 | 按业务领域定义枚举 | P1 |
| I12 | 历史快照敏感数据保护 | 明确脱敏和加密边界 | P1 |
| I13 | 旧库 ID 与新 UUID 映射 | 建立迁移映射机制 | P1 |
| I14 | 组织 Owner 并发保护 | 事务锁和最后 Owner 校验 | P0 |
| I15 | AI 任务计数与批次状态 | 明确事务维护和状态计算规则 | P1 |

### 13.1 特别需要修正：Prompt 快照与重试

当前设计采用每个 Attempt 有自己的快照记录，并通过 `source_snapshot_id` 指向首次快照。

这个方案需要额外明确：

*   首次执行快照的 `source_snapshot_id` 为 NULL。
*   重试快照必须引用同一 AI Task 的原始快照。
*   重试快照不能更改 Prompt 版本、输入摘要和有效执行参数。
*   新快照只记录本次 Attempt 的关联和复用关系。
*   不能通过复用快照绕过跨组织校验。

### 13.2 特别需要修正：AI Usage

一个 Attempt 可以产生多条 Usage。

因此不能对 `ai_usage_records.attempt_id` 添加唯一约束。

必须使用普通索引支持一个 Attempt 下的多次模型调用。

### 13.3 特别需要修正：批次与 AI Task

测试点批次和测试用例生成批次都必须通过自己的专用关联表关联 AI Task。

不应将通用的：

`resource_type + resource_id`

作为核心业务批次与 AI Task 的唯一关联方式。

---

# 十四、待冻结事项

以下内容在此前阶段属于建议方案，不能自动视为用户已确认。

| 编号 | 待冻结事项 | 当前建议 |
| --- | --- | --- |
| F01 | 所有业务表是否统一使用 UUID | 统一 UUID |
| F02 | 后端时间是否统一 UTC | 统一 UTC 存储 |
| F03 | 组织删除是否采用软删除 | 优先软删除 |
| F04 | 文件删除延迟 | 建议默认 24 小时，尚未冻结 |
| F05 | 审计日志保留时间 | 按部署和合规策略 |
| F06 | 平台级 NULL 组织作用域 | 最终 DDL 前确定 |
| F07 | Prompt 完整渲染文本是否持久化 | 默认只保存摘要和脱敏内容 |
| F08 | Outbox 是否作为正式持久化表 | 需要根据可靠任务投递设计确定 |
| F09 | RLS 是否启用 | 可以作为额外隔离防线 |
| F10 | AI Usage 是否需要费用修正记录 | 建议追加式修正 |
| F11 | 业务状态迁移是否统一使用服务层状态机 | 建议统一管理 |
| F12 | 用户邮箱是否全局唯一 | 按 0001 身份设计最终确认 |

---

# 十五、正式 DDL 前的验收清单

## 15.1 表清单

- [ ] 54 张表名称和领域归属一致。
- [ ] test_point_histories 与 test_point_version_statuses 一对一，且状态行与版本创建事务一致。
- [ ] 没有重复创建 ai\_usage\_records。
- [ ] 没有遗漏 organization\_invitations。
- [ ] 没有遗漏 test\_point\_sources。
- [ ] 没有遗漏 test\_point\_batch\_tasks。
- [ ] 没有遗漏 test\_case\_generation\_batch\_tasks。

## 15.2 关系完整性

- [ ] 所有 FK 的目标表和目标字段存在。
- [ ] 所有复合 FK 有对应 UNIQUE。
- [ ] 所有循环引用都有明确创建顺序。
- [ ] 所有跨组织关系都经过租户一致性检查。
- [ ] 所有版本指针都指向自身所属主体。
- [ ] 所有审核记录都绑定具体版本。
- [ ] 每条 test_point_histories 恰有一条 test_point_version_statuses，状态投影可从明细记录重建。
- [ ] 所有 AI Usage 都能追溯到真实模型调用。

## 15.3 业务规则

- [ ] 多 Owner 规则正确。
- [ ] 最后一个 Owner 不能被移除或降权。
- [ ] 一个测试点历史版本允许多个需求分析来源。
- [ ] 一个业务批次允许多个 AI Task。
- [ ] 技术重试仍属于同一个 AI Task。
- [ ] AI Usage 按真实模型调用记录。
- [ ] Prompt 发布版本不可修改。
- [ ] 文件逻辑删除与物理删除分离。

## 15.4 安全与租户

- [ ] 组织 A 无法读取组织 B 的业务数据。
- [ ] 组织 A 无法关联组织 B 的业务记录。
- [ ] 平台级资源的访问权限明确。
- [ ] 用户个人偏好不能覆盖安全配置。
- [ ] Secret 不明文存储。
- [ ] 审计日志不保存敏感明文。
- [ ] 历史记录不因用户删除而意外级联删除。

## 15.5 迁移

- [ ] 已获取旧 SQLite 完整 schema。
- [ ] 已核对旧库实际 16 张表。
- [ ] 已核对旧库全部数据数量。
- [ ] 已建立旧 ID 与新 UUID 映射。
- [ ] 已明确文件迁移策略。
- [ ] 已明确缺失历史数据处理方式。
- [ ] 已准备迁移前备份与验证方案。
- [ ] 已准备迁移失败回滚方案。

---

# 十六、当前整合结论

## 16.1 已完成

*   8 个领域迁移设计覆盖。
*   54 张目标表清单建立。
*   核心业务关系已经梳理。
*   多租户原则已经建立。
*   多 Owner 规则已经确认。
*   测试点多需求来源规则已经确认。
*   业务批次一对多 AI Task 规则已经确认。
*   技术重试使用 Attempt 管理的规则已经确认。
*   主要循环外键已经识别。
*   旧 SQLite 迁移方向已经建立。

## 16.2 尚未完成

*   全部 54 张表的最终字段级统一核对。
*   所有复合外键的最终列组合核对。
*   全部索引与唯一约束的最终清单。
*   所有删除策略的最终冻结。
*   平台级 NULL 作用域的最终约束方案。
*   旧 SQLite 16 张表的逐表精确映射。
*   Alembic Revision 依赖图最终确认。
*   全库 DDL 和迁移测试。

## 16.3 当前结论

**54 张目标表已完成领域覆盖，但尚未达到正式 DDL 冻结条件。**

不能因为 8 份领域文档都已经输出，就直接开始执行建表。

需要先完成下一轮逐表字段与关系核对，确认所有 FK、UNIQUE、CHECK、索引和删除策略，再形成正式数据库设计基线。

---

# 十七、下一步工作

下一步进入：

**全库字段级主数据字典与外键矩阵核对。**

建议拆成以下检查批次：

1.  0001～0002：身份、组织、项目、需求。
2.  0003～0004：AI Task、Attempt、Usage、测试点。
3.  0005：测试用例及审核关系。
4.  0006～0007：文件与 Prompt。
5.  0008：审计与配置。
6.  最后合并全部外键、唯一约束、索引和删除策略。

完成后输出：

**《GameTest-AI V2.0 全库字段字典与约束矩阵》**

该文档将作为正式编写 PostgreSQL DDL 和 Alembic 迁移脚本的直接依据。

---
## P1-08 项目审核策略与测试点版本发布门禁基线

- 目标表数量保持 **54 张**；本项仅在既有 `projects` 表增加三个审核策略字段，不新增数据库表，不改变 0001～0008 的表数量和编号。
- `projects` 增加 `require_ai_review`、`require_reviewer_confirmation`、`require_manual_review` 三个 BOOLEAN 字段；全 NULL 表示未配置，全非 NULL 表示已配置，CHECK 拒绝部分配置。
- 旧项目迁移时三个字段均置 NULL；项目审核策略必须由有权限的项目管理人员显式配置，未配置时发布拒绝。
- 发布资格由后端按目标历史版本状态即时派生：Validator 永远 passed；策略要求的 AI Reviewer、多人确认、人工审核均须 approved。
- 不新增发布资格/发布状态表，不把发布资格加入 `test_point_version_statuses`，不改变既有发布定义和动作。
- Alembic 实施时在 0002 项目领域迁移中添加字段和 CHECK；发布服务的事务锁、门禁和审计属于应用层实施要求。


## ACC-P1-06（P1-09）来源追溯表与迁移依赖补充

- 0004 测试点领域新增第 11 张表 `ai_task_regeneration_sources`；全库目标表基线由 53 调整为 54。
- 该表依赖 0002 的项目/组织关系、0003 的 `ai_tasks`，以及 0004 的 `test_point_batches`、`test_point_batch_tasks`、`test_point_histories`。因此在 0004 内创建，不能提前放入 0003。
- 先为批次和历史版本建立所需复合候选键，再创建来源表及索引。Alembic downgrade 顺序与 FK 依赖相反；不得级联删除业务来源。
- 旧库无法证明来源 Task、批次和具体历史版本三者一致时，不得根据时间或文本推断来源；不创建伪造来源行，保留 legacy 来源说明并写入迁移异常报告。
- 技术重试迁移仍映射为同一 Task 下的多个 Attempt；用户主动重新生成只有在旧记录可证明为独立业务请求且来源三元组可核验时才建立来源关系。
