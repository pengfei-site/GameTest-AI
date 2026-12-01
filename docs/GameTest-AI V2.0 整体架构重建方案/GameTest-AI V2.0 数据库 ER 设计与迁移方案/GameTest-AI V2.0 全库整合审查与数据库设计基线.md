# GameTest-AI V2.0 全库整合审查与数据库设计基线

**文档类型：** 数据库总体设计审查  
**适用版本：** GameTest-AI V2.0  
**阶段：** 架构设计与数据库建模  
**当前状态：** 待冻结  
**设计目标：** 统一领域模型、表命名、关联关系、租户隔离和迁移规则

---

## 一、全库设计范围

V2.0 数据库不再按照功能页面分别设计，而是按照业务领域划分。

整体划分为八个领域：

1.  身份认证与组织权限。
2.  项目与需求管理。
3.  AI 任务与执行管理。
4.  测试点管理。
5.  测试用例与审核。
6.  文件存储与关联。
7.  Prompt 模板与版本管理。
8.  操作审计、AI 使用量与系统配置。

### 1.1 目标数据库表清单

以下是前面各份设计文档合并后的目标表清单。

#### A. 身份认证与组织权限

| 表名 | 主要职责 |
| --- | --- |
| `users` | 用户账户 |
| `organizations` | 组织 |
| `memberships` | 用户与组织成员关系 |
| `roles` | 角色定义 |
| `permissions` | 权限定义 |
| `role_permissions` | 角色权限关联 |
| `user_sessions` | 登录会话 |
| `email_verification_tokens` | 邮箱验证 |
| `password_reset_tokens` | 密码重置 |

共 9 张。

#### B. 项目与需求管理

| 表名 | 主要职责 |
| --- | --- |
| `projects` | 项目 |
| `requirement_documents` | 需求文档主体 |
| `requirement_document_versions` | 需求文档版本 |
| `requirement_analyses` | 需求分析结果 |
| `requirement_question_resolutions` | 需求问题确认结果 |

共 5 张。

#### C. AI 任务与执行管理

| 表名 | 主要职责 |
| --- | --- |
| `ai_providers` | AI 服务商配置 |
| `ai_model_configs` | 模型配置 |
| `ai_tasks` | 通用 AI 任务 |
| `ai_task_attempts` | 任务执行尝试 |
| `ai_task_events` | 任务状态和进度事件 |
| `ai_usage_records` | 模型调用用量 |

共 6 张。

#### D. 测试点管理

| 表名 | 主要职责 |
| --- | --- |
| `test_point_batches` | 测试点生成批次 |
| `test_points` | 测试点主体 |
| `test_point_histories` | 测试点历史版本 |

共 3 张。

#### E. 测试用例与审核

| 表名 | 主要职责 |
| --- | --- |
| `test_case_generation_batches` | 用例生成批次 |
| `test_case_batch_points` | 批次选点快照 |
| `test_case_candidates` | 候选用例主体 |
| `test_case_versions` | 用例版本 |
| `test_case_validations` | Python 规则校验记录 |
| `test_case_review_records` | AI Reviewer 审查记录 |
| `test_case_manual_reviews` | 人工审核记录 |
| `test_case_review_confirmations` | Reviewer 确认记录 |

共 8 张。

#### F. 文件存储与关联

| 表名 | 主要职责 |
| --- | --- |
| `stored_files` | 文件元数据 |
| `file_storage_objects` | 物理存储对象 |
| `file_attachments` | 文件业务关联 |
| `file_storage_configs` | 存储配置 |

共 4 张。

#### G. Prompt 模板与版本管理

| 表名 | 主要职责 |
| --- | --- |
| `ai_prompt_templates` | Prompt 模板主体 |
| `ai_prompt_versions` | Prompt 不可覆盖版本 |
| `ai_prompt_variables` | Prompt 变量定义 |
| `ai_prompt_execution_snapshots` | Prompt 执行快照 |

共 4 张。

#### H. 操作审计与系统配置

