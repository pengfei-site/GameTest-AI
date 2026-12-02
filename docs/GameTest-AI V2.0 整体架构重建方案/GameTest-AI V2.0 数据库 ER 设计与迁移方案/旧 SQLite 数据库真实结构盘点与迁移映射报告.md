# 旧 SQLite 数据库真实结构盘点与迁移映射报告
## 旧 SQLite 数据库真实结构盘点与迁移映射报告

**审计对象：** `gametest_ai.db`  
**审计方式：** SQLite 只读连接  
**审计范围：** 表结构、字段、外键、索引、记录数量、部分跨表数据一致性  
**当前阶段：** 旧库结构审计，不执行迁移、不修改数据、不生成 DDL

---

# 一、数据库整体情况

| 指标 | 审计结果 |
| --- | --- |
| 业务表数量 | 16 |
| 业务记录总数 | 3,112 |
| 数据库文件大小 | 约 4.52 MiB |
| SQLite integrity\_check | ok |
| foreign\_key\_check | 0 条违规 |
| 视图 | 0 |
| 触发器 | 0 |

本次实际发现的 16 张表：

1.  `projects`
2.  `documents`
3.  `requirement_analyses`
4.  `requirement_analysis_jobs`
5.  `requirement_analysis_question_resolutions`
6.  `generation_batches`
7.  `test_points`
8.  `test_point_history`
9.  `test_case_generation_batches`
10.  `test_case_generation_batch_points`
11.  `test_case_candidates`
12.  `test_case_candidate_versions`
13.  `test_case_validation_records`
14.  `test_case_reviewer_records`
15.  `test_case_manual_reviews`
16.  `test_case_reviewer_confirmations`

这份数据库实际包含此前设计阶段已知的 8 张测试用例领域表，以及其他 8 张项目、需求、测试点相关表。

**重要结论：旧库确实是 16 张表，不是 15 张，也不是根据此前设计推测出来的表结构。**

# 二、16 张旧表记录数量

| 旧表 | 记录数 | 所属业务 |
| --- | --- | --- |
| projects | 1 | 项目 |
| documents | 7 | 需求文档 |
| requirement\_analyses | 8 | 需求分析 |
| requirement\_analysis\_jobs | 1 | 需求分析任务 |
| requirement\_analysis\_question\_resolutions | 1 | 需求问题确认 |
| generation\_batches | 5 | 测试点生成批次 |
| test\_points | 253 | 测试点 |
| test\_point\_history | 480 | 测试点历史 |
| test\_case\_generation\_batches | 5 | 测试用例生成批次 |
| test\_case\_generation\_batch\_points | 253 | 批次选点 |
| test\_case\_candidates | 494 | 用例候选 |
| test\_case\_candidate\_versions | 494 | 用例版本 |
| test\_case\_validation\_records | 494 | 用例校验 |
| test\_case\_reviewer\_records | 494 | AI Reviewer 审核 |
| test\_case\_manual\_reviews | 73 | 人工审核 |
| test\_case\_reviewer\_confirmations | 49 | Reviewer 确认 |
| **合计** | **3,112** |  |

# 三、旧表字段结构盘点

以下字段名称来自真实 SQLite schema，不是目标库字段设计。

## 3.1 项目与需求领域

### projects

字段：

*   `id` TEXT，主键
*   `name` TEXT，NOT NULL
*   `description` TEXT
*   `status` TEXT，默认 active
*   `created_at` TEXT
*   `updated_at` TEXT
*   `archived_at` TEXT

约束：

*   status：active、archived

记录数：1。

### documents

字段：

*   `id` TEXT，主键
*   `project_id` TEXT，NOT NULL
*   `document_key` TEXT，NOT NULL
*   `document_name` TEXT，NOT NULL
*   `file_type` TEXT，NOT NULL
*   `version` INTEGER，默认 1
*   `file_path` TEXT
*   `parsed_content` TEXT
*   `file_hash` TEXT
*   `page_count` INTEGER
*   `char_count` INTEGER
*   `is_deleted` INTEGER，默认 0
*   `deleted_at` TEXT
*   `created_at` TEXT
*   `is_active` INTEGER，默认 0

