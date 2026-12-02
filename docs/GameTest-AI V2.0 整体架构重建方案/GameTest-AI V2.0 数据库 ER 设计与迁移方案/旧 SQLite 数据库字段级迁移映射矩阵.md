# 旧 SQLite 数据库字段级迁移映射矩阵
## 旧 SQLite 数据库字段级迁移映射矩阵

**审计来源：** `gametest_ai.db`  
**旧库表数量：** 16 张  
**旧库记录数量：** 3,112 条  
**目标数据库：** PostgreSQL  
**目标架构：** V2.0，48 张目标表  
**当前状态：** 字段映射设计稿，待业务规则确认

---

# 一、迁移映射原则

## 1.1 字段映射分类

| 分类 | 说明 | 处理方式 |
| --- | --- | --- |
| DIRECT | 旧字段语义与新字段一致 | 直接迁移 |
| TRANSFORM | 字段需要转换或拆分 | 使用明确转换规则 |
| DERIVED | 从多个字段或业务关系计算 | 通过迁移脚本生成 |
| NEW | 新架构新增字段 | 使用明确默认值或初始化规则 |
| UNKNOWN | 旧库无法提供可靠数据 | NULL、保留原始值或标记未知 |
| REVIEW | 需要业务确认 | 暂不冻结迁移规则 |

## 1.2 迁移基本要求

1.  旧库原始 ID 必须保留映射关系。
2.  不能因为新库使用 UUID，就直接丢弃旧 ID。
3.  不能把旧库缺失的用户、AI Task、Attempt、Provider、Model 信息伪造成历史数据。
4.  所有 JSON 内容应先验证格式，再迁移到 PostgreSQL JSONB。
5.  历史快照必须保留原始内容。
6.  所有时间字段必须保留原始时间信息，并确认时区后再转换。
7.  所有状态转换必须使用明确的映射表，不允许隐式替换。
8.  迁移脚本必须支持重复执行和异常恢复。

---

# 二、统一迁移映射辅助表

建议在迁移期间使用独立映射表，避免旧 ID 与新 UUID 混淆。

## 2.1 migration\_id\_maps

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | UUID | 映射记录 ID |
| source\_system | VARCHAR | 来源系统标识 |
| source\_table | VARCHAR | 旧表名称 |
| source\_id | TEXT | 旧记录 ID |
| target\_table | VARCHAR | 新表名称 |
| target\_id | UUID | 新记录 ID |
| migration\_version | VARCHAR | 迁移版本 |
| migrated\_at | TIMESTAMPTZ | 迁移时间 |

约束：

*   UNIQUE(source\_system, source\_table, source\_id)
*   UNIQUE(target\_table, target\_id)
*   source\_id 必须保留旧值，不得重新格式化。
*   目标记录不存在时不得提前写入成功映射。

该表属于迁移辅助结构，不计入正式 48 张业务表。

---

# 三、项目与需求领域字段映射

## 3.1 projects → projects

旧表记录数：1

| 旧字段 | V2.0 字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 保留旧 ID 映射，新库生成 UUID |
| name | name | DIRECT | 项目名称 |
| description | description | DIRECT | 项目描述，保留空值语义 |
| status | status | TRANSFORM | active / archived 映射到新项目状态 |
| created\_at | created\_at | TRANSFORM | SQLite 时间字符串转换为 TIMESTAMPTZ，时区待确认 |
| updated\_at | updated\_at | TRANSFORM | 同上 |
| archived\_at | archived\_at | TRANSFORM | 保留归档时间，允许 NULL |

新增字段：

| 新字段 | 处理方式 |
| --- | --- |
| organization\_id | NEW / REVIEW |
| created\_by | UNKNOWN |
| updated\_by | UNKNOWN |

注意：

*   旧项目没有 organization\_id。
*   需要确定旧项目归属到哪个初始化组织。
*   不得根据项目名称推断组织归属。
*   created\_by、updated\_by 不得虚构用户。

## 3.2 documents → requirement\_documents

旧表记录数：7

旧表同时包含文档主体、文档版本和文件路径，需要拆分。

