# 第七部分：旧 SQLite 数据库完整盘点与 V2.0 迁移映射矩阵
## 第七部分：旧 SQLite 数据库完整盘点与 V2.0 迁移映射矩阵

**文档性质：** 旧库结构核对与迁移映射设计稿  
**旧库版本基准：** `release/v1.1.0`  
**旧数据库类型：** SQLite  
**目标数据库：** PostgreSQL  
**目标架构：** GameTest-AI V2.0，48 张目标表  
**当前阶段：** 只做分析与设计，不执行 DDL、不修改代码、不迁移数据

---

# 一、盘点依据与结论

本次以仓库 `release/v1.1.0` 分支的 `database/init_db.py` 为主要结构依据，并参考：

*   `database/connection.py`
*   `database/repositories/document_repository.py`

旧库的建表 SQL 在 `database/init_db.py` 中集中定义。

## 1.1 旧库真实表数量

经逐条检查建表定义，旧库共包含 16 张业务表。

| 序号 | 旧表名 | 业务领域 |
| --- | --- | --- |
| 1 | `projects` | 游戏项目 |
| 2 | `documents` | 策划文档 |
| 3 | `requirement_analyses` | 需求分析 |
| 4 | `requirement_analysis_jobs` | 需求分析业务 Job |
| 5 | `requirement_analysis_question_resolutions` | 需求分析问题确认 |
| 6 | `generation_batches` | 测试点生成批次 |
| 7 | `test_points` | 测试点 |
| 8 | `test_point_history` | 测试点操作历史 |
| 9 | `test_case_generation_batches` | 测试用例生成批次 |
| 10 | `test_case_generation_batch_points` | 测试用例批次选点 |
| 11 | `test_case_candidates` | 候选测试用例 |
| 12 | `test_case_candidate_versions` | 候选用例版本 |
| 13 | `test_case_validation_records` | Python 自动校验 |
| 14 | `test_case_reviewer_records` | AI Reviewer 审核 |
| 15 | `test_case_manual_reviews` | 人工审核 |
| 16 | `test_case_reviewer_confirmations` | Reviewer 人工确认 |

**数量核对：16 张。**

旧初始化函数中的以下信息存在统计不一致：

*   注释称有六张核心表。
*   实际核心业务定义中包含八张表。
*   初始化完成提示称业务表总计 15 张。
*   实际 `CREATE TABLE` 定义包含 16 张表。

V2.0 迁移盘点以实际建表定义为准，不采用旧代码中的统计文案。

## 1.2 当前盘点的边界

已经核实：

*   16 张旧表名称。
*   16 张旧表的建表字段。
*   已定义的主键、外键、唯一约束和 CHECK 约束。
*   `init_db.py` 中定义的主要索引。
*   文档版本、测试点历史、测试用例版本与审核记录的主要关系。

尚未核实：

*   实际 SQLite 数据库文件中的记录数量。
*   各字段实际 NULL 分布。
*   实际数据是否满足所有外键约束。
*   数据库是否经过后续手动变更。
*   数据库文件及附件是否全部存在。
*   旧库中 JSON 内容是否存在格式异常。
*   历史记录是否存在业务层面无法解释的状态。

因此，本文件中的字段以源码建表定义为准，不能直接视为实际数据库文件的最终结构。

---

# 二、旧库表结构与字段清单

