# GameTest-AI V2.0 数据库 ER 设计与迁移方案

**文档版本：** V1.0  
**适用项目：** GameTest-AI V2.0  
**设计依据：** `redesign/ui-from-scratch` 分支的 `database/init_db.py`  
**当前阶段：** 数据库架构设计  
**实施状态：** 未修改代码、未执行数据迁移

---

# 一、现有数据库结构盘点

## 1.1 现有数据表

根据当前仓库实际建表 SQL，现有业务表共 16 张。

| 序号 | 现有表名 | 业务职责 | 所属领域 |
| --- | --- | --- | --- |
| 1 | projects | 游戏项目管理 | 项目 |
| 2 | documents | 策划文档及版本管理 | 需求 |
| 3 | requirement\_analyses | 结构化需求分析结果 | 需求 |
| 4 | requirement\_analysis\_jobs | 需求分析执行任务 | AI 任务 |
| 5 | requirement\_analysis\_question\_resolutions | 需求分析问题确认 | 需求 |
| 6 | generation\_batches | 测试点生成批次 | 测试点 |
| 7 | test\_points | 测试点 | 测试点 |
| 8 | test\_point\_history | 测试点操作历史 | 测试点 |
| 9 | test\_case\_generation\_batches | 测试用例生成批次 | 测试用例 |
| 10 | test\_case\_generation\_batch\_points | 批次选点及内容快照 | 测试用例 |
| 11 | test\_case\_candidates | AI 候选测试用例 | 测试用例 |
| 12 | test\_case\_candidate\_versions | 候选用例版本 | 测试用例 |
| 13 | test\_case\_validation\_records | Python 自动校验记录 | 测试用例 |
| 14 | test\_case\_reviewer\_records | AI Reviewer 审查记录 | 测试用例 |
| 15 | test\_case\_manual\_reviews | 人工审核记录 | 测试用例 |
| 16 | test\_case\_reviewer\_confirmations | AI Reviewer 人工确认 | 测试用例 |

**统计说明：** 当前 SQL 中实际定义了 16 张表，但初始化函数末尾输出的统计信息为 15 张。后续应修正统计口径，避免文档和实际数据库不一致。

## 1.2 当前数据库的业务主链路

现有业务关系可以概括为：

```
游戏项目
  |
  |--- 策划文档
  |       |
  |       |--- 需求分析任务
  |       |
  |       |--- 需求分析结果
  |               |
  |               |--- 待确认问题
  |               |
  |               |--- 测试点生成批次
  |                       |
  |                       |--- 测试点
  |                       |       |
  |                       |       |--- 测试点历史
  |                       |
  |                       |--- 测试用例生成批次
  |                               |
  |                               |--- 批次选点快照
  |                                       |
  |                                       |--- 候选测试用例
  |                                               |
  |                                               |--- 用例版本
  |                                               |--- Python 校验
  |                                               |--- AI Reviewer
  |                                               |--- 人工审核
  |                                               |--- Reviewer 人工确认
```

这条业务链路本身具有较好的可追溯基础，V2.0 应尽量保留。

---

# 二、V2.0 数据库总体设计

## 2.1 设计原则

V2.0 数据库采用 PostgreSQL，使用 SQLAlchemy 2 管理数据访问，使用 Alembic 管理结构迁移。

设计遵循以下原则：

1.  所有组织级业务数据必须归属于组织。
2.  用户与组织通过 Membership 建立关系。
3.  项目是业务数据的主要组织单位。
4.  需求文档与文档版本分离。
5.  AI 任务与业务生成批次分离。
6.  测试点、测试用例和审核记录保留完整历史。
7.  AI 审查、Python 校验和人工审核必须绑定具体用例版本。
8.  文件内容与文件元数据分离。
9.  所有关联必须保证组织归属一致。
10.  删除优先采用归档或软删除，避免破坏历史追溯。

## 2.2 数据领域

目标数据库分为六个领域：