### A. 文档主体映射

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | 文档主体 ID 映射 | DERIVED | 一个旧文档版本记录对应一个文档主体或同 key 的版本组 |
| project\_id | project\_id | TRANSFORM | 使用 projects ID 映射 |
| document\_key | document\_key | DIRECT | 业务文档标识 |
| document\_name | document\_name | DIRECT | 文档名称 |
| is\_deleted | is\_deleted | TRANSFORM | 0/1 转换为布尔值 |
| deleted\_at | deleted\_at | TRANSFORM | 时间转换 |
| created\_at | created\_at | TRANSFORM | 时间转换 |
| is\_active | current\_version\_id | DERIVED | 通过同一 project\_id + document\_key 的有效版本确定 |

### B. requirement\_document\_versions 映射

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | 旧版本 ID 映射 | DIRECT | 保留旧版本记录映射 |
| document\_key | document\_key | DERIVED | 从主体关联获得 |
| document\_name | document\_name\_snapshot | DIRECT | 保留版本名称快照 |
| file\_type | file\_type | DIRECT | 文件类型 |
| version | version\_no | DIRECT | 原版本号 |
| parsed\_content | parsed\_content | DIRECT | 原始解析文本 |
| file\_hash | file\_hash | DIRECT | 原哈希 |
| page\_count | page\_count | DIRECT | 当前全为 NULL，迁移后仍为 NULL |
| char\_count | char\_count | DIRECT | 字符数量 |
| created\_at | created\_at | TRANSFORM | 时间转换 |

### C. 文件存储映射

| 旧字段 | 新表 | 新字段 | 迁移方式 |
| --- | --- | --- | --- |
| id | stored\_files | id | DERIVED |
| file\_path | file\_storage\_objects | object\_key | TRANSFORM |
| file\_type | stored\_files | mime\_type / file\_extension | REVIEW |
| file\_hash | stored\_files | sha256 | DIRECT + VERIFY |
| char\_count | requirement\_document\_versions | char\_count | DIRECT |
| page\_count | requirement\_document\_versions | page\_count | DIRECT |

注意：

*   7 条 documents 记录中，3 条 file\_path 为空。
*   7 条记录均有 file\_hash。
*   file\_hash 不能代替真实文件存在性验证。
*   file\_path 需要相对于旧系统存储根目录解析。
*   不得将旧路径直接当作新对象存储 Key。
*   文件不存在时，不能将存储状态标记为 available。

## 3.3 requirement\_analyses → requirement\_analyses

旧表记录数：8

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧 ID 映射到 UUID |
| project\_id | project\_id | TRANSFORM | 项目关联映射 |
| document\_id | document\_version\_id | REVIEW | 必须确定实际分析对应的文档版本 |
| module | module | DIRECT | 分析模块 |
| summary | summary | DIRECT | 摘要 |
| analysis\_json | analysis\_result | TRANSFORM | JSON 校验后转 JSONB |
| created\_at | created\_at | TRANSFORM | 时间转换 |
| is\_active | status / active 标识 | REVIEW | 需要确认新分析状态模型 |

新增字段：

|  |  |  |
| --- | --- | --- |
| 新字段 | 处理方式 |  |
| organization\_id | DERIVED | 从 project 关联获得 |
| ai\_task\_id | UNKNOWN | 旧库无法可靠恢复 |
| source\_document\_version\_id | REVIEW | 需要核对文档版本 |
| created\_by | UNKNOWN | 不伪造用户 |

特别说明：

旧库 analysis\_json 中包含 module、summary、business\_rules 等信息。

迁移时应保留整个 JSON 结构，不应只抽取部分业务规则而丢弃原始内容。

## 3.4 requirement\_analysis\_jobs → requirement\_analysis\_jobs

旧表记录数：1

旧业务 Job 迁移为 V2.0 独立业务 Job，不得映射成 AI Task。

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 通过迁移 ID Map 保留旧 Job 与新 UUID 的映射 |
| project\_id | project\_id | TRANSFORM | 通过项目 ID Map 转换 |
| document\_id | document\_id + document\_version\_id | TRANSFORM / REVIEW | 必须通过旧文档版本映射同时解析文档主体与具体版本；无法唯一解析时停止该记录并报告 |
| status | status | TRANSFORM | pending→pending、running→running、completed→succeeded、failed→failed；未知状态保留原值并人工核对 |
| error\_message | error\_message | DIRECT | 保留原错误信息，不将空字符串伪装成新的错误 |
| created\_at | created\_at | TRANSFORM | 保留原时间并统一时区 |
| updated\_at | updated\_at | TRANSFORM | 保留原时间并统一时区 |
| completed\_at | completed\_at / failed\_at | TRANSFORM / REVIEW | completed 状态映射为 completed_at；failed 状态只有在旧服务语义可证明时才映射 failed_at，否则原值保留在迁移元数据 |