## 2.1 `projects` —— 游戏项目

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 项目 ID |
| `name` | TEXT | NOT NULL | 项目名称 |
| `description` | TEXT | DEFAULT '' | 项目描述 |
| `status` | TEXT | NOT NULL，默认 active | active / archived |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |
| `updated_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 更新时间 |
| `archived_at` | TEXT | 可空 | 归档时间 |

关联：

*   `documents.project_id` → `projects.id`
*   `requirement_analyses.project_id` → `projects.id`
*   `requirement_analysis_jobs.project_id` → `projects.id`
*   `generation_batches.project_id` → `projects.id`
*   `test_case_generation_batches.project_id` → `projects.id`

迁移注意：

*   旧项目 ID 应进入新项目的 ID 映射。
*   新增 `organization_id`。
*   旧数据没有组织归属，必须通过迁移策略分配到明确的默认组织或目标组织。
*   不得将所有项目无条件归入某个组织而不保留迁移记录。

## 2.2 `documents` —— 策划文档及版本

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 文档版本 ID |
| `project_id` | TEXT | NOT NULL，FK | 所属项目 |
| `document_key` | TEXT | NOT NULL | 文档逻辑标识 |
| `document_name` | TEXT | NOT NULL | 文档名称 |
| `file_type` | TEXT | NOT NULL | 文件类型 |
| `version` | INTEGER | NOT NULL，默认 1 | 文档版本号 |
| `file_path` | TEXT | 可空 | 文件路径 |
| `parsed_content` | TEXT | DEFAULT '' | 解析文本 |
| `file_hash` | TEXT | 可空 | 文件哈希 |
| `page_count` | INTEGER | 可空 | 页数 |
| `char_count` | INTEGER | DEFAULT 0 | 字符数量 |
| `is_deleted` | INTEGER | NOT NULL，默认 0 | 逻辑删除 |
| `is_active` | INTEGER | NOT NULL，默认 0 | 是否有效版本 |
| `deleted_at` | TEXT | 可空 | 删除时间 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |

约束：

*   `FOREIGN KEY (project_id) REFERENCES projects(id)`
*   `UNIQUE (project_id, document_key, version)`
*   `is_deleted`、`is_active` 只能为 0 或 1。
*   后续初始化逻辑增加了同一文档标识下有效版本的部分唯一索引。

迁移注意：

旧表将文档逻辑实体、文档版本、文件路径和解析内容放在同一张表中。

V2.0 拆分为：

*   `requirement_documents`
*   `requirement_document_versions`
*   `stored_files`
*   `file_storage_objects`
*   `file_attachments`

建议映射：

*   `project_id` → 新项目 ID。
*   `document_key` → `requirement_documents.document_key`。
*   `document_name` → 版本记录中的名称快照，必要时同时维护文档主体名称。
*   `version` → `requirement_document_versions.version_no`。
*   `parsed_content` → `requirement_document_versions.parsed_content`。
*   `file_path` → 文件对象的迁移来源路径，不能直接当作新的 Object Key。
*   `file_hash` → 文件 SHA256 校验依据。
*   `page_count`、`char_count` → 文档版本解析元数据。
*   `is_deleted`、`deleted_at` → 逻辑删除状态与时间。

重要：

一个旧 `documents` 记录代表一个具体版本，不是一个文档逻辑主体。

必须先按 `project_id + document_key` 分组，再创建新文档主体和对应版本记录。

不能将每一条旧文档记录都直接创建成一个新的独立文档主体。

## 2.3 `requirement_analyses` —— 结构化需求分析

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 分析 ID |
| `project_id` | TEXT | NOT NULL，FK | 项目 |
| `document_id` | TEXT | NOT NULL，FK | 来源文档版本 |
| `module` | TEXT | NOT NULL，默认 '' | 所属模块 |
| `summary` | TEXT | DEFAULT '' | 分析摘要 |
| `analysis_json` | TEXT | NOT NULL | 结构化分析结果 |
| `is_active` | INTEGER | NOT NULL，默认 0 | 旧有效标记 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |

迁移注意：

*   `document_id` 必须映射到具体的 `requirement_document_versions`。
*   `analysis_json` 必须保留原始内容。
*   需要验证 JSON 格式。
*   不能仅凭 `is_active` 将历史分析直接覆盖成新分析。
*   V2.0 的分析记录应绑定精确文档版本。

目标表：

*   `requirement_analyses`

## 2.4 `requirement_analysis_jobs` —— 需求分析执行任务

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 旧任务 ID |
| `project_id` | TEXT | NOT NULL，FK | 项目 |
| `document_id` | TEXT | NOT NULL，FK | 来源文档 |
| `status` | TEXT | NOT NULL，默认 running | pending / running / completed / failed |
| `error_message` | TEXT | NOT NULL，默认 '' | 错误信息 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |
| `updated_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 更新时间 |
| `completed_at` | TEXT | 可空 | 完成时间 |

迁移注意：

*   旧 Job 与最终分析结果分离，迁移到独立 `requirement_analysis_jobs`，不得映射为 AI Task。
*   新架构通过 `ai_tasks.requirement_analysis_job_id` 实现一个 Job 关联一个或多个 Task。
*   旧 Job 没有独立 AI Task、Attempt 和 Event 历史，不得补造重试次数、模型调用记录和 Token 用量。
*   旧 Job 状态按明确映射转换：`pending → pending`、`running → running`、`completed → succeeded`、`failed → failed`；遇到未列出的状态必须保留原始值并进入人工核对，不得猜测转换。
*   旧表没有可靠的触发用户字段，因此迁移 Job 的 `trigger_source` 设置为 `legacy_import`，`requested_by` 保持 NULL；不得伪造用户或误标为 system 触发。
*   `created_at`、`updated_at` 按原值迁移；旧 `completed_at` 在 status=completed 时映射为新 Job 的 `completed_at`。若 status=failed 且旧 `completed_at` 含义不能由旧服务代码证明，则保留原始值到迁移元数据并将 `failed_at` 留空，进入异常核对。
*   旧 `document_id` 必须通过文档版本映射同时解析出新文档主体 ID 和具体版本 ID；无法唯一解析时不得创建伪造的 Job 版本关联，必须记录迁移异常。
*   旧 `requirement_analyses` 的 `job_id` 只有在来源文档版本及执行时间等证据能够唯一确认时才填写；无法证明的历史分析设置 `job_id = NULL`、`is_legacy_import = TRUE` 并记录迁移说明。新建分析必须绑定 Job。