| 领域 | 主要职责 |
| --- | --- |
| 身份与组织 | 用户、组织、成员、角色和权限 |
| 项目与需求 | 项目、需求文档、版本和需求分析 |
| 测试点 | 测试点批次、测试点及操作历史 |
| 测试用例 | 生成批次、用例版本、校验和审核 |
| AI 平台 | 模型配置、Prompt、任务、执行记录和用量 |
| 文件与系统 | 文件存储、组织设置和用户偏好 |

---

# 三、V2.0 核心 ER 关系设计

## 3.1 组织与用户关系

```
erDiagram
    USERS ||--o{ MEMBERSHIPS : joins
    ORGANIZATIONS ||--o{ MEMBERSHIPS : contains
    ORGANIZATIONS ||--o{ PROJECTS : owns
    ROLES ||--o{ MEMBERSHIPS : assigned
    ROLES ||--o{ ROLE_PERMISSIONS : grants
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : included
    USERS ||--o{ USER_SESSIONS : owns

    USERS {
        uuid id PK
        string email UK
        string password_hash
        string display_name
        string status
        timestamp created_at
    }

    ORGANIZATIONS {
        uuid id PK
        string name
        string slug
        string status
        timestamp created_at
    }

    MEMBERSHIPS {
        uuid id PK
        uuid organization_id FK
        uuid user_id FK
        uuid role_id FK
        string status
        timestamp joined_at
    }

    ROLES {
        uuid id PK
        string code
        string name
    }

    PERMISSIONS {
        uuid id PK
        string code
        string description
    }

    ROLE_PERMISSIONS {
        uuid role_id FK
        uuid permission_id FK
    }

    USER_SESSIONS {
        uuid id PK
        uuid user_id FK
        string token_hash
        timestamp expires_at
    }
```

### 设计说明

*   用户账号与组织成员身份分离。
*   一个用户可以加入多个组织。
*   一个组织可以有多个用户。
*   Membership 决定用户在当前组织中的角色。
*   组织成员被移除后，应立即失去对应组织的访问权限。
*   角色权限使用权限码统一管理。

建议唯一约束：

```
users.email
organizations.slug
memberships(organization_id, user_id)
roles(code)
permissions(code)
role_permissions(role_id, permission_id)
```

角色可以采用系统预置角色，也可以通过组织范围的角色记录进行扩展。

## 3.2 项目与需求关系

```
erDiagram
    ORGANIZATIONS ||--o{ PROJECTS : owns
    PROJECTS ||--o{ REQUIREMENT_DOCUMENTS : contains
    REQUIREMENT_DOCUMENTS ||--o{ REQUIREMENT_DOCUMENT_VERSIONS : versions
    REQUIREMENT_DOCUMENT_VERSIONS ||--o{ REQUIREMENT_ANALYSES : analyzed
    REQUIREMENT_ANALYSES ||--o{ REQUIREMENT_QUESTION_RESOLUTIONS : contains
    REQUIREMENT_DOCUMENT_VERSIONS ||--o{ AI_TASKS : source

    PROJECTS {
        uuid id PK
        uuid organization_id FK
        string name
        string description
        string status
        uuid created_by FK
        timestamp created_at
    }

    REQUIREMENT_DOCUMENTS {
        uuid id PK
        uuid organization_id FK
        uuid project_id FK
        string document_key
        string document_name
        string status
        timestamp created_at
    }

    REQUIREMENT_DOCUMENT_VERSIONS {
        uuid id PK
        uuid organization_id FK
        uuid document_id FK
        integer version
        string object_key
        string file_hash
        text parsed_content
        boolean is_active
        timestamp created_at
    }

    REQUIREMENT_ANALYSES {
        uuid id PK
        uuid organization_id FK
        uuid project_id FK
        uuid document_version_id FK
        string module
        text summary
        jsonb analysis_data
        timestamp created_at
    }

    REQUIREMENT_QUESTION_RESOLUTIONS {
        uuid id PK
        uuid organization_id FK
        uuid analysis_id FK
        string question_id
        string status
        text resolution
        text comment
        uuid resolved_by FK
        timestamp updated_at
    }
```