新增字段：

| 新字段 | 处理方式 | 说明 |
| --- | --- | --- |
| organization\_id | DERIVED | 从所属项目映射得到 |
| trigger\_source | NEW | 固定为 `legacy_import`，旧表没有可靠触发来源信息 |
| trigger\_metadata | NEW | 保存来源表、来源 ID、原始状态等迁移上下文，不放密钥 |
| requested\_by | UNKNOWN | 保持 NULL；旧表没有可靠发起用户字段，不得伪造 |
| failed\_at | REVIEW | 只有旧 completed_at 的失败时间语义可以证明时才填写 |

迁移要求：

1. 旧 Job 的唯一记录迁移为一条 `requirement_analysis_jobs`，保留原 ID 映射、项目、文档版本、状态及时间信息。
2. 旧库没有独立 AI Task、Attempt、Event 或 Usage 明细，因此该 Job 不创建任何 AI Task 或 Attempt；相关目标记录数为 0。
3. 旧库 8 条 `requirement_analyses` 全部保留。只有在文档版本和执行时间等证据能够唯一确认时，才将分析记录的 `job_id` 指向该 Job。
4. 无法证明 Job 与某条历史分析关联时，分析记录设置 `job_id = NULL`、`is_legacy_import = TRUE`，并写入迁移异常说明；不得把全部历史分析强行关联到唯一旧 Job。
5. 新建分析不适用 legacy 例外，必须绑定一个新 Job。

### 当前有效分析指针迁移（P0-02）

- 旧 `requirement_analyses.is_active` 不作为 V2.0 `requirement_documents.current_analysis_id` 的直接来源；旧审计已发现该字段与 Repository 计算结果存在不一致。
- 不得使用 `created_at` 或 SQLite `rowid` 直接冒充成功完成顺序；除非旧服务证据能证明该字段就是最终分析成功完成时间。
- 只有当某条历史分析的成功状态、所属文档主体及完成时间均有唯一、可靠证据时，才可为其分配该文档的 legacy `completion_sequence`，并据此设置 `current_analysis_id`。
- 如果无法可靠证明同一文档下哪条分析最后成功完成，则保留全部分析记录，将 `current_analysis_id` 置空、`analysis_completion_sequence` 设为 0、历史 `completion_sequence` 保持 NULL，并写入迁移核对记录；不得猜测当前有效分析。
- 若某条 legacy 分析被可靠选为当前有效分析，其 `completion_sequence` 和文档计数器必须同步写入；后续 V2.0 成功分析从该计数器继续递增。


## 3.5 requirement\_analysis\_question\_resolutions → requirement\_question\_resolutions

旧表记录数：1

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧记录 ID 映射 |
| analysis\_id | requirement\_analysis\_id | TRANSFORM | 映射到对应新 Analysis |
| question\_id | question\_key | DIRECT / TRANSFORM | 原 ID 可在 Analysis 范围内唯一识别时保留为字符串；缺失或冲突时生成 UUID 并记录映射 |
| question\_text / question\_content | question\_content | DIRECT / TRANSFORM | 保存问题内容快照 |
| category | question\_category | DIRECT | 问题类别 |
| status | resolution\_status | DIRECT / REVIEW | 映射到 pending / confirmed / rejected / deferred / needs_more_information；未知值进入人工核对 |
| resolution | resolution\_content | DIRECT | 用户处理内容 |
| comment | resolution\_note | DIRECT | 补充说明 |
| resolved\_at / updated\_at | resolved\_at | TRANSFORM / REVIEW | 仅在时间语义可靠时映射 |
| created\_at | created\_at | TRANSFORM | 时间转换 |

新增字段：

*   organization\_id、project\_id：从对应 Analysis 获取，必须与 Analysis 所属范围一致。
*   revision\_number：旧数据没有修订历史时设为 1；存在多条历史时仅按可靠顺序分配递增序号。
*   resolved\_by：UNKNOWN 时保持 NULL，不得根据当前登录用户补写。
*   question\_key：迁移时同步写入对应 Analysis 的 `analysis_result.open_questions[]`；没有可靠旧 question_id 时生成 UUID，并记录旧 ID 到新 key 的映射。

迁移规则：