目标表：

*   `requirement_analysis_jobs`
*   `ai_tasks`、`ai_task_attempts` 仅迁移有独立、可验证历史执行证据的记录；当前旧库没有此类明细时记录数为 0。

## 2.5 `requirement_analysis_question_resolutions` —— 需求问题确认

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 确认记录 ID |
| `analysis_id` | TEXT | NOT NULL，FK | 需求分析 |
| `question_id` | TEXT | NOT NULL | 原问题标识 |
| `status` | TEXT | NOT NULL，默认 pending | pending / confirmed / modified |
| `resolution` | TEXT | NOT NULL，默认 '' | 处理结果 |
| `comment` | TEXT | NOT NULL，默认 '' | 备注 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |
| `updated_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 更新时间 |

约束：

*   `UNIQUE (analysis_id, question_id)`

迁移注意：

旧表同一分析下的同一问题只保留一条处理记录。

V2.0 的 `requirement_question_resolutions` 需要明确是否采用追加式历史记录。如果保留旧数据的最终状态，应保留原始 ID、创建时间和更新时间，不得将更新时间伪造成多次操作历史。

目标表：

*   `requirement_question_resolutions`

## 2.6 `generation_batches` —— 测试点生成批次

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 批次 ID |
| `project_id` | TEXT | NOT NULL，FK | 项目 |
| `requirement_analysis_id` | TEXT | NOT NULL，FK | 需求分析 |
| `validation_report_json` | TEXT | 可空 | 校验报告 |
| `review_report_json` | TEXT | 可空 | AI Review 报告 |
| `final_status` | TEXT | NOT NULL | 最终状态 |
| `generated_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 生成时间 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |
| `batch_status` | TEXT | 后续 ALTER 增加 | effective / obsolete |

`final_status` 允许：

*   `ready_for_manual_review`
*   `needs_manual_review`
*   `review_failed`
*   `validation_failed`

迁移注意：

*   原表同时承载业务批次、生成结果和报告信息。
*   V2.0 将业务批次与 AI Task 分离。
*   `validation_report_json`、`review_report_json` 的迁移位置需要根据报告内容拆解。
*   `batch_status` 是后续兼容迁移增加的字段，必须以实际数据库 `PRAGMA table_info` 结果确认是否存在。
*   旧批次的有效状态不能仅依赖旧默认值判断。

目标表：

*   `test_point_batches`
*   `test_point_batch_tasks`
*   必要时 `ai_tasks`、`ai_task_attempts`、`ai_task_events`