约束：

*   project\_id → projects.id
*   UNIQUE(project\_id, document\_key, version)
*   is\_deleted 只能为 0 或 1
*   is\_active 只能为 0 或 1
*   对 is\_active = 1 的记录，存在 project\_id + document\_key 的部分唯一索引

记录数：7。

迁移关注点：

*   旧表将文档元数据、版本信息和文件路径保存在同一张表。
*   V2.0 需要拆分文档主体、文档版本和物理文件。
*   有 3 条记录的 file\_path 为空，不能直接假定对应的原始文件可以迁移。
*   7 条记录均有非空 file\_hash，但仍需验证原始文件是否可访问，以及哈希是否与文件实际内容一致。

### requirement\_analyses

字段：

*   `id` TEXT，主键
*   `project_id` TEXT，NOT NULL
*   `document_id` TEXT，NOT NULL
*   `module` TEXT，NOT NULL
*   `summary` TEXT
*   `analysis_json` TEXT，NOT NULL
*   `created_at` TEXT
*   `is_active` INTEGER，默认 0

约束：

*   project\_id → projects.id
*   document\_id → documents.id
*   is\_active 只能为 0 或 1

记录数：8。

迁移关注点：

*   当前分析记录直接关联 document\_id，没有独立的 requirement\_document\_version\_id。
*   V2.0 的需求分析必须绑定具体需求文档版本。
*   旧数据可以根据 document\_id 和 version 字段尝试重建关联，但必须验证旧系统中分析实际使用的文档版本。
*   不应直接将所有分析绑定到当前最新文档版本。

### requirement\_analysis\_jobs

字段：

*   `id` TEXT，主键
*   `project_id` TEXT，NOT NULL
*   `document_id` TEXT，NOT NULL
*   `status` TEXT，默认 running
*   `error_message` TEXT，默认空字符串
*   `created_at` TEXT
*   `updated_at` TEXT
*   `completed_at` TEXT

约束：

*   project\_id → projects.id
*   document\_id → documents.id
*   status：pending、running、completed、failed
*   pending 或 running 状态下，同一个 document\_id 只能有一条活动任务

记录数：1。

迁移关注点：

*   这是旧库中明确存在的需求分析任务记录。
*   可以作为 V2.0 `ai_tasks` 的候选迁移来源。
*   旧表没有 attempt 次数、provider、model、token、调用耗时等信息。
*   不得凭空创建历史 Attempt、模型调用或 Usage 记录。

### requirement\_analysis\_question\_resolutions

字段：

*   `id` TEXT，主键
*   `analysis_id` TEXT，NOT NULL
*   `question_id` TEXT，NOT NULL
*   `status` TEXT，默认 pending
*   `resolution` TEXT，默认空字符串
*   `comment` TEXT，默认空字符串
*   `created_at` TEXT
*   `updated_at` TEXT

约束：

*   analysis\_id → requirement\_analyses.id
*   UNIQUE(analysis\_id, question\_id)
*   status：pending、confirmed、modified

记录数：1。

迁移目标：`requirement_question_resolutions`。

---

## 3.2 测试点领域

### generation\_batches

字段：

*   `id` TEXT，主键
*   `project_id` TEXT，NOT NULL
*   `requirement_analysis_id` TEXT，NOT NULL
*   `validation_report_json` TEXT
*   `review_report_json` TEXT
*   `final_status` TEXT，NOT NULL
*   `generated_at` TEXT
*   `created_at` TEXT
*   `batch_status` TEXT，默认 obsolete

约束：

*   project\_id → projects.id
*   requirement\_analysis\_id → requirement\_analyses.id
*   final\_status：ready\_for\_manual\_review、needs\_manual\_review、review\_failed、validation\_failed
*   batch\_status：effective、obsolete