1. 旧问题记录必须绑定到明确的 `requirement_analysis_id`；无法唯一定位 Analysis 时进入迁移异常，不得猜测。
2. 每个 Analysis 的 `open_questions[]` 都必须生成或恢复稳定 `question_key`；已有确认记录与 JSON 问题必须一一匹配。
3. 对没有旧确认记录的 open_question，仍需创建 revision 1、状态 pending 的初始问题记录，避免问题未入表导致生成门禁误放行。
4. 旧问题确认历史全部保留；旧记录不完整时不得补造确认人或确认时间。
5. 迁移完成后，Analysis JSON 中 question_key 集合与问题记录集合必须完全一致；不一致时该 Analysis 不得进入可生成状态。

---

# 四、测试点领域字段映射

## 4.1 generation\_batches → test\_point\_batches

旧表记录数：5

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧 ID 映射 |
| project\_id | project\_id | TRANSFORM | 项目关联 |
| requirement\_analysis\_id | requirement\_analysis\_id | TRANSFORM | 分析关联 |
| validation\_report\_json | validation\_report | TRANSFORM | JSON 校验转 JSONB |
| review\_report\_json | review\_report | TRANSFORM | JSON 校验转 JSONB |
| final\_status | final\_status | REVIEW | 需制定状态映射 |
| generated\_at | generated\_at | TRANSFORM | 时间转换 |
| created\_at | created\_at | TRANSFORM | 时间转换 |
| batch\_status | status | DIRECT | 旧值 obsolete 显式映射为新值 obsolete，保留原始语义 |

新增字段：

*   organization\_id：从 project 关联获得。
*   created\_by：UNKNOWN。
*   task\_count：NEW / 事务维护。
*   当前批次状态与 AI Task 状态必须分离。

旧数据中：

*   final\_status 全部为 needs\_manual\_review。
*   batch\_status 全部为 obsolete。

旧库 5 个批次的 `batch_status` 均为 `obsolete`，统一映射为 V2.0 `test_point_batches.status='obsolete'`。不得映射为 archived、cancelled 或 failed。

迁移后必须保留批次、关联测试点、历史版本、Task 关联和审计记录；这些记录允许历史查看与追溯，但后端必须拒绝将 `obsolete` 批次作为新任务输入来源，返回 `SOURCE_BATCH_OBSOLETE`。

## 4.2 test\_points → test\_points

旧表记录数：253

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧 ID 映射 |
| batch\_id | source\_batch\_id / batch\_id | REVIEW | 新主体不应被单一批次关系限制 |
| point\_id | point\_key | DIRECT | 测试点业务编号 |
| original\_content | 初始历史版本 content\_snapshot | DERIVED | 解析 JSON 后保留原始快照 |
| current\_content | current\_history\_id 对应版本内容 | DERIVED | 与历史记录进行核对 |
| ai\_review\_status | ai\_review\_status | DIRECT / REVIEW | 统一状态字典 |
| manual\_review\_status | manual\_review\_status | DIRECT / REVIEW | 统一状态字典 |
| manual\_comment | manual\_comment | DIRECT | 保留人工意见 |
| reviewed\_at | reviewed\_at | TRANSFORM | 时间转换 |
| is\_deleted | is\_deleted | TRANSFORM | 0/1 转布尔 |
| deleted\_at | deleted\_at | TRANSFORM | 时间转换 |
| created\_at | created\_at | TRANSFORM | 时间转换 |
| updated\_at | updated\_at | TRANSFORM | 时间转换 |

新增字段：

*   organization\_id：从 project 关联获得。
*   project\_id：通过旧 batch → project 关系推导。
*   current\_history\_id：通过历史版本重建。
*   created\_by：UNKNOWN。
*   updated\_by：UNKNOWN。

重要：

旧库 original\_content 和 current\_content 是 JSON 字符串。

必须先解析并验证 JSON，再建立历史版本。

## 4.3 test\_point\_history → test\_point\_histories

旧表记录数：480

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧历史 ID 映射 |
| test\_point\_id | test\_point\_id | TRANSFORM | 测试点关联 |
| batch\_id | source\_batch\_id | TRANSFORM | 来源批次 |
| action\_type | change\_type / action\_type | REVIEW | 统一历史事件枚举 |
| before\_data | before\_snapshot | TRANSFORM | JSON 校验后转 JSONB |
| after\_data | after\_snapshot | TRANSFORM | JSON 校验后转 JSONB |
| comment | change\_note | DIRECT | 保留备注 |
| created\_at | created\_at | TRANSFORM | 时间转换 |