| 表名 | 主要职责 |
| --- | --- |
| `audit_logs` | 操作审计 |
| `organization_settings` | 组织配置 |
| `user_preferences` | 用户个人偏好 |
| `system_settings` | 平台配置 |

共 4 张。

### 1.2 目标表数量

| 领域 | 表数量 |
| --- | --- |
| 身份认证与组织权限 | 9 |
| 项目与需求管理 | 5 |
| AI 任务与执行管理 | 6 |
| 测试点管理 | 3 |
| 测试用例与审核 | 8 |
| 文件存储与关联 | 4 |
| Prompt 模板与版本管理 | 4 |
| 操作审计与系统配置 | 4 |
| **合计** | **43** |

说明：

*   `ai_usage_records` 已经归入 AI 任务与执行领域，不会在操作审计领域重复创建。
*   `ai_providers` 和 `ai_model_configs` 也只保留一份。
*   43 张是当前设计基线中的目标表数量，不代表最终 DDL 已冻结。
*   如果后续发现确有独立业务实体需要拆表，应通过设计变更增加，而不是为了凑数量建表。

---

## 二、旧数据库表数量与迁移范围校正

此前设计过程中出现过 15 张和 16 张两种统计口径，需要在这里正式纠正。

根据此前实际读取的 `database/init_db.py`，当前 SQL 中定义的业务表为 16 张。

其中：

*   项目、需求、分析、任务、测试点相关表：8 张。
*   测试用例相关表：8 张。

旧数据库实际表清单如下：

| 旧表名 | 目标表名 | 迁移处理 |
| --- | --- | --- |
| `projects` | `projects` | 直接映射，补充组织关系 |
| `documents` | `requirement_documents` + `requirement_document_versions` | 拆分主体与版本 |
| `requirement_analyses` | `requirement_analyses` | 保留历史分析并绑定文档版本 |
| `requirement_analysis_jobs` | `ai_tasks` + 必要的业务关联 | 拆分通用任务与业务执行 |
| `requirement_analysis_question_resolutions` | `requirement_question_resolutions` | 迁移确认结果 |
| `generation_batches` | `test_point_batches` | 转换批次模型 |
| `test_points` | `test_points` | 补充组织和版本关系 |
| `test_point_history` | `test_point_histories` | 统一命名 |
| `test_case_generation_batches` | `test_case_generation_batches` | 迁移批次 |
| `test_case_generation_batch_points` | `test_case_batch_points` | 迁移选点关系和快照 |
| `test_case_candidates` | `test_case_candidates` | 拆分候选主体与版本 |
| `test_case_candidate_versions` | `test_case_versions` | 迁移不可覆盖版本 |
| `test_case_validation_records` | `test_case_validations` | 迁移校验记录 |
| `test_case_reviewer_records` | `test_case_review_records` | 迁移 AI Reviewer 记录 |
| `test_case_manual_reviews` | `test_case_manual_reviews` | 迁移人工审核记录 |
| `test_case_reviewer_confirmations` | `test_case_review_confirmations` | 迁移 Reviewer 确认 |

**统计口径注意：**

旧代码中的注释和初始化统计信息存在分类不一致。后续必须以完整 SQL 建表语句为准，而不能依据打印出来的分类数字。

另外，`documents` 拆分、`requirement_analysis_jobs` 拆分，以及候选用例主体与版本拆分，均不是简单改名，需要制定明确的数据转换规则。

---

## 三、全库统一命名规范

为避免同一概念在不同领域出现不同写法，V2.0 统一以下规则。

### 3.1 表名

*   全部使用小写。
*   使用 snake\_case。
*   表名使用复数。
*   业务实体统一使用明确名称。

例如：

*   `test_points`
*   `test_case_versions`
*   `requirement_document_versions`

### 3.2 主键

统一使用：

`id UUID PRIMARY KEY`

不再混用整数自增 ID 与 UUID 作为新系统业务主键。

旧系统 ID 可以作为迁移映射字段保留。

### 3.3 时间字段