## 2.7 `test_points` —— 测试点

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 测试点记录 ID |
| `batch_id` | TEXT | NOT NULL，FK | 所属批次 |
| `point_id` | TEXT | NOT NULL | 业务测试点编号 |
| `original_content` | TEXT | NOT NULL | 原始内容 |
| `current_content` | TEXT | NOT NULL | 当前内容 |
| `ai_review_status` | TEXT | NOT NULL，默认 not\_reviewed | AI 审核状态 |
| `manual_review_status` | TEXT | NOT NULL，默认 pending | 人工审核状态 |
| `manual_comment` | TEXT | DEFAULT '' | 人工备注 |
| `reviewed_at` | TEXT | 可空 | 审核时间 |
| `is_deleted` | INTEGER | NOT NULL，默认 0 | 逻辑删除 |
| `deleted_at` | TEXT | 可空 | 删除时间 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |
| `updated_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 更新时间 |

约束：

*   `UNIQUE (batch_id, point_id)`
*   `ai_review_status` 有 CHECK。
*   `manual_review_status` 有 CHECK。
*   `is_deleted` 只能为 0 或 1。

迁移注意：

旧表把测试点主体、当前内容、原始内容和审核状态放在一起。

V2.0 拆分为：

*   `test_points`
*   `test_point_histories`
*   `test_point_sources`

需要保留：

*   旧测试点 ID。
*   旧批次关系。
*   原始内容。
*   当前内容。
*   原审核状态。
*   删除状态与时间。

如果旧库没有完整的逐次编辑历史，不得把 `original_content` 和 `current_content` 之间的差异伪造成完整编辑历史。

目标表：

*   `test_points`
*   `test_point_histories`

## 2.8 `test_point_history` —— 测试点操作历史

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 历史记录 ID |
| `test_point_id` | TEXT | NOT NULL，FK | 测试点 |
| `batch_id` | TEXT | NOT NULL，FK | 所属批次 |
| `action_type` | TEXT | NOT NULL | 操作类型 |
| `before_data` | TEXT | 可空 | 操作前数据 |
| `after_data` | TEXT | 可空 | 操作后数据 |
| `comment` | TEXT | DEFAULT '' | 备注 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 操作时间 |

`action_type` 允许：

*   `created`
*   `edited`
*   `approved`
*   `rejected`
*   `deleted`
*   `restored`
*   `batch_approved`
*   `batch_rejected`

迁移注意：

*   旧历史表是重要的审计来源。
*   `before_data`、`after_data` 必须保留原始文本。
*   应解析 JSON，但解析失败时仍保留原文。
*   `batch_id` 需要映射到新批次。
*   如果历史记录缺少操作者 ID，不得补造用户。
*   历史事件不能直接全部等同于新版本记录，需要按 `action_type` 区分操作事件与内容版本变化。

目标表：

*   `test_point_histories`
*   `audit_logs`（仅在确实符合审计事件语义时建立关联或迁移副本，不重复制造虚假审计信息）

---

# 三、旧测试用例领域八张表

## 3.1 `test_case_generation_batches`

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 生成批次 ID |
| `project_id` | TEXT | NOT NULL，FK | 项目 |
| `requirement_analysis_id` | TEXT | NOT NULL，FK | 需求分析 |
| `module` | TEXT | NOT NULL，默认 '' | 模块 |
| `status` | TEXT | NOT NULL，默认 pending | pending / running / completed / failed |
| `generation_config_json` | TEXT | 可空 | 生成配置 |
| `total_points` | INTEGER | NOT NULL，默认 0 | 选点数 |
| `total_candidates` | INTEGER | NOT NULL，默认 0 | 候选数 |
| `error_message` | TEXT | DEFAULT '' | 错误信息 |
| `started_at` | TEXT | 可空 | 开始时间 |
| `completed_at` | TEXT | 可空 | 完成时间 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |

目标表：

*   `test_case_generation_batches`
*   `test_case_generation_batch_tasks`

迁移原则：

*   旧批次是业务批次。
*   不将旧批次直接等同于单次 AI Task。
*   旧批次没有真实 AI Task 明细时，不得伪造一对多任务关系。
*   原有生成配置和统计信息应保留。

## 3.2 `test_case_generation_batch_points`

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 批次选点 ID |
| `batch_id` | TEXT | NOT NULL，FK | 生成批次 |
| `test_point_id` | TEXT | NOT NULL，FK | 测试点 ID |
| `point_id` | TEXT | NOT NULL | 测试点业务编号 |
| `point_content_json` | TEXT | NOT NULL | 选点内容快照 |
| `collection_validation_report_json` | TEXT | 后续兼容增加 | 集合级校验报告 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |

约束：

*   `UNIQUE (batch_id, test_point_id)`
*   `UNIQUE (batch_id, id)`

目标表：

*   `test_case_batch_points`

迁移注意：

*   `point_content_json` 是重要的历史快照。
*   不应直接用测试点当前内容覆盖旧快照。
*   `collection_validation_report_json` 是后续兼容增加的字段，实际数据库可能因版本不同而存在差异。
*   迁移时必须保留原选点关系。

## 3.3 `test_case_candidates`

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 候选 ID |
| `batch_id` | TEXT | NOT NULL | 批次 ID |
| `batch_point_id` | TEXT | NOT NULL | 批次选点 ID |
| `candidate_no` | INTEGER | NOT NULL，>= 1 | 候选序号 |
| `current_content_json` | TEXT | NOT NULL | 当前内容 |
| `current_version` | INTEGER | NOT NULL，默认 1 | 当前版本号 |
| `manual_review_status` | TEXT | NOT NULL，默认 pending | 人工审核状态 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |
| `updated_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 更新时间 |

约束：

*   `(batch_id, batch_point_id)` 外键指向批次选点。
*   `UNIQUE (batch_id, batch_point_id, candidate_no)`
*   `UNIQUE (id, batch_id)`

目标表：

*   `test_case_candidates`

迁移注意：

*   保留候选主体 ID。
*   `current_content_json` 作为候选当前内容的核对依据。
*   新架构应以 `test_case_versions` 作为版本内容的权威记录。
*   `current_version` 必须与真实版本记录数量和版本号核对。
*   不得仅凭 `current_version` 推造缺失的历史版本。

## 3.4 `test_case_candidate_versions`

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 版本 ID |
| `candidate_id` | TEXT | NOT NULL，FK | 候选 ID |
| `version_no` | INTEGER | NOT NULL，>= 1 | 版本号 |
| `content_json` | TEXT | NOT NULL | 版本内容 |
| `change_type` | TEXT | NOT NULL | ai\_generated / manual\_edit |
| `change_note` | TEXT | DEFAULT '' | 修改说明 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |

约束：

*   `UNIQUE (candidate_id, version_no)`
*   `UNIQUE (candidate_id, id)`

目标表：

*   `test_case_versions`

迁移注意：

*   旧版本 ID 应保留或通过 ID 映射保留来源关系。
*   `content_json` 必须原样保留。
*   `change_type` 不得丢失。
*   不允许把版本表合并回候选表。
*   新表必须保持版本不可覆盖。

## 3.5 `test_case_validation_records`

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 校验记录 ID |
| `candidate_id` | TEXT | NOT NULL | 候选 ID |
| `candidate_version_id` | TEXT | NOT NULL | 版本 ID |
| `passed` | INTEGER | NOT NULL，0 / 1 | 是否通过 |
| `error_count` | INTEGER | NOT NULL，默认 0 | 错误数 |
| `warning_count` | INTEGER | NOT NULL，默认 0 | 警告数 |
| `report_json` | TEXT | NOT NULL | 校验报告 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |

约束：

*   `(candidate_id, candidate_version_id)` 指向同一候选的具体版本。

目标表：

*   `test_case_validations`

迁移注意：

*   必须保留版本级绑定。
*   不允许只迁移候选 ID。
*   `passed` 转为明确布尔值。
*   `report_json` 原文保留并校验 JSON。
*   错误数和警告数必须与报告内容抽样核对。

## 3.6 `test_case_reviewer_records`

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | Reviewer 记录 ID |
| `candidate_id` | TEXT | NOT NULL | 候选 ID |
| `candidate_version_id` | TEXT | NOT NULL | 版本 ID |
| `overall_status` | TEXT | NOT NULL | passed / needs\_review / failed |
| `summary` | TEXT | DEFAULT '' | 摘要 |
| `report_json` | TEXT | NOT NULL | 审核报告 |
| `model_name` | TEXT | DEFAULT '' | 模型名称 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |

目标表：

*   `test_case_review_records`

迁移注意：

*   `model_name` 只能迁移为旧模型名称信息。
*   旧记录缺少 Provider、模型配置 ID、Prompt 版本和 AI Task ID 时不得补造。
*   审核结果必须绑定精确用例版本。

## 3.7 `test_case_manual_reviews`

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 人工审核 ID |
| `candidate_id` | TEXT | NOT NULL | 候选 ID |
| `candidate_version_id` | TEXT | NOT NULL | 版本 ID |
| `action_type` | TEXT | NOT NULL | approved / rejected / modified |
| `comment` | TEXT | DEFAULT '' | 审核备注 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 审核时间 |

约束：

*   `(candidate_id, candidate_version_id)` 指向具体版本。
*   rejected 必须有非空备注。

目标表：

*   `test_case_manual_reviews`

迁移注意：

*   旧表没有审核人字段。
*   不得虚构 `reviewer_user_id`。
*   如果目标表需要审核人字段，应允许 NULL 或建立明确的历史未知标记。
*   保留旧 `action_type` 和 `comment`。

## 3.8 `test_case_reviewer_confirmations`