特别处理：

*   created：可以作为初始版本建立依据。
*   batch\_approved：是业务审核事件，不一定产生内容版本。
*   deleted：属于删除事件，不能直接删除历史记录。
*   restored：属于恢复事件，需保留其时间和原始快照。

旧库历史表不能简单按记录顺序全部转换为内容版本。

必须区分：

1.  内容发生变化的事件。
2.  审核状态变化的事件。
3.  删除、恢复等生命周期事件。

只有内容变化才能作为新的内容版本。

---

# 五、测试用例领域字段映射

## 5.1 test\_case\_generation\_batches → test\_case\_generation\_batches

旧表记录数：5

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧 ID 映射 |
| project\_id | project\_id | TRANSFORM | 项目关联 |
| requirement\_analysis\_id | requirement\_analysis\_id | TRANSFORM | 需求分析关联 |
| module | module | DIRECT | 模块 |
| status | status | REVIEW | 状态字典转换 |
| generation\_config\_json | generation\_config\_snapshot | TRANSFORM | JSON 校验后保留 |
| total\_points | total\_points | DIRECT | 数量 |
| total\_candidates | total\_candidates | DIRECT | 数量 |
| error\_message | error\_message | DIRECT | 错误信息 |
| started\_at | started\_at | TRANSFORM | 时间转换 |
| completed\_at | completed\_at | TRANSFORM | 时间转换 |
| created\_at | created\_at | TRANSFORM | 时间转换 |

新增字段：

*   organization\_id：从 project 关联获得。
*   task\_count：新批次关联表维护。
*   created\_by：UNKNOWN。

旧 generation\_config\_json 中包含：

*   generator
*   validator
*   reviewer
*   review\_scope
*   source\_test\_point\_batch\_id

这些字段必须保留。

但不能直接把 generator、validator、reviewer 字符串当作真实 AI Task ID。

## 5.2 test\_case\_generation\_batch\_points → test\_case\_batch\_points

旧表记录数：253

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧 ID 映射 |
| batch\_id | batch\_id | TRANSFORM | 用例生成批次 |
| test\_point\_id | test\_point\_id | TRANSFORM | 测试点主体关联 |
| point\_id | point\_key\_snapshot | DIRECT | 保留业务编号 |
| point\_content\_json | point\_content\_snapshot | TRANSFORM | 保留完整内容快照 |
| created\_at | created\_at | TRANSFORM | 时间转换 |
| collection\_validation\_report\_json | collection\_validation\_report | TRANSFORM | JSON 校验转 JSONB |

新增字段：

*   test\_point\_history\_id：REVIEW。
*   organization\_id：DERIVED。
*   source\_requirement\_analysis\_id：DERIVED / REVIEW。

重点：

旧库没有 test\_point\_history\_id。

不能只根据 test\_point\_id 自动绑定当前版本。

只有在内容快照能够与某个历史版本准确匹配时，才允许建立 history 关联。

无法匹配时：

*   保留 point\_content\_snapshot。
*   test\_point\_history\_id 保持 NULL。
*   记录迁移异常或待确认状态。

## 5.3 test\_case\_candidates → test\_case\_candidates

旧表记录数：494

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧候选 ID 映射 |
| batch\_id | batch\_id | TRANSFORM | 批次关联 |
| batch\_point\_id | batch\_point\_id | TRANSFORM | 批次选点关联 |
| candidate\_no | candidate\_no | DIRECT | 候选序号 |
| current\_content\_json | 当前版本 content\_json | DERIVED | 与版本表内容核对 |
| current\_version | current\_version\_id | DERIVED | 根据 candidate\_id + version\_no 查找 |
| manual\_review\_status | manual\_review\_status | REVIEW | 统一状态字典 |
| created\_at | created\_at | TRANSFORM | 时间转换 |
| updated\_at | updated\_at | TRANSFORM | 时间转换 |

关键：

旧库 current\_version 是 INTEGER。

V2.0 current\_version\_id 是 UUID 外键。

转换规则：

1.  读取 candidate.id。
2.  读取 candidate.current\_version。
3.  在 test\_case\_candidate\_versions 中查找 candidate\_id + version\_no。
4.  找到唯一版本后，将新版本 ID 写入 current\_version\_id。
5.  比较 candidate.current\_content\_json 和版本 content\_json。
6.  内容一致才允许完成映射。