### 关键设计调整

旧项目的 `documents` 同时承担文档主体和版本记录职责。

V2.0 将其拆分为：

*   `requirement_documents`：文档主体。
*   `requirement_document_versions`：文档版本。

例如：

```
需求文档：战斗系统设计

版本 1
版本 2
版本 3
```

同一个文档主体对应多个不可覆盖的版本。

需求分析必须绑定精确的文档版本，不能只关联文档主体。

这样可以保证历史分析结果始终能找到当时使用的原始需求内容。

## 3.3 测试点关系

```
erDiagram
    PROJECTS ||--o{ TEST_POINT_BATCHES : owns
    REQUIREMENT_ANALYSES ||--o{ TEST_POINT_BATCHES : generates
    TEST_POINT_BATCHES ||--o{ TEST_POINTS : contains
    TEST_POINTS ||--o{ TEST_POINT_HISTORIES : records

    TEST_POINT_BATCHES {
        uuid id PK
        uuid organization_id FK
        uuid project_id FK
        uuid requirement_analysis_id FK
        uuid ai_task_id FK
        string final_status
        string batch_status
        jsonb validation_report
        jsonb review_report
        timestamp generated_at
    }

    TEST_POINTS {
        uuid id PK
        uuid organization_id FK
        uuid batch_id FK
        string point_id
        text original_content
        text current_content
        string ai_review_status
        string manual_review_status
        uuid reviewed_by FK
        boolean is_deleted
        timestamp created_at
    }

    TEST_POINT_HISTORIES {
        uuid id PK
        uuid organization_id FK
        uuid test_point_id FK
        string action_type
        jsonb before_data
        jsonb after_data
        text comment
        uuid operated_by FK
        timestamp created_at
    }
```

### 关键设计调整

保留原有测试点批次、测试点和历史记录关系。

新增：

*   `organization_id`
*   `reviewed_by`
*   `operated_by`
*   `ai_task_id`

测试点的人工审核状态与 AI 审查状态继续分离。

测试点历史应保留操作前后数据，不应只保存最终内容。

## 3.4 测试用例关系

```
erDiagram
    TEST_POINT_BATCHES ||--o{ TEST_CASE_GENERATION_BATCHES : source
    TEST_CASE_GENERATION_BATCHES ||--o{ TEST_CASE_BATCH_POINTS : selects
    TEST_POINTS ||--o{ TEST_CASE_BATCH_POINTS : snapshot
    TEST_CASE_BATCH_POINTS ||--o{ TEST_CASE_CANDIDATES : produces
    TEST_CASE_CANDIDATES ||--o{ TEST_CASE_VERSIONS : versions
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_VALIDATIONS : validates
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_REVIEW_RECORDS : reviewed
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_MANUAL_REVIEWS : reviewed
    TEST_CASE_REVIEW_RECORDS ||--o{ TEST_CASE_REVIEW_CONFIRMATIONS : confirmed

    TEST_CASE_GENERATION_BATCHES {
        uuid id PK
        uuid organization_id FK
        uuid project_id FK
        uuid requirement_analysis_id FK
        uuid ai_task_id FK
        string module
        string status
        jsonb generation_config
        integer total_points
        integer total_candidates
        timestamp created_at
    }

    TEST_CASE_BATCH_POINTS {
        uuid id PK
        uuid organization_id FK
        uuid batch_id FK
        uuid test_point_id FK
        string point_id
        jsonb point_content_snapshot
        jsonb validation_report
    }

    TEST_CASE_CANDIDATES {
        uuid id PK
        uuid organization_id FK
        uuid batch_id FK
        uuid batch_point_id FK
        integer candidate_no
        integer current_version
        string manual_review_status
        timestamp created_at
    }

    TEST_CASE_VERSIONS {
        uuid id PK
        uuid organization_id FK
        uuid candidate_id FK
        integer version_no
        jsonb content
        string change_type
        text change_note
        uuid created_by FK
        timestamp created_at
    }

    TEST_CASE_VALIDATIONS {
        uuid id PK
        uuid organization_id FK
        uuid candidate_id FK
        uuid candidate_version_id FK
        boolean passed
        integer error_count
        integer warning_count
        jsonb report
        timestamp created_at
    }

    TEST_CASE_REVIEW_RECORDS {
        uuid id PK
        uuid organization_id FK
        uuid candidate_id FK
        uuid candidate_version_id FK
        string overall_status
        text summary
        jsonb report
        string model_name
        timestamp created_at
    }

    TEST_CASE_MANUAL_REVIEWS {
        uuid id PK
        uuid organization_id FK
        uuid candidate_id FK
        uuid candidate_version_id FK
        string action_type
        text comment
        uuid reviewed_by FK
        timestamp created_at
    }

    TEST_CASE_REVIEW_CONFIRMATIONS {
        uuid id PK
        uuid organization_id FK
        uuid reviewer_record_id FK
        uuid candidate_id FK
        uuid candidate_version_id FK
        string confirmation_status
        text confirmation_comment
        uuid confirmed_by FK
        timestamp confirmed_at
    }
```