记录数：5。

迁移目标：`test_point_batches`。

注意：

*   这是测试点业务批次，不是 V2.0 的 AI Task。
*   不能把业务批次直接转换成 AI Task Attempt。
*   批次与 AI Task 的关联应遵守已确认的一对多业务规则。

### test\_points

字段：

*   `id` TEXT，主键
*   `batch_id` TEXT，NOT NULL
*   `point_id` TEXT，NOT NULL
*   `original_content` TEXT，NOT NULL
*   `current_content` TEXT，NOT NULL
*   `ai_review_status` TEXT，默认 not\_reviewed
*   `manual_review_status` TEXT，默认 pending
*   `manual_comment` TEXT
*   `reviewed_at` TEXT
*   `is_deleted` INTEGER，默认 0
*   `deleted_at` TEXT
*   `created_at` TEXT
*   `updated_at` TEXT

约束：

*   batch\_id → generation\_batches.id
*   UNIQUE(batch\_id, point\_id)
*   AI 状态：not\_reviewed、approved、needs\_review
*   人工状态：pending、approved、rejected
*   is\_deleted 只能为 0 或 1

记录数：253。

迁移目标：

*   `test_points`
*   `test_point_histories`

迁移关注点：

*   旧表主体同时保存 original\_content 和 current\_content。
*   V2.0 需要将当前主体与不可覆盖的历史版本分离。
*   需要检查历史记录是否足以重建初始版本和后续修改版本。
*   不应因为存在 original\_content，就直接推断它是所有历史操作的完整快照。

### test\_point\_history

字段：

*   `id` TEXT，主键
*   `test_point_id` TEXT，NOT NULL
*   `batch_id` TEXT，NOT NULL
*   `action_type` TEXT，NOT NULL
*   `before_data` TEXT
*   `after_data` TEXT
*   `comment` TEXT
*   `created_at` TEXT

约束：

*   test\_point\_id → test\_points.id
*   batch\_id → generation\_batches.id
*   action\_type：created、edited、approved、rejected、deleted、restored、batch\_approved、batch\_rejected

记录数：480。

迁移目标：`test_point_histories`。

注意：

*   旧表历史记录同时关联测试点和批次。
*   V2.0 历史版本需要明确 version\_no、内容快照及版本归属。
*   旧历史记录中的 action\_type 不能直接等同于 V2.0 的版本创建原因，需定义映射规则。

---

## 3.3 测试用例领域

### test\_case\_generation\_batches

字段：

*   `id` TEXT，主键
*   `project_id` TEXT，NOT NULL
*   `requirement_analysis_id` TEXT，NOT NULL
*   `module` TEXT，NOT NULL
*   `status` TEXT，默认 pending
*   `generation_config_json` TEXT
*   `total_points` INTEGER，默认 0
*   `total_candidates` INTEGER，默认 0
*   `error_message` TEXT
*   `started_at` TEXT
*   `completed_at` TEXT
*   `created_at` TEXT

约束：

*   project\_id → projects.id
*   requirement\_analysis\_id → requirement\_analyses.id
*   status：pending、running、completed、failed
*   total\_points、total\_candidates 不允许小于 0

记录数：5。

迁移目标：`test_case_generation_batches`。

### test\_case\_generation\_batch\_points

字段：

*   `id` TEXT，主键
*   `batch_id` TEXT，NOT NULL
*   `test_point_id` TEXT，NOT NULL
*   `point_id` TEXT，NOT NULL
*   `point_content_json` TEXT，NOT NULL
*   `created_at` TEXT
*   `collection_validation_report_json` TEXT

约束：

*   batch\_id → test\_case\_generation\_batches.id
*   test\_point\_id → test\_points.id
*   UNIQUE(batch\_id, test\_point\_id)
*   UNIQUE(batch\_id, id)

记录数：253。

迁移目标：`test_case_batch_points`。