统一使用 PostgreSQL `TIMESTAMPTZ`。

| 字段 | 含义 |
| --- | --- |
| `created_at` | 创建时间 |
| `updated_at` | 最后更新时间 |
| `deleted_at` | 逻辑删除时间 |
| `started_at` | 执行开始时间 |
| `completed_at` | 执行结束时间 |
| `published_at` | 发布时间 |

所有时间统一按 UTC 存储，前端根据用户时区显示。

### 3.4 组织字段

所有组织级业务表统一增加：

`organization_id UUID NOT NULL`

例外：

*   平台级配置可以没有组织归属。
*   用户偏好直接归属用户。
*   组织本身的主表不需要引用自身。
*   其他确有平台级语义的记录需要明确说明。

### 3.5 JSONB 使用原则

JSONB 只适合保存具有灵活结构的内容，例如：

*   模型参数。
*   Prompt 变量。
*   能力声明。
*   业务快照。
*   UI 表格偏好。
*   非关键扩展元数据。

以下内容不应只存放在 JSONB 中：

*   用户和组织关系。
*   核心状态。
*   权限关联。
*   版本归属。
*   任务关联。
*   需要强一致性约束的外键。

这些内容应使用独立字段和关系表。

---

## 四、全库核心关系审查

### 4.1 身份与组织关系

```
users
  │
  └── memberships
          │
          ├── organizations
          │
          └── roles
                 │
                 └── role_permissions
                         │
                         └── permissions
```

一个用户可以加入多个组织，一个组织可以拥有多个成员。

需要明确：

*   用户账户与组织成员身份分离。
*   Owner、Admin 等角色属于组织成员关系。
*   用户不能因为在组织 A 拥有 Admin 角色，就自动获得组织 B 的管理权限。
*   项目级权限如果未来需要，应在组织权限之上单独扩展。

建议 `memberships` 使用唯一约束：

`UNIQUE (organization_id, user_id)`

角色分配必须以当前组织成员关系为基础。

### 4.2 项目与需求关系

```
organizations
    │
    └── projects
           │
           ├── requirement_documents
           │       │
           │       └── requirement_document_versions
           │
           └── requirement_analyses
                    │
                    └── requirement_question_resolutions
```

关键规则：

1.  需求文档主体与文档版本分离。
2.  文档版本不可覆盖。
3.  需求分析必须绑定明确的文档版本。
4.  文档更新后，历史分析继续引用旧版本。
5.  问题确认结果需要明确关联对应分析，不能只关联需求文档主体。

这里需要重点确认一个规则：

如果同一份需求文档产生多次分析，问题确认记录必须能够区分属于哪一次分析，不能把不同分析中的相似问题混为一组。

### 4.3 AI 任务与业务批次关系

```
ai_tasks
   │
   └── ai_task_attempts
            │
            ├── ai_task_events
            ├── ai_usage_records
            └── ai_prompt_execution_snapshots

业务批次
   │
   └── ai_task_id
```

**AI Task 和业务 Batch 必须是两个独立实体。**

AI Task 负责：

*   排队。
*   执行。
*   重试。
*   取消。
*   错误处理。
*   执行状态。
*   Token 和成本追踪。

业务 Batch 负责：

*   本次业务生成的输入。
*   业务参数。
*   生成目标。
*   业务结果。
*   业务审核状态。

不建议将 AI 任务的所有字段直接塞进测试点批次或用例生成批次。

一个业务批次可以有多次 AI 执行，但需要明确哪些执行属于普通重试，哪些执行代表用户发起了新一轮生成。

普通重试应保留原有业务输入和 Prompt 快照；用户主动重新生成则应产生新的业务执行记录或新批次，不能覆盖历史结果。

### 4.4 测试点关系

```
requirement_analyses
       │
       └── test_point_batches
                 │
                 └── test_points
                         │
                         └── test_point_histories
```

需要明确：