### 关键设计调整

必须保留当前项目中一个非常重要的设计：

**AI Reviewer、Python 校验、人工审核都必须绑定具体的测试用例版本。**

例如：

```
候选用例 A
  |
  |--- V1
  |     |--- Python 校验记录
  |     |--- AI Reviewer 记录
  |     |--- 人工审核记录
  |
  |--- V2
  |     |--- Python 校验记录
  |     |--- AI Reviewer 记录
  |     |--- 人工审核记录
```

V2 的审核结果不能覆盖 V1 的审核结果。

另外，`test_case_batch_points` 保存生成时的测试点内容快照。即使原测试点后来发生修改，也不能影响历史测试用例生成批次的来源记录。

## 3.5 AI 任务关系

```
erDiagram
    ORGANIZATIONS ||--o{ AI_TASKS : owns
    USERS ||--o{ AI_TASKS : creates
    AI_TASKS ||--o{ AI_TASK_ATTEMPTS : executes
    AI_TASKS ||--o{ AI_TASK_EVENTS : emits
    AI_TASKS ||--o{ AI_USAGE_RECORDS : consumes
    AI_PROVIDERS ||--o{ AI_MODEL_CONFIGS : provides
    AI_PROMPT_TEMPLATES ||--o{ AI_PROMPT_VERSIONS : versions

    AI_TASKS {
        uuid id PK
        uuid organization_id FK
        uuid created_by FK
        string task_type
        string status
        string idempotency_key
        jsonb input_snapshot
        jsonb result_snapshot
        text error_message
        timestamp created_at
        timestamp started_at
        timestamp finished_at
    }

    AI_TASK_ATTEMPTS {
        uuid id PK
        uuid organization_id FK
        uuid task_id FK
        integer attempt_no
        string status
        string provider
        string model
        text error_message
        timestamp started_at
        timestamp finished_at
    }

    AI_TASK_EVENTS {
        uuid id PK
        uuid organization_id FK
        uuid task_id FK
        string event_type
        jsonb event_data
        timestamp created_at
    }

    AI_USAGE_RECORDS {
        uuid id PK
        uuid organization_id FK
        uuid task_id FK
        string provider
        string model
        integer input_tokens
        integer output_tokens
        timestamp created_at
    }

    AI_PROVIDERS {
        uuid id PK
        uuid organization_id FK
        string provider_code
        string display_name
        string status
    }

    AI_MODEL_CONFIGS {
        uuid id PK
        uuid organization_id FK
        uuid provider_id FK
        string model_name
        string endpoint
        string encrypted_api_key
    }

    AI_PROMPT_TEMPLATES {
        uuid id PK
        uuid organization_id FK
        string prompt_code
        string name
    }

    AI_PROMPT_VERSIONS {
        uuid id PK
        uuid prompt_template_id FK
        integer version_no
        text prompt_content
        timestamp created_at
    }
```

### 关键设计调整

旧项目中的 `requirement_analysis_jobs` 只管理需求分析任务。