迁移关注点：

*   point\_content\_json 是批次选点时保存的内容快照。
*   这是有价值的历史数据，不能只保留当前 test\_points.current\_content。
*   旧表关联 test\_point\_id，但没有直接关联 test\_point\_history\_id。
*   需要验证是否能够通过历史内容匹配确定具体历史版本；无法确定时应保留原始快照，不伪造 history ID。

### test\_case\_candidates

字段：

*   `id` TEXT，主键
*   `batch_id` TEXT，NOT NULL
*   `batch_point_id` TEXT，NOT NULL
*   `candidate_no` INTEGER，NOT NULL
*   `current_content_json` TEXT，NOT NULL
*   `current_version` INTEGER，默认 1
*   `manual_review_status` TEXT，默认 pending
*   `created_at` TEXT
*   `updated_at` TEXT

约束：

*   (batch\_id, batch\_point\_id) → test\_case\_generation\_batch\_points(batch\_id, id)
*   UNIQUE(batch\_id, batch\_point\_id, candidate\_no)
*   UNIQUE(id, batch\_id)
*   candidate\_no、current\_version 不小于 1
*   manual\_review\_status：pending、approved、rejected

记录数：494。

迁移目标：`test_case_candidates`。

迁移关注点：

*   旧表同时保存当前内容和当前版本号。
*   V2.0 使用 current\_version\_id 指向具体版本记录。
*   可以根据 candidate\_id + version\_no 建立旧版本映射。
*   迁移时必须验证 current\_content\_json 与对应版本 content\_json 一致。

### test\_case\_candidate\_versions

字段：

*   `id` TEXT，主键
*   `candidate_id` TEXT，NOT NULL
*   `version_no` INTEGER，NOT NULL
*   `content_json` TEXT，NOT NULL
*   `change_type` TEXT，NOT NULL
*   `change_note` TEXT
*   `created_at` TEXT

约束：

*   candidate\_id → test\_case\_candidates.id
*   UNIQUE(candidate\_id, version\_no)
*   UNIQUE(candidate\_id, id)
*   version\_no 不小于 1
*   change\_type：ai\_generated、manual\_edit

记录数：494。

迁移目标：`test_case_versions`。

### test\_case\_validation\_records

字段：

*   `id` TEXT，主键
*   `candidate_id` TEXT，NOT NULL
*   `candidate_version_id` TEXT，NOT NULL
*   `passed` INTEGER，NOT NULL
*   `error_count` INTEGER，默认 0
*   `warning_count` INTEGER，默认 0
*   `report_json` TEXT，NOT NULL
*   `created_at` TEXT

约束：

*   (candidate\_id, candidate\_version\_id) → test\_case\_candidate\_versions(candidate\_id, id)
*   passed 只能为 0 或 1
*   error\_count、warning\_count 不小于 0

记录数：494。

迁移目标：`test_case_validations`。

### test\_case\_reviewer\_records

字段：

*   `id` TEXT，主键
*   `candidate_id` TEXT，NOT NULL
*   `candidate_version_id` TEXT，NOT NULL
*   `overall_status` TEXT，NOT NULL
*   `summary` TEXT
*   `report_json` TEXT，NOT NULL
*   `model_name` TEXT
*   `created_at` TEXT

约束：

*   (candidate\_id, candidate\_version\_id) → test\_case\_candidate\_versions(candidate\_id, id)
*   overall\_status：passed、needs\_review、failed

记录数：494。

迁移目标：`test_case_review_records`。

### test\_case\_manual\_reviews

字段：

*   `id` TEXT，主键
*   `candidate_id` TEXT，NOT NULL
*   `candidate_version_id` TEXT，NOT NULL
*   `action_type` TEXT，NOT NULL
*   `comment` TEXT
*   `created_at` TEXT

约束：

*   (candidate\_id, candidate\_version\_id) → test\_case\_candidate\_versions(candidate\_id, id)
*   action\_type：approved、rejected、modified
*   rejected 时 comment 必须有内容