*   测试点主体与测试点历史版本分离。
*   测试点更新不覆盖历史内容。
*   批次应保留生成时的业务上下文。
*   测试点历史需要记录变更来源和版本。
*   测试用例生成批次选择测试点时，必须保存内容快照。

### 4.5 测试用例关系

```
test_case_generation_batches
       │
       ├── test_case_batch_points
       │
       └── test_case_candidates
                 │
                 └── test_case_versions
                         │
                         ├── test_case_validations
                         ├── test_case_review_records
                         ├── test_case_manual_reviews
                         └── test_case_review_confirmations
```

核心规则：

所有校验、AI Reviewer、人工审核和 Reviewer 确认都必须绑定明确的 `test_case_version_id`。

不能只关联候选用例主体。

否则当用例更新后，系统无法判断历史审核结果对应的是哪一版内容。

---

## 五、重点风险审查与处理方案

### 5.1 候选用例当前版本的循环外键

当前设计中存在：

*   `test_case_candidates.current_version_id`
*   `test_case_versions.candidate_id`

两者形成双向关联。

如果直接建立普通外键，可能在创建候选用例和第一个版本时出现插入顺序问题。

建议：

1.  先创建候选用例主体，`current_version_id` 允许为空。
2.  创建第一个用例版本。
3.  再更新候选用例的 `current_version_id`。
4.  在数据库层增加延迟检查的复合外键，保证当前版本确实属于该候选用例。

同时增加：

`UNIQUE (organization_id, candidate_id, id)`

并使用复合关系确保当前版本与候选主体的组织和候选 ID 一致。

不要只用应用层判断当前版本是否属于该候选用例。

### 5.2 多租户外键完整性

这是 V2.0 最重要的数据库设计要求之一。

例如：

一个测试用例生成批次属于组织 A。

它不能通过错误的 ID 关联到组织 B 的测试点。

仅仅在每张表上增加 `organization_id` 不足以完全防止这种情况。

建议使用复合唯一约束与复合外键。

示例：

```
UNIQUE (organization_id, id)
```

子表关联时：

```
FOREIGN KEY (organization_id, project_id)
REFERENCES projects (organization_id, id)
```

这类约束应覆盖：

*   项目与需求文档。
*   需求文档与版本。
*   需求分析与文档版本。
*   测试点与分析批次。
*   用例批次与项目。
*   用例候选与生成批次。
*   审核记录与用例版本。
*   AI 任务与组织。
*   AI 用量记录与 AI 任务执行。

对于跨组织的用户身份引用，则需要结合成员关系检查，不能仅依赖普通用户外键。

### 5.3 文件业务关联的多态外键

`file_attachments` 如果采用：

*   `resource_type`
*   `resource_id`

这种多态关联方式，PostgreSQL 无法仅凭普通外键确保目标资源真实存在。

因此建议：

*   文件关联统一由文件服务处理。
*   创建附件时校验目标资源存在。
*   校验目标资源所属组织。
*   删除业务对象时检查文件关联。
*   关键业务关系尽量使用专用关联表。

不能把多态字段当成已经具备数据库外键保护的关系。

### 5.4 审核记录与版本绑定

所有审核记录必须绑定：

`organization_id + test_case_version_id`

还需要记录：

*   审核人或执行主体。
*   审核类型。
*   审核结论。
*   审核时间。
*   审核规则或模型版本。
*   结果摘要。

旧版本审核通过，不代表新版本自动通过。

人工修改内容后，是否自动重新校验和审核，需要通过明确业务规则处理，不能简单修改旧审核记录状态。

### 5.5 AI 用量与任务重试

不能把 Token 总量直接放在 `ai_tasks` 中作为唯一用量数据。

原因：

一个任务可能多次调用模型，一次执行也可能多次调用不同模型。

因此：

*   `ai_usage_records` 一条记录对应一次模型调用。
*   `ai_task_attempts` 记录执行尝试。
*   `ai_usage_records` 关联具体 Attempt。
*   成本按实际调用记录汇总。
*   任务失败也保留真实发生的费用。

### 5.6 Prompt 快照与任务重试