V2.0 使用统一的 `ai_tasks` 管理所有 AI 任务：

*   需求分析。
*   测试点生成。
*   测试用例生成。
*   AI Reviewer。
*   质量复检。
*   后续扩展的 AI 工作流。

具体业务批次继续保留，不将所有业务数据都塞入 AI 任务表。

两者职责：

| 数据实体 | 职责 |
| --- | --- |
| ai\_tasks | AI 任务生命周期和执行状态 |
| ai\_task\_attempts | 每次执行和重试记录 |
| ai\_task\_events | 任务进度和事件 |
| generation\_batches | 测试点业务生成批次 |
| test\_case\_generation\_batches | 测试用例业务生成批次 |

AI 任务和业务批次通过 `ai_task_id` 建立关系。

---

# 四、现有 16 张表迁移映射

## 4.1 迁移映射总表

| 旧表 | V2.0 目标表 | 迁移策略 |
| --- | --- | --- |
| projects | projects | 保留，增加组织归属和创建人 |
| documents | requirement\_documents + requirement\_document\_versions | 拆分主体与版本 |
| requirement\_analyses | requirement\_analyses | 保留，绑定精确文档版本 |
| requirement\_analysis\_jobs | ai\_tasks + ai\_task\_attempts | 转为统一任务体系 |
| requirement\_analysis\_question\_resolutions | requirement\_question\_resolutions | 保留，增加处理人 |
| generation\_batches | test\_point\_batches | 保留，增加任务关联 |
| test\_points | test\_points | 保留，增加组织和审核人 |
| test\_point\_history | test\_point\_histories | 保留，增加操作人 |
| test\_case\_generation\_batches | test\_case\_generation\_batches | 保留，增加任务关联 |
| test\_case\_generation\_batch\_points | test\_case\_batch\_points | 保留快照 |
| test\_case\_candidates | test\_case\_candidates | 保留，增加组织归属 |
| test\_case\_candidate\_versions | test\_case\_versions | 保留，增加创建人 |
| test\_case\_validation\_records | test\_case\_validations | 保留，继续绑定精确版本 |
| test\_case\_reviewer\_records | test\_case\_review\_records | 保留，继续绑定精确版本 |
| test\_case\_manual\_reviews | test\_case\_manual\_reviews | 保留，增加审核人 |
| test\_case\_reviewer\_confirmations | test\_case\_review\_confirmations | 保留，增加组织归属 |

## 4.2 重点迁移说明

### A. projects

旧结构：

```
id
name
description
status
created_at
updated_at
archived_at
```

新结构增加：

```
organization_id
created_by
updated_by
```

项目必须归属于一个组织。

迁移时先创建默认组织，再把旧项目全部关联到该组织。

### B. documents 拆分

旧结构同时保存文档名称、版本号、文件路径和解析内容。

新结构拆为：

```
requirement_documents
requirement_document_versions
```

迁移逻辑：

1.  按 `project_id + document_key` 分组。
2.  创建一个文档主体。
3.  每条旧 documents 记录创建一个版本记录。
4.  将原始文件转移到对象存储。
5.  更新版本记录中的 object\_key。
6.  保留原文件 Hash 和解析内容。
7.  保留原有版本号和有效版本状态。

特别注意：

旧 `documents.id` 是被其他业务表引用的版本记录 ID。

拆分后，必须建立旧 document ID 到新 document\_version ID 的映射表，不能简单地将旧 ID 全部改成文档主体 ID。

### C. requirement\_analyses

保留原分析 JSON 和摘要。

旧分析记录关联：

```
project_id
document_id
```

迁移后建议关联：

```
organization_id
project_id
document_version_id
```

确保历史分析绑定精确文档版本。

### D. requirement\_analysis\_jobs

将旧任务转为：

```
ai_tasks
ai_task_attempts
```

迁移时：

*   原任务 ID 尽可能保留为新任务 ID。
*   `project_id`、`document_id` 通过关联映射恢复。
*   原状态映射到统一任务状态。
*   `error_message` 保留。
*   `created_at`、`updated_at`、`completed_at` 尽可能保留。
*   旧任务没有的 Token 和模型信息不能伪造，允许为空。