记录数：73。

迁移目标：`test_case_manual_reviews`。

### test\_case\_reviewer\_confirmations

字段：

*   `id` TEXT，主键
*   `reviewer_record_id` TEXT，NOT NULL
*   `candidate_id` TEXT，NOT NULL
*   `candidate_version_id` TEXT，NOT NULL
*   `confirmation_status` TEXT，NOT NULL
*   `confirmation_comment` TEXT
*   `confirmed_by` TEXT，NOT NULL
*   `confirmed_at` TEXT
*   `created_at` TEXT

约束：

*   candidate/version 关联具体用例版本
*   reviewer\_record\_id 关联具体 Reviewer 记录
*   confirmation\_status：confirmed\_passed、confirmed\_issues、recheck\_required

记录数：49。

迁移目标：`test_case_review_confirmations`。

---

# 四、旧库到 V2.0 的迁移映射矩阵

| 旧表 | V2.0 目标表 | 映射判断 |
| --- | --- | --- |
| projects | projects | 直接迁移并补充组织归属 |
| documents | requirement\_documents | 拆分文档主体与版本 |
| documents | requirement\_document\_versions | 根据旧版本字段重建 |
| documents | stored\_files | 需要文件元数据迁移 |
| documents | file\_storage\_objects | 需要验证实际文件 |
| documents | file\_attachments | 需要建立业务附件关系 |
| requirement\_analyses | requirement\_analyses | 直接迁移并补充版本关联 |
| requirement\_analysis\_jobs | ai\_tasks | 候选映射，需补充任务类型及输入快照规则 |
| requirement\_analysis\_question\_resolutions | requirement\_question\_resolutions | 直接迁移并转换字段 |
| generation\_batches | test\_point\_batches | 直接迁移并转换状态 |
| test\_points | test\_points | 拆分当前主体与历史版本 |
| test\_point\_history | test\_point\_histories | 迁移历史事件及内容快照 |
| test\_case\_generation\_batches | test\_case\_generation\_batches | 直接迁移 |
| test\_case\_generation\_batch\_points | test\_case\_batch\_points | 直接迁移并保留内容快照 |
| test\_case\_candidates | test\_case\_candidates | 迁移主体及当前版本引用 |
| test\_case\_candidate\_versions | test\_case\_versions | 直接迁移 |
| test\_case\_validation\_records | test\_case\_validations | 直接迁移 |
| test\_case\_reviewer\_records | test\_case\_review\_records | 直接迁移 |
| test\_case\_manual\_reviews | test\_case\_manual\_reviews | 直接迁移 |
| test\_case\_reviewer\_confirmations | test\_case\_review\_confirmations | 直接迁移 |

说明：

1.  一张旧表可以拆分迁移到多张新表。
2.  多张旧表可以汇入同一目标领域。
3.  不允许仅因字段名称相似就认定语义相同。
4.  需要为旧 ID 建立迁移映射表，不能在业务表中随意覆盖旧 ID。
5.  所有无法确认的关系应保留原始数据并标记待处理，不得伪造外键关系。

# 五、V2.0 新增领域：旧库不存在直接来源

以下目标领域在本次 16 张旧表中没有独立的对应业务表：

## 5.1 身份与组织

*   users
*   organizations
*   roles
*   permissions
*   memberships
*   role\_permissions
*   user\_sessions
*   email\_verification\_tokens
*   password\_reset\_tokens
*   organization\_invitations

旧库没有完整用户、组织和角色关系，不能凭空补造历史用户身份。

## 5.2 AI 任务基础设施

*   ai\_providers
*   ai\_model\_configs
*   ai\_task\_attempts
*   ai\_task\_events
*   ai\_usage\_records

旧库没有可靠的模型调用级历史信息。不能通过历史业务批次推断真实 Token、费用、模型调用次数或 Attempt 次数。

## 5.3 测试点新增关联