Prompt 版本、变量、模型参数和输入内容需要能够追溯。

建议 `ai_prompt_execution_snapshots` 关联：

*   `ai_task_attempt_id`
*   `prompt_version_id`
*   `model_config_id`

快照保存渲染所需的必要信息和版本信息。

涉及用户隐私或敏感业务内容的输入，不能无条件保存明文。应采用必要字段脱敏、加密或内容哈希等方式，在可追溯性和数据安全之间取得平衡。

### 5.7 配置与 Secret 分离

不要将以下信息放入普通系统配置 JSONB：

*   API Key。
*   数据库密码。
*   邮件服务密码。
*   对象存储 Secret。
*   JWT 签名密钥。
*   加密主密钥。

普通配置只保存引用、状态和非敏感参数。

Secret 使用外部密钥服务或应用层加密保存，密钥管理必须独立于业务数据库。

---

## 六、状态字段统一规范

不同领域的状态不能为了统一而全部使用同一套枚举，但同一业务概念必须统一。

建议：

| 领域 | 字段 | 建议状态 |
| --- | --- | --- |
| AI Task | `status` | pending / queued / running / succeeded / failed / canceled |
| AI Attempt | `status` | running / succeeded / failed / timeout / canceled |
| 需求文档 | `status` | draft / active / archived |
| 文档版本 | `status` | draft / published / archived |
| 测试点批次 | `status` | pending / running / completed / failed / canceled |
| 测试点 | `status` | active / archived |
| 用例生成批次 | `status` | pending / running / completed / failed / canceled |
| 用例候选 | `status` | draft / pending\_review / approved / rejected / archived |
| 用例版本 | `status` | draft / submitted / approved / rejected / superseded |
| Prompt 版本 | `status` | draft / published / retired |
| 文件 | `status` | uploading / available / failed / pending\_delete / deleted |

注意：

*   批次状态表示业务批次进度。
*   AI Task 状态表示后台任务执行情况。
*   用例审核状态表示业务审核结果。
*   文件状态表示物理存储生命周期。

这几类状态不可混用。

---

## 七、索引与约束总体规范

所有组织级业务表优先建立：

`(organization_id, created_at DESC)`

适用于按组织查询和时间排序的业务列表。

其他关键索引：

| 表 | 建议索引 |
| --- | --- |
| `memberships` | organization\_id + user\_id 唯一 |
| `projects` | organization\_id + status |
| `requirement_documents` | organization\_id + project\_id |
| `requirement_document_versions` | organization\_id + document\_id + version\_number |
| `requirement_analyses` | organization\_id + document\_version\_id |
| `ai_tasks` | organization\_id + status + created\_at |
| `ai_task_attempts` | ai\_task\_id + attempt\_number |
| `ai_usage_records` | organization\_id + created\_at |
| `test_points` | organization\_id + project\_id + status |
| `test_point_histories` | organization\_id + test\_point\_id + version\_number |
| `test_case_candidates` | organization\_id + generation\_batch\_id |
| `test_case_versions` | organization\_id + candidate\_id + version\_number |
| `test_case_review_records` | organization\_id + test\_case\_version\_id |
| `stored_files` | organization\_id + file\_hash |
| `file_attachments` | organization\_id + resource\_type + resource\_id |
| `ai_prompt_versions` | template\_id + version\_number |
| `audit_logs` | organization\_id + created\_at |

唯一约束和部分唯一索引需要结合业务状态设计。

例如，同一个组织内一个 Prompt 模板可以有多个历史版本，但同一时刻只能有一个当前发布版本。

不要对所有字段盲目增加索引。索引应以实际查询路径为依据。

---

## 八、需要进一步冻结的业务规则

在正式生成 DDL 前，以下事项必须形成明确决策。