旧状态映射：

| 旧状态 | 新状态 |
| --- | --- |
| pending | pending |
| running | running 或 failed，需结合迁移时任务实际状态判断 |
| completed | succeeded |
| failed | failed |

迁移时正在运行的旧任务不应直接假设可以继续执行，建议标记为需要人工检查或按失败任务重新发起。

### E. generation\_batches

重命名为：

```
test_point_batches
```

保留：

*   validation\_report\_json
*   review\_report\_json
*   final\_status
*   batch\_status
*   generated\_at
*   created\_at

增加：

```
organization_id
ai_task_id
created_by
```

原 `batch_status` 与 `final_status` 表达不同含义，应继续分开，不要合并成一个字段。

### F. test\_points 和 test\_point\_history

保留现有内容和审核状态。

新增操作者字段：

```
reviewed_by
operated_by
```

需要注意，旧记录没有完整的用户操作人信息时，应保留 NULL 或迁移为系统操作，不得伪造用户 ID。

### G. test\_case\_generation\_batch\_points

保留：

```
point_content_json
collection_validation_report_json
```

这是测试用例生成时的来源快照。

不建议删除或改成只关联测试点 ID。

### H. test\_case\_candidates 与版本表

继续保留：

*   候选用例。
*   当前版本号。
*   历史版本。
*   AI 生成和人工修改的变更类型。

建议新版本记录增加：

```
created_by
```

对于无法识别的历史创建人允许为空。

### I. Python 校验与 AI Reviewer

保留现有记录结构和版本绑定关系。

目标表：

```
test_case_validations
test_case_review_records
```

确保：

```
candidate_id + candidate_version_id
```

始终对应同一个候选用例及其版本。

### J. 人工审核与 Reviewer 确认

保留审核动作、审核评论、确认状态和确认时间。

新增：

```
reviewed_by
confirmed_by
```

其中原 `confirmed_by` 是 TEXT，迁移前需要确认其保存的是用户 ID、用户名还是其他标识。

如果无法准确匹配新用户，应保留历史原始标识，不能强行关联错误账号。

---

# 五、V2.0 数据库约束设计

## 5.1 组织隔离约束

所有组织级业务表增加：

```
organization_id NOT NULL
```

同时建立：

```
UNIQUE (organization_id, id)
```

跨表关联使用组织维度的复合外键。

例如：

```
projects:
  id
  organization_id

test_points:
  id
  organization_id
  batch_id
```

测试点关联批次时，必须同时匹配：

```
organization_id
batch_id
```

不能只检查批次 ID。

## 5.2 关键唯一约束

建议：

```
memberships:
  UNIQUE (organization_id, user_id)

projects:
  UNIQUE (organization_id, id)

requirement_documents:
  UNIQUE (organization_id, project_id, document_key)

requirement_document_versions:
  UNIQUE (organization_id, document_id, version)

test_points:
  UNIQUE (organization_id, batch_id, point_id)

test_case_candidates:
  UNIQUE (organization_id, batch_id, batch_point_id, candidate_no)

test_case_versions:
  UNIQUE (organization_id, candidate_id, version_no)
```

## 5.3 审核记录约束

校验、Reviewer 和人工审核都需要绑定版本。

例如：

```
test_case_validations:
  candidate_id
  candidate_version_id

test_case_review_records:
  candidate_id
  candidate_version_id

test_case_manual_reviews:
  candidate_id
  candidate_version_id
```

数据库需要通过复合外键确保候选 ID 和版本 ID 匹配。

Reviewer 人工确认还需要确保：

*   Reviewer 记录属于该候选用例。
*   Reviewer 记录对应的版本就是被确认的版本。

## 5.4 删除策略

建议区分：

*   用户注销：软删除或停用。
*   组织停用：保留业务数据。
*   项目归档：保留历史记录。
*   需求文档删除：保留历史版本及引用关系。
*   测试点删除：保留历史操作记录。
*   测试用例版本：禁止物理覆盖。