本次旧库中所有候选均只有一个版本，版本号为 1。

但仍必须执行内容一致性检查，不能省略。

## 5.4 test\_case\_candidate\_versions → test\_case\_versions

旧表记录数：494

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧版本 ID 映射 |
| candidate\_id | candidate\_id | TRANSFORM | 候选关联 |
| version\_no | version\_no | DIRECT | 版本号 |
| content\_json | content\_snapshot | TRANSFORM | JSON 校验后转 JSONB |
| change\_type | change\_type | DIRECT / REVIEW | 状态字典核对 |
| change\_note | change\_note | DIRECT | 修改说明 |
| created\_at | created\_at | TRANSFORM | 时间转换 |

旧数据：

*   494 条版本记录。
*   全部 version\_no = 1。
*   全部 change\_type = ai\_generated。

这意味着当前旧库只保留了每个候选的初始 AI 生成版本，不能据此认为旧系统曾经没有人工编辑行为，只能说明当前版本表中没有第二版记录。

## 5.5 test\_case\_validation\_records → test\_case\_validations

旧表记录数：494

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧校验 ID 映射 |
| candidate\_id | candidate\_id | TRANSFORM | 候选关联 |
| candidate\_version\_id | test\_case\_version\_id | TRANSFORM | 精确版本关联 |
| passed | passed | DIRECT | 布尔转换 |
| error\_count | error\_count | DIRECT | 数量 |
| warning\_count | warning\_count | DIRECT | 数量 |
| report\_json | report | TRANSFORM | JSON 校验转 JSONB |
| created\_at | created\_at | TRANSFORM | 时间转换 |

重要：

校验记录必须绑定精确版本。

不能只关联候选主体。

## 5.6 test\_case\_reviewer\_records → test\_case\_review\_records

旧表记录数：494

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧审核 ID 映射 |
| candidate\_id | candidate\_id | TRANSFORM | 候选关联 |
| candidate\_version\_id | test\_case\_version\_id | TRANSFORM | 精确版本关联 |
| overall\_status | overall\_status | DIRECT / REVIEW | 统一状态字典 |
| summary | summary | DIRECT | 摘要 |
| report\_json | report | TRANSFORM | JSON 校验转 JSONB |
| model\_name | model\_name\_snapshot | DIRECT | 保留历史模型名称字符串 |
| created\_at | created\_at | TRANSFORM | 时间转换 |

注意：

旧 model\_name 不能直接转换成 ai\_model\_configs.id。

只有当模型身份可以通过历史配置、代码或日志可靠确认时，才可以建立模型外键。

否则只保留 model\_name\_snapshot。

## 5.7 test\_case\_manual\_reviews → test\_case\_manual\_reviews

旧表记录数：73

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧审核 ID 映射 |
| candidate\_id | candidate\_id | TRANSFORM | 候选关联 |
| candidate\_version\_id | test\_case\_version\_id | TRANSFORM | 精确版本关联 |
| action\_type | action\_type | DIRECT | approved |
| comment | comment | DIRECT | 备注 |
| created\_at | created\_at | TRANSFORM | 时间转换 |

新增字段：

*   reviewer\_user\_id：UNKNOWN。
*   reviewer\_identity\_snapshot：REVIEW。

当前旧表没有操作者 ID。

不能把所有人工审核记录统一归属于数据库迁移时的管理员。

## 5.8 test\_case\_reviewer\_confirmations → test\_case\_review\_confirmations

旧表记录数：49

| 旧字段 | 新字段 | 迁移方式 | 说明 |
| --- | --- | --- | --- |
| id | id | TRANSFORM | 旧确认 ID 映射 |
| reviewer\_record\_id | review\_record\_id | TRANSFORM | Reviewer 审核关联 |
| candidate\_id | candidate\_id | TRANSFORM | 候选关联 |
| candidate\_version\_id | test\_case\_version\_id | TRANSFORM | 精确版本关联 |
| confirmation\_status | confirmation\_status | DIRECT | 保留确认状态 |
| confirmation\_comment | confirmation\_comment | DIRECT | 确认备注 |
| confirmed\_by | confirmed\_by\_snapshot | DIRECT | 原始操作者字符串 |
| confirmed\_at | confirmed\_at | TRANSFORM | 时间转换 |
| created\_at | created\_at | TRANSFORM | 时间转换 |