| 字段 | SQLite 类型 | 约束 / 默认值 | 说明 |
| --- | --- | --- | --- |
| `id` | TEXT | PRIMARY KEY | 确认记录 ID |
| `reviewer_record_id` | TEXT | NOT NULL | Reviewer 记录 ID |
| `candidate_id` | TEXT | NOT NULL | 候选 ID |
| `candidate_version_id` | TEXT | NOT NULL | 版本 ID |
| `confirmation_status` | TEXT | NOT NULL | 确认状态 |
| `confirmation_comment` | TEXT | NOT NULL，默认 '' | 确认说明 |
| `confirmed_by` | TEXT | NOT NULL | 确认人旧标识 |
| `confirmed_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 确认时间 |
| `created_at` | TEXT | NOT NULL，CURRENT\_TIMESTAMP | 创建时间 |

`confirmation_status` 允许：

*   `confirmed_passed`
*   `confirmed_issues`
*   `recheck_required`

约束：

*   候选与版本复合外键。
*   Reviewer 记录、候选与版本三列复合外键。

目标表：

*   `test_case_review_confirmations`

迁移注意：

*   `confirmed_by` 是旧系统确认人标识，必须先判断其真实语义。
*   如果无法对应新 `users.id`，应保留旧标识或迁移为历史操作者快照。
*   不能把任意旧字符串直接当成新用户外键。
*   Reviewer 记录与用例版本绑定关系必须完整保留。

---

# 四、旧表到 V2.0 目标表映射矩阵

## 4.1 旧表整体映射

| 旧 SQLite 表 | V2.0 目标表 | 映射类型 | 处理策略 |
| --- | --- | --- | --- |
| `projects` | `projects` | 直接迁移 + 扩展 | 增加组织归属 |
| `documents` | `requirement_documents` | 拆分迁移 | 按 document\_key 聚合主体 |
| `documents` | `requirement_document_versions` | 拆分迁移 | 每条旧记录形成一个版本 |
| `documents` | `stored_files` | 条件迁移 | 仅真实文件存在时建立 |
| `documents` | `file_storage_objects` | 条件迁移 | 真实文件对象迁移后建立 |
| `documents` | `file_attachments` | 条件迁移 | 建立文档与文件关系 |
| `requirement_analyses` | `requirement_analyses` | 直接迁移 + 扩展 | 绑定新文档版本 |
| `requirement_analysis_jobs` | `requirement_analysis_jobs` | 直接迁移 + 状态转换 | 保留独立业务 Job；不映射为 AI Task |
| `requirement_analysis_question_resolutions` | `requirement_question_resolutions` | 直接迁移 + 语义调整 | 保留旧处理状态 |
| `generation_batches` | `test_point_batches` | 直接迁移 + 拆分 | 业务批次与任务分离 |
| `generation_batches` | `test_point_batch_tasks` | 条件迁移 | 仅有真实任务关系时建立 |
| `test_points` | `test_points` | 拆分迁移 | 主体与当前版本分离 |
| `test_points` | `test_point_histories` | 条件迁移 | 不伪造历史版本 |
| `test_point_history` | `test_point_histories` | 直接迁移 + 事件转换 | 保留历史操作 |
| `test_case_generation_batches` | `test_case_generation_batches` | 直接迁移 + 扩展 | 业务批次保留 |
| `test_case_generation_batches` | `test_case_generation_batch_tasks` | 条件迁移 | 真实任务关系存在时建立 |
| `test_case_generation_batch_points` | `test_case_batch_points` | 直接迁移 + 字段调整 | 保留选点快照 |
| `test_case_candidates` | `test_case_candidates` | 直接迁移 + 拆分 | 候选主体 |
| `test_case_candidate_versions` | `test_case_versions` | 直接迁移 | 保留版本 |
| `test_case_validation_records` | `test_case_validations` | 直接迁移 | 保留版本级校验 |
| `test_case_reviewer_records` | `test_case_review_records` | 直接迁移 | 保留版本级审核 |
| `test_case_manual_reviews` | `test_case_manual_reviews` | 直接迁移 + 扩展 | 审核人缺失需保留 |
| `test_case_reviewer_confirmations` | `test_case_review_confirmations` | 直接迁移 + 扩展 | 保留旧确认标识 |

## 4.2 不允许直接映射的关系

以下内容不能简单复制：

1.  旧 `documents` 到新文档主体：必须按逻辑标识聚合。
2.  旧 `documents.file_path` 到新对象存储：必须验证文件真实存在。
3.  旧 `requirement_analysis_jobs` 只迁移到独立 Job 表；不能转换成 AI Task 或 Attempt。旧库无真实 AI Task / Attempt 明细时不得补造。
4.  旧 `generation_batches` 到多个 AI Task：旧表没有足够证据时不能补造任务关联。
5.  旧 `test_points` 到多条历史版本：没有历史数据的部分不得推导完整编辑过程。
6.  旧 `test_case_candidates.current_version` 到版本表：不能用版本计数代替真实版本号。
7.  旧 `confirmed_by` 到新用户：必须经过身份映射，不得猜测。
8.  旧 `model_name` 到 Provider / Model Config：只有模型名称不足以确认完整供应商配置。

---

# 五、旧数据迁移 ID 映射规范

建议建立独立迁移映射清单，至少记录：

| 字段 | 说明 |
| --- | --- |
| `source_database` | 旧数据库标识 |
| `source_table` | 旧表名 |
| `source_id` | 旧记录 ID |
| `target_table` | 新目标表 |
| `target_id` | 新记录 ID |
| `migration_batch_id` | 本次迁移批次 |
| `migration_status` | pending / migrated / skipped / failed |
| `error_message` | 失败原因 |
| `migrated_at` | 迁移时间 |

建议在迁移程序中维护独立的 ID 映射文件或迁移专用表。

核心要求：

*   旧 ID 尽可能保留，尤其是跨表关系依赖的记录。
*   如果新 ID 必须重建，所有外键必须通过映射表转换。
*   同一条旧记录不能被重复迁移。
*   每张旧表必须有迁移前后记录数量核对。
*   迁移失败必须可重试。
*   不得因某张表迁移失败而静默跳过其子表数据。

---

# 六、迁移前必须执行的 SQLite 实际数据库盘点

当前源码只能说明建表定义，不能证明实际运行数据库与源码完全一致。

正式迁移前必须对实际 `gametest_ai.db` 执行以下检查。

## 6.1 确认数据库文件

旧数据库默认路径：

`data/gametest_ai.db`

路径定义来源：`database/connection.py`。

必须记录：

*   文件是否存在。
*   文件大小。
*   最后修改时间。
*   SHA256。
*   备份文件位置。
*   数据库版本和 SQLite 版本。

## 6.2 获取实际表清单

```
SELECT
    name,
    type,
    sql