*   test\_point\_sources
*   test\_point\_batch\_tasks

旧库可以通过 generation\_batches.requirement\_analysis\_id 获取批次级分析来源，但不能在没有验证的情况下把批次级关系当成每个测试点的完整来源历史。

## 5.4 测试用例新增关联

*   test\_case\_generation\_batch\_tasks

旧库没有明确的业务批次与多个 AI Task 的关联数据。历史批次不应自动生成虚构 Task 关联。

## 5.5 文件存储

*   file\_storage\_configs

旧库没有独立存储配置表，需要作为 V2.0 新领域建立。

## 5.6 Prompt 管理

*   ai\_prompt\_templates
*   ai\_prompt\_versions
*   ai\_prompt\_variables
*   ai\_prompt\_execution\_snapshots

旧库没有独立 Prompt 管理表。需要从旧代码、配置文件及实际调用逻辑提取历史 Prompt 信息，不能从分析结果反推 Prompt 原文。

## 5.7 审计和系统配置

*   audit\_logs
*   organization\_settings
*   user\_preferences
*   system\_settings

旧库没有可直接迁移的完整审计及系统配置历史。

---

# 六、数据一致性检查

本次已执行的检查结果：

| 检查项 | 结果 |
| --- | --- |
| SQLite integrity\_check | ok |
| 外键违规 | 0 |
| 需求分析与文档项目归属不一致 | 0 |
| 测试点批次与需求分析项目不一致 | 0 |
| 用例批次与需求分析项目不一致 | 0 |
| 用例批次选点与测试点项目不一致 | 0 |
| 候选与选点批次不一致 | 0 |
| 测试点历史与所属批次不一致 | 0 |
| 候选当前版本找不到对应版本记录 | 0 |
| 候选当前内容与对应版本内容不一致 | 0 |

上述结果说明：当前检查范围内，旧库的主要外键及跨表归属关系正常。

但这不代表迁移已经可以直接执行。仍需检查业务语义、文件物理可用性、版本快照准确性和旧代码中的隐含规则。

# 七、当前数据状态分布

## 7.1 文档与需求分析

*   documents：7 条
*   活跃文档：2 条
*   requirement\_analyses：8 条
*   活跃分析：5 条
*   requirement\_analysis\_jobs：1 条，状态 completed

## 7.2 测试点

*   test\_points：253 条
*   AI 审核 approved：228 条
*   AI 审核 needs\_review：25 条
*   人工审核 approved：253 条
*   已删除测试点：0 条
*   test\_point\_history：480 条

## 7.3 测试用例

*   用例候选：494 条
*   用例版本：494 条
*   版本号均为 1
*   校验记录：494 条，全部 passed
*   Reviewer 记录：494 条
    *   passed：187
    *   needs\_review：306
    *   failed：1
*   人工审核：73 条，全部为 approved
*   Reviewer 确认：49 条，全部为 confirmed\_passed

## 7.4 批次状态

*   generation\_batches：5 条，全部 obsolete
*   test\_case\_generation\_batches：5 条
    *   completed：4
    *   failed：1

注意：这些是旧库当前实际状态，不应直接套用到 V2.0 新状态机。尤其是旧批次 obsolete 与新批次状态的语义需要单独制定映射。

# 八、迁移前需要解决的问题

## P0：迁移前必须确认

1.  3 条 documents.file\_path 为空的记录如何处理。
2.  旧文件的实际物理存储位置是否仍然可访问。
3.  requirement\_analyses 具体对应哪个 requirement\_document\_version。
4.  test\_point\_history 中的历史记录如何重建为 V2.0 的历史版本。
5.  test\_case\_generation\_batch\_points 的 point\_content\_json 是否能够准确映射到某个 test\_point\_history\_id。
6.  旧库没有用户身份信息时，历史人工审核和确认记录如何保留原始操作者信息。
7.  旧库缺少 Provider、Model、Token 和费用信息时，如何保留历史 AI 审核结果但不伪造调用数据。