当前旧数据：

*   confirmed\_by 均为字符串 F。
*   confirmed\_at 均有值。

不能将 F 自动映射成某个新 users.id。

需要确认 F 的实际业务含义。

---

# 六、旧库无法直接提供的目标字段

以下字段属于 V2.0 新架构，需要明确初始化策略。

| 目标领域 | 新增字段 | 处理方式 |
| --- | --- | --- |
| 身份组织 | organization\_id | 创建迁移专用组织或按确认规则归属 |
| 身份组织 | created\_by | NULL 或明确的系统迁移身份 |
| AI Task | provider\_id | 不补造 |
| AI Task | model\_id | 不补造 |
| AI Task | attempt\_no | 不补造历史次数 |
| AI Task | input\_snapshot | 只有真实输入可恢复时才填充 |
| AI Usage | input\_tokens | 不补造 |
| AI Usage | output\_tokens | 不补造 |
| AI Usage | cost\_amount | 不补造 |
| 测试点 | current\_history\_id | 通过历史版本重建 |
| 测试点来源 | requirement\_analysis\_id | 按实际批次和来源关系核对 |
| 测试用例 | current\_version\_id | 通过版本记录重建 |
| 测试用例审核 | reviewer\_user\_id | 旧库没有可靠用户 ID 时保持未知 |
| 文件存储 | storage\_object\_id | 验证物理文件后建立 |
| Prompt | prompt\_version\_id | 需要从旧代码恢复历史 Prompt |
| 审计 | audit\_logs | 不伪造历史审计记录 |

---

# 七、时间字段统一转换规范

旧库时间示例：

`2026-11-17 08:30:18`

该格式没有时区偏移信息。

迁移时必须：

1.  原样保留旧时间字符串，作为迁移审计数据。
2.  确认旧系统运行环境和数据库时间使用的时区。
3.  确认后再转换成 TIMESTAMPTZ。
4.  不允许未经确认就默认 UTC。
5.  NULL 时间继续保留 NULL，不使用迁移时间代替。

建议在迁移日志中记录：

*   source\_timestamp
*   source\_timezone
*   converted\_timestamp
*   conversion\_rule

---

# 八、JSON 字段迁移规范

旧库包含以下 JSON 字段：

| 旧字段 | 目标字段 | 处理 |
| --- | --- | --- |
| analysis\_json | analysis\_result | JSONB |
| validation\_report\_json | validation\_report | JSONB |
| review\_report\_json | review\_report | JSONB |
| original\_content | 初始历史快照 | JSONB |
| current\_content | 当前历史快照 | JSONB |
| before\_data | before\_snapshot | JSONB |
| after\_data | after\_snapshot | JSONB |
| point\_content\_json | point\_content\_snapshot | JSONB |
| current\_content\_json | test\_case\_versions.content\_snapshot | JSONB |
| content\_json | content\_snapshot | JSONB |
| report\_json | report | JSONB |
| generation\_config\_json | generation\_config\_snapshot | JSONB |
| collection\_validation\_report\_json | collection\_validation\_report | JSONB |

迁移校验：

*   JSON 语法合法。
*   顶层数据结构符合预期。
*   关键业务字段存在。
*   不因格式化而丢失业务内容。
*   原始字符串可在迁移审计中追溯。
*   对无法解析的 JSON，不得静默替换为空对象。

---

# 九、迁移顺序与依赖关系

建议按以下顺序执行字段迁移：

1. `projects`
2. `documents` → `requirement_documents` / `requirement_document_versions`
3. 旧 `requirement_analysis_jobs` → 独立 `requirement_analysis_jobs`
4. 旧 `requirement_analyses` → `requirement_analyses`；只有来源文档版本和 Job 执行时间等证据能够唯一确认时才关联 `job_id`
5. `requirement_analysis_question_resolutions` → `requirement_question_resolutions`
6. `generation_batches` → `test_point_batches`
7. `test_points`
8. `test_point_history`
9. `test_case_generation_batches`
10. `test_case_generation_batch_points`
11. `test_case_candidates`
12. `test_case_candidate_versions`
13. `test_case_validation_records`
14. `test_case_reviewer_records`
15. `test_case_manual_reviews`
16. `test_case_reviewer_confirmations`