| 编号 | 决策项 | 推荐方案 |
| --- | --- | --- |
| DB-01 | 文档版本是否允许覆盖 | 不允许，版本不可覆盖 |
| DB-02 | 历史分析是否绑定文档版本 | 必须绑定 |
| DB-03 | AI 任务与业务批次是否合并 | 不合并 |
| DB-04 | AI 普通重试是否创建新批次 | 不创建新业务批次 |
| DB-05 | 用户主动重新生成是否保留历史 | 必须保留 |
| DB-06 | 测试点是否保存历史版本 | 必须保存 |
| DB-07 | 用例审核是否绑定版本 | 必须绑定 |
| DB-08 | 旧版本审核通过是否自动适用于新版本 | 不适用 |
| DB-09 | 跨组织外键是否允许 | 不允许 |
| DB-10 | 用户是否可属于多个组织 | 允许 |
| DB-11 | 文件删除是否立即物理删除 | 延迟清理并检查引用 |
| DB-12 | AI 用量是否按单次调用记录 | 必须 |
| DB-13 | Prompt 是否保存执行快照 | 必须 |
| DB-14 | 审计日志是否允许普通修改和删除 | 不允许 |
| DB-15 | 个人主题设置是否支持 system | 支持 |
| DB-16 | 独立部署是否保留组织模型 | 保留 |

上述为推荐基线，尚需结合产品业务规则最终确认。

---

## 九、数据库迁移总体方案

迁移不能直接对旧 SQLite 数据库执行一系列改名操作。

建议使用独立迁移程序。

### 9.1 迁移阶段

**阶段一：旧数据库盘点**

*   读取 SQLite 全部表结构。
*   读取所有业务数据。
*   检查空值、重复数据和异常关联。
*   检查文件是否真实存在。
*   检查 JSON 字段是否可解析。
*   检查旧任务和审核记录是否有完整历史。

**阶段二：目标数据库初始化**

*   创建 PostgreSQL 数据库。
*   执行 Alembic Migration。
*   初始化平台角色和权限。
*   初始化系统配置。
*   创建迁移映射表。

**阶段三：基础数据迁移**

*   用户和组织。
*   项目。
*   需求文档主体和版本。
*   历史分析结果。
*   测试点及历史。
*   用例批次和候选版本。

**阶段四：历史记录迁移**

*   Python 校验。
*   AI Reviewer。
*   人工审核。
*   Reviewer 确认。
*   文件关联。
*   可恢复的任务历史。

**阶段五：数据完整性验证**

*   记录数量核对。
*   主外键检查。
*   组织归属检查。
*   版本关系检查。
*   文件完整性检查。
*   业务链路抽样检查。

### 9.2 迁移映射表

建议建立：

`migration_id_mappings`

用于保存旧 ID 与新 UUID 的对应关系。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | UUID | 主键 |
| `source_system` | VARCHAR(80) | 来源系统 |
| `source_table` | VARCHAR(120) | 旧表名 |
| `source_id` | VARCHAR(255) | 旧记录 ID |
| `target_table` | VARCHAR(120) | 目标表名 |
| `target_id` | UUID | 新记录 ID |
| `migration_batch_id` | UUID | 迁移批次 |
| `migrated_at` | TIMESTAMPTZ | 迁移时间 |

唯一约束：

`(source_system, source_table, source_id)`

这样即使旧 ID 是整数，也可以完整保留映射关系。

---

## 十、全库设计审查结论

当前 V2.0 数据库设计已经形成完整的领域划分，目标基线为 43 张表。

审查后需要特别强调以下五项：

1.  **组织隔离必须进入数据库约束层**，不能仅依赖前端或业务代码。
2.  **AI Task 与业务 Batch 必须分离**，确保后台执行、业务历史和重试互不覆盖。
3.  **业务主体与历史版本必须分离**，尤其是需求文档、测试点和测试用例。
4.  **审核、用量、Prompt 快照必须关联具体执行或版本**，保证历史可追溯。
5.  **文件、Secret 和审计数据必须建立独立的生命周期及安全策略**。

当前设计可以作为 V2.0 数据库基线的候选版本，但还不能直接视为已完成的生产级 DDL。

下一步应进入正式表结构定义前的业务规则冻结和 ER 关系图确认。