## P1：迁移规则需要确定

1.  generation\_batches.final\_status 与 batch\_status 的目标状态映射。
2.  test\_case\_generation\_batches.status 的目标状态映射。
3.  旧文档 is\_active 和 requirement\_analyses.is\_active 如何映射到当前版本关系。
4.  旧测试点 original\_content、current\_content 与 history 的关系。
5.  旧 reviewer\_records 中 model\_name 的迁移方式。
6.  旧 confirmed\_by 的字符串如何迁移到新用户身份体系。
7.  历史 ID 保留策略与新 UUID 生成策略。

## P2：需要从旧代码补充的信息

1.  旧 Prompt 原文和 Prompt 拼接方式。
2.  需求分析实际输入结构。
3.  测试点生成的输入和输出 Schema。
4.  测试用例生成的输入和输出 Schema。
5.  Reviewer 的 Prompt、模型参数及报告格式。
6.  旧任务的重试机制和错误处理机制。
7.  旧文件上传、解析、存储及删除流程。

# 九、下一阶段实施顺序

建议按以下顺序继续：

1.  **旧库数据迁移映射细化**：为 16 张旧表建立字段级映射、默认值、转换函数及异常处理规则。
2.  **历史版本重建规则**：重点解决需求文档版本、测试点历史、用例版本的对应关系。
3.  **用户与组织迁移策略**：定义旧数据没有用户身份时的归属方式。
4.  **文件迁移策略**：确认物理文件、SHA256 校验和对象存储迁移。
5.  **旧代码业务逻辑审计**：提取 Prompt、状态流转、任务重试及隐含业务规则。
6.  **迁移验收规范**：定义迁移前后记录数、内容哈希、关联完整性和业务抽样验收。
7.  完成以上设计并冻结决策后，才进入 Alembic DDL 实施阶段。

---

# 十、审计结论

本次已经完成旧 SQLite 数据库的真实表结构盘点。

确认：

*   旧库共有 16 张业务表。
*   旧库共有 3,112 条业务记录。
*   SQLite 完整性检查通过。
*   当前检查范围内没有外键违规及跨表归属不一致。
*   测试用例领域的数据关系相对完整，能够建立较清晰的迁移映射。
*   需求文档、文件存储、AI 任务及用户身份领域需要额外迁移策略。
*   旧库不能直接平移到 V2.0 的 48 张目标表。

**当前结论：旧库结构审计第一轮通过，可以进入字段级迁移映射设计；尚不具备直接执行生产迁移的条件。**

本报告仅记录真实审计结果和设计判断，不代表已经执行任何数据库修改、DDL 或迁移操作。

---

# 十一、P0-01 架构修复补充：需求分析 Job 独立迁移

基于后续确认的 P0-01，V2.0 将旧 `requirement_analysis_jobs` 迁移为独立业务 Job，不再把它转换成 AI Task。

- 旧 1 条 Job 迁移为 1 条 `requirement_analysis_jobs`。
- V2.0 一个 Job 可关联多个 AI Task，使用 `ai_tasks.requirement_analysis_job_id` 专用复合外键；一个 Task 最多归属一个 Job。
- AI Task 下可有多个 Attempt；旧库没有独立 AI Task / Attempt 的可靠明细，不补造记录。
- 旧 8 条分析全部保留；只有能通过来源文档版本和执行时间等证据唯一确认时才关联 Job。无法证明的历史分析以 `job_id=NULL`、`is_legacy_import=TRUE` 迁移并登记异常。
- 旧 Job 的触发用户未知，迁移时使用 `trigger_source='legacy_import'`、`requested_by=NULL`。
- 目标数据库表数量从旧 47 张基线调整为 48 张；Requirement Analysis Job 归入 0002，AI Task 在 0003 增加 Job 外键。

本补充更新目标架构与迁移规则，不改变本报告对旧 SQLite 实际结构和记录数量的历史审计结论。