旧库没有可证明的独立 AI Task、Attempt、Event 或 Usage 明细，因此不得将旧 Job 生成一条 AI Task，也不得虚构 Attempt。若未来从其他可信执行日志中恢复出独立 Task，必须单独建立来源证据和映射记录。

注意：

*   这是数据迁移顺序，不是 Alembic revision 顺序。
*   目标表之间存在循环引用或后置关联时，应先迁移主体，再补充依赖 FK 字段。
*   迁移辅助 ID Map 应在各批次中同步维护。
*   所有迁移步骤必须可重试。

---

# 十、当前待确认事项

| 编号 | 问题 | 优先级 |
| --- | --- | --- |
| MIG-001 | 旧项目应归属哪个组织 | P0 |
| MIG-002 | 旧时间字符串使用什么时区 | P0 |
| MIG-003 | 3 条空 file\_path 的文档如何处理 | P0 |
| MIG-004 | 旧需求分析对应哪个文档版本 | P0 |
| MIG-005 | 测试点历史事件如何转换为内容版本 | P0 |
| MIG-006 | 旧测试点批次 obsolete 的实际业务含义 | P1 |
| MIG-007 | confirmed\_by = F 的含义 | P1 |
| MIG-008 | 历史人工审核记录如何保留操作者信息 | P1 |
| MIG-009 | 旧 AI 模型名称是否能映射到新模型配置 | P1 |
| MIG-010 | 旧 JSON 字段是否需要额外 Schema 版本 | P1 |
| MIG-011 | 测试点来源关系是否可以恢复到具体分析记录 | P1 |
| MIG-012 | 文件路径相对根目录及文件实际存储位置 | P0 |

---

# 十一、当前阶段结论

本阶段完成了 16 张旧表的字段级迁移映射设计。

当前已明确：

*   项目与需求数据的主要字段映射。
*   文档主体、文档版本、文件存储的拆分方向。
*   测试点主体与历史事件的拆分方向。
*   测试用例候选、版本、校验、审核、确认的映射方向。
*   JSON、时间、状态、旧 ID 的迁移原则。
*   旧库缺失字段的处理边界。

仍未冻结：

*   历史版本重建规则。
*   组织归属规则。
*   时间时区规则。
*   文件物理可用性。
*   人工审核历史身份。
*   旧业务状态到新状态的最终映射。

**本阶段输出是字段映射设计稿，不是可直接运行的迁移脚本，也不是生产 DDL。**

下一阶段应进入：

**第十阶段：需求文档版本、测试点历史版本、测试用例版本的历史数据重建规则设计。**

---

## 测试点版本审核记录迁移补充（P1-03 / P1-04 / P1-05）

V2.0 新增 test_point_review_records、test_point_manual_reviews、test_point_reviewer_confirmations 三张 0004 领域表。

- 若旧 SQLite 中不存在可证明属于具体测试点历史版本的 AI Reviewer 审核、人工审核或多人确认数据，三张表执行空迁移，不生成占位审核记录。
- 不得将 test_case_review_records、test_case_manual_reviews 或 test_case_review_confirmations 的测试用例审核数据迁移到测试点审核表。
- 若旧数据确实包含测试点审核证据，必须先证明旧记录与目标 test_point_id、test_point_history_id、审核人、审核时间及结论的对应关系；无法证明的记录进入迁移异常清单，不得猜测版本归属。
- 多人确认数据迁移时，必须还原每轮指定 Reviewer 集合；若旧数据不能证明完整指定集合，则不得把已迁移的部分通过记录视为“全部通过”。


---

## 测试点版本 Python Validator 记录迁移补充（P1-06）

V2.0 新增 0004 表 test_point_validations，用于保存测试点历史版本的 Python Validator 校验任务、执行结果和重试链。

- 若旧 SQLite 中不存在能够证明绑定到具体 test_point_history_id 的 Validator 记录，新表执行空迁移。
- 不得把 0005 的 test_case_validations（绑定测试用例版本）复制到 test_point_validations。
- 若旧系统存在 Validator 结果，必须同时核实测试点主体、历史版本、校验输入、执行时间、结果及错误信息的可靠映射；缺少版本归属证据的记录进入迁移异常清单。
- 旧记录即使存在“通过”字段，也不能在无法确认其对应版本时迁移为新版本 passed。
- 旧库没有可证明的重试链时，不补造 validation_group_id、attempt_number 或 retry_of_validation_id；无法还原的历史尝试保留原始信息并标记待核对。