核心业务数据不应通过级联删除导致历史记录消失。

---

# 六、数据迁移执行方案

## 6.1 迁移总体顺序

```
1. 创建组织
      |
2. 创建用户和成员关系
      |
3. 迁移项目
      |
4. 迁移需求文档主体
      |
5. 迁移需求文档版本
      |
6. 迁移需求分析与问题确认
      |
7. 迁移 AI 任务
      |
8. 迁移测试点批次
      |
9. 迁移测试点和历史
      |
10. 迁移测试用例批次
      |
11. 迁移批次选点快照
      |
12. 迁移候选用例和版本
      |
13. 迁移校验与 Reviewer 记录
      |
14. 迁移人工审核和确认
      |
15. 迁移文件到对象存储
      |
16. 数据完整性核对
```

## 6.2 迁移映射表

迁移程序需要建立 ID 映射关系：

```
migration_id_maps
  id
  source_table
  source_id
  target_table
  target_id
  migrated_at
  migration_status
```

建议对：

*   项目 ID。
*   文档主体 ID。
*   文档版本 ID。
*   需求分析 ID。
*   AI 任务 ID。
*   测试点批次 ID。
*   测试点 ID。
*   测试用例批次 ID。
*   候选用例 ID。
*   候选版本 ID。

建立明确映射。

不要依赖不同数据库中 UUID 或文本 ID 的偶然一致。

## 6.3 数据校验

迁移后至少检查：

| 校验项 | 验收标准 |
| --- | --- |
| 项目数量 | 源目标一致 |
| 文档版本数量 | 源目标一致 |
| 需求分析数量 | 源目标一致 |
| 测试点数量 | 源目标一致 |
| 测试点历史数量 | 源目标一致 |
| 测试用例批次数量 | 源目标一致 |
| 候选用例数量 | 源目标一致 |
| 候选版本数量 | 源目标一致 |
| Python 校验记录 | 源目标一致 |
| Reviewer 记录 | 源目标一致 |
| 人工审核记录 | 源目标一致 |
| Reviewer 确认记录 | 源目标一致 |
| 外键完整性 | 无孤立关联 |
| 组织归属 | 所有业务数据均有合法组织 |
| 文件完整性 | Hash 校验通过 |

---

# 七、当前发现的设计风险

| 编号 | 风险 | 处理方案 |
| --- | --- | --- |
| DB-01 | 旧数据库缺少组织归属 | 迁移时统一关联默认组织 |
| DB-02 | 文档主体与版本混合 | 拆分文档表和版本表 |
| DB-03 | 旧任务与 AI 业务批次耦合 | 引入统一 AI Task |
| DB-04 | 历史操作人信息不完整 | 保留原始记录，无法识别时允许为空 |
| DB-05 | 旧文件路径依赖服务器目录 | 转移至对象存储 |
| DB-06 | 旧数据时间时区语义待确认 | 迁移时保留原始时间并明确时区解释 |
| DB-07 | 部分跨表关联缺少组织约束 | 增加组织维度复合外键 |
| DB-08 | 旧数据库初始化统计不一致 | 以实际建表 SQL 为准，修正文档统计 |

---

# 八、数据库设计阶段的交付标准

正式开始后端开发之前，需要完成：

- [ ] 全部目标表的字段级设计。
- [ ] 每张表的主键和外键设计。
- [ ] 所有唯一约束和索引设计。
- [ ] 所有组织级数据的隔离约束。
- [ ] 认证与组织权限数据模型。
- [ ] 文档主体与版本拆分方案。
- [ ] AI 任务与业务批次关系。
- [ ] 测试用例版本和审核关系。
- [ ] 文件对象存储元数据设计。
- [ ] 旧表到新表的字段级映射。
- [ ] 历史数据迁移和校验方案。

**本阶段最终目标：** 在不丢失现有业务历史的前提下，建立能够支持独立部署、多组织隔离和未来 SaaS 化的 PostgreSQL 数据模型。