FROM sqlite_master
WHERE type IN ('table', 'view')
  AND name NOT LIKE 'sqlite_%'
ORDER BY type, name;
```

## 6.3 获取每张表的字段定义

```
PRAGMA table_info('projects');
PRAGMA table_info('documents');
PRAGMA table_info('requirement_analyses');
PRAGMA table_info('requirement_analysis_jobs');
PRAGMA table_info('requirement_analysis_question_resolutions');
PRAGMA table_info('generation_batches');
PRAGMA table_info('test_points');
PRAGMA table_info('test_point_history');
PRAGMA table_info('test_case_generation_batches');
PRAGMA table_info('test_case_generation_batch_points');
PRAGMA table_info('test_case_candidates');
PRAGMA table_info('test_case_candidate_versions');
PRAGMA table_info('test_case_validation_records');
PRAGMA table_info('test_case_reviewer_records');
PRAGMA table_info('test_case_manual_reviews');
PRAGMA table_info('test_case_reviewer_confirmations');
```

## 6.4 获取外键

```
PRAGMA foreign_key_list('projects');
PRAGMA foreign_key_list('documents');
PRAGMA foreign_key_list('requirement_analyses');
PRAGMA foreign_key_list('requirement_analysis_jobs');
PRAGMA foreign_key_list('requirement_analysis_question_resolutions');
PRAGMA foreign_key_list('generation_batches');
PRAGMA foreign_key_list('test_points');
PRAGMA foreign_key_list('test_point_history');
PRAGMA foreign_key_list('test_case_generation_batches');
PRAGMA foreign_key_list('test_case_generation_batch_points');
PRAGMA foreign_key_list('test_case_candidates');
PRAGMA foreign_key_list('test_case_candidate_versions');
PRAGMA foreign_key_list('test_case_validation_records');
PRAGMA foreign_key_list('test_case_reviewer_records');
PRAGMA foreign_key_list('test_case_manual_reviews');
PRAGMA foreign_key_list('test_case_reviewer_confirmations');
```

## 6.5 获取索引

```
PRAGMA index_list('projects');
PRAGMA index_list('documents');
PRAGMA index_list('requirement_analyses');
PRAGMA index_list('requirement_analysis_jobs');
PRAGMA index_list('requirement_analysis_question_resolutions');
PRAGMA index_list('generation_batches');
PRAGMA index_list('test_points');
PRAGMA index_list('test_point_history');
PRAGMA index_list('test_case_generation_batches');
PRAGMA index_list('test_case_generation_batch_points');
PRAGMA index_list('test_case_candidates');
PRAGMA index_list('test_case_candidate_versions');
PRAGMA index_list('test_case_validation_records');
PRAGMA index_list('test_case_reviewer_records');
PRAGMA index_list('test_case_manual_reviews');
PRAGMA index_list('test_case_reviewer_confirmations');
```

## 6.6 获取记录数

```
SELECT 'projects' AS table_name, COUNT(*) AS row_count FROM projects
UNION ALL
SELECT 'documents', COUNT(*) FROM documents
UNION ALL
SELECT 'requirement_analyses', COUNT(*) FROM requirement_analyses
UNION ALL
SELECT 'requirement_analysis_jobs', COUNT(*) FROM requirement_analysis_jobs
UNION ALL
SELECT 'requirement_analysis_question_resolutions', COUNT(*) FROM requirement_analysis_question_resolutions
UNION ALL
SELECT 'generation_batches', COUNT(*) FROM generation_batches
UNION ALL
SELECT 'test_points', COUNT(*) FROM test_points
UNION ALL
SELECT 'test_point_history', COUNT(*) FROM test_point_history
UNION ALL
SELECT 'test_case_generation_batches', COUNT(*) FROM test_case_generation_batches
UNION ALL
SELECT 'test_case_generation_batch_points', COUNT(*) FROM test_case_generation_batch_points
UNION ALL
SELECT 'test_case_candidates', COUNT(*) FROM test_case_candidates
UNION ALL
SELECT 'test_case_candidate_versions', COUNT(*) FROM test_case_candidate_versions
UNION ALL
SELECT 'test_case_validation_records', COUNT(*) FROM test_case_validation_records
UNION ALL
SELECT 'test_case_reviewer_records', COUNT(*) FROM test_case_reviewer_records
UNION ALL
SELECT 'test_case_manual_reviews', COUNT(*) FROM test_case_manual_reviews
UNION ALL
SELECT 'test_case_reviewer_confirmations', COUNT(*) FROM test_case_reviewer_confirmations;
```

## 6.7 完整性检查

```
PRAGMA integrity_check;
PRAGMA foreign_key_check;
```

检查结果必须留档。

---

# 七、重点数据质量风险

| 风险编号 | 风险 | 影响范围 | 处理方式 |
| --- | --- | --- | --- |
| MIG-001 | 实际表结构与源码不一致 | 全库 | 以实际 PRAGMA 为准 |
| MIG-002 | 旧项目缺少组织归属 | projects 及全部业务表 | 制定组织归属策略 |
| MIG-003 | 文档主体与版本混合 | documents | 按 document\_key 聚合 |
| MIG-004 | 文件路径失效 | documents | 检查真实文件 |
| MIG-005 | 文件哈希与实际内容不符 | documents | 重新计算 SHA256 |
| MIG-006 | JSON 格式错误 | 分析、选点、用例、审核 | 原文保留并标记异常 |
| MIG-007 | 需求分析引用的文档版本缺失 | requirement\_analyses | 建立异常清单 |
| MIG-008 | 测试点历史引用缺失 | test\_point\_history | 检查孤立记录 |
| MIG-009 | 测试点原始内容与历史不一致 | test\_points | 对照 before/after 数据 |
| MIG-010 | 用例当前版本与版本表不一致 | candidates / versions | 逐候选核对 |
| MIG-011 | 校验记录绑定的版本不存在 | validation\_records | 禁止迁移为有效记录 |
| MIG-012 | Reviewer 记录绑定的版本不存在 | reviewer\_records | 禁止迁移为有效记录 |
| MIG-013 | 人工审核人缺失 | manual\_reviews | 保留未知身份 |
| MIG-014 | Reviewer 确认人无法映射 | confirmations | 保留旧标识 |
| MIG-015 | 旧状态与新状态枚举不一致 | 全部状态字段 | 建立明确转换表 |
| MIG-016 | 旧记录时间格式不一致 | 全库 | 解析、规范化并留原值 |
| MIG-017 | 旧批次没有 AI Task 明细 | 两类批次 | 不伪造任务关联 |
| MIG-018 | 旧数据中存在未迁移字段 | 全库 | 逐字段核对映射 |

---

# 八、迁移执行建议

迁移不应一次性把所有数据直接写入新表。

建议分成以下步骤：

1.  只读备份旧 SQLite 文件。
2.  获取实际数据库结构和记录数。
3.  建立旧表字段级数据字典。
4.  建立旧 ID 到新 ID 的映射。
5.  先迁移项目与文档。
6.  再迁移需求分析和确认记录。
7.  再迁移测试点及其历史。
8.  再迁移测试用例批次、候选和版本。
9.  最后迁移校验、AI Review、人工审核和确认记录。
10.  迁移文件对象及附件，并验证 SHA256。
11.  执行新库外键和业务完整性检查。
12.  进行旧库与新库记录数量对账。
13.  抽样核对关键业务链路。
14.  形成迁移验收报告。

建议保留旧 SQLite 数据库作为只读历史备份，直到 V2.0 迁移验收通过。

---

# 九、本阶段结论

本阶段已经从 `release/v1.1.0` 的建表源码核实了旧库 16 张业务表及其主要字段结构，并建立了与 V2.0 目标领域的初步映射关系。

当前可以确认：

*   旧库实际建表定义为 16 张。
*   旧库测试用例领域 8 张表结构已经明确。
*   文档版本、需求分析、测试点历史、测试用例版本及审核关系已经建立初步映射。
*   V2.0 目标表并非旧表简单改名，而是对业务主体、版本、任务、文件和历史进行拆分。

当前仍不能确认：

*   实际数据库是否与源码完全一致。
*   各表真实数据量。
*   真实文件完整性。
*   历史记录与 JSON 数据的质量。
*   所有旧记录是否都能无损映射。

**本阶段状态：旧库源码结构已核实，实际数据库数据盘点待完成，迁移映射待数据验证。**

不进入 DDL 实施，不执行数据迁移，不修改仓库代码。

下一阶段建议：

**第八部分：旧 SQLite 数据库数据质量检查与迁移异常处理规范。**

重点处理 JSON 异常、孤立外键、版本缺失、文件丢失、状态转换、历史记录完整性和 ID 映射冲突，为正式迁移建立可执行的数据验收标准。