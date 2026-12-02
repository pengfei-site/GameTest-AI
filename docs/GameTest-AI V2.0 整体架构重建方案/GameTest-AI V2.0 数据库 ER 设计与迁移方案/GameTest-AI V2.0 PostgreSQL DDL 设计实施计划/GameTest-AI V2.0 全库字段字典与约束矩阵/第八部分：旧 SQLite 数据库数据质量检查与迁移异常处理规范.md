# 第八部分：旧 SQLite 数据库数据质量检查与迁移异常处理规范
## 第八部分：旧 SQLite 数据库数据质量检查与迁移异常处理规范

**文档性质：** 数据质量规则与迁移异常治理规范  
**旧库基准：** release/v1.1.0  
**目标数据库：** PostgreSQL  
**目标架构：** GameTest-AI V2.0  
**目标表数量：** 48 张  
**当前阶段：** 只做设计与规则确认，不执行数据迁移、不执行 DDL、不修改代码。

---

# 一、数据质量治理目标

第七部分已经完成旧 SQLite 数据库 16 张表的源码结构盘点，并初步建立了旧表到 V2.0 目标表的映射。

本阶段进一步定义迁移数据质量标准。

迁移不能只追求记录数量一致，还必须保证：

1.  业务主体不丢失。
2.  历史版本不丢失、不伪造。
3.  外键关系完整。
4.  文件对象真实存在。
5.  JSON 数据可以被正确解析或保留原文。
6.  状态转换具有明确规则。
7.  原始 ID 与新 ID 可以追溯。
8.  无法迁移的数据有明确异常记录。
9.  迁移结果可以重复验证。
10.  迁移失败可以定位、修复和重试。

## 1.1 异常处理基本原则

| 原则 | 具体要求 |
| --- | --- |
| 原始数据优先 | 原始字段和内容不得因转换而丢失 |
| 不伪造历史 | 缺少的用户、时间、版本和任务记录不得补造 |
| 不静默修复 | 自动转换必须有规则和记录 |
| 可追溯 | 每条迁移数据都能追溯旧表和旧 ID |
| 可重试 | 迁移失败不能造成重复数据 |
| 异常隔离 | 无法安全迁移的数据进入异常清单 |
| 关系优先 | 父子记录和版本绑定关系必须保持一致 |
| 分级处理 | 区分可自动处理、需人工确认和禁止迁移 |

---

# 二、异常分级标准

建立四级异常分类。

## 2.1 P0：阻断迁移

存在数据丢失、关系错乱或业务语义无法保证的问题。

例如：

*   旧主键重复或映射冲突。
*   核心父记录不存在。
*   测试用例审核记录引用不存在的版本。
*   文件记录被标记为可用，但文件实际丢失且业务要求必须保留原文件。
*   同一目标记录出现无法解决的身份冲突。
*   关键历史记录无法确认归属。

处理要求：

*   不允许自动迁移为有效业务记录。
*   必须修复或由业务负责人明确决定隔离方案。
*   记录处理结果和审批依据。

## 2.2 P1：需要人工确认

数据可以保留，但不能自动确定其业务语义。

例如：

*   项目无法确定所属组织。
*   Reviewer 的旧模型名称无法映射到具体 Provider。
*   文档存在多个有效版本。
*   旧测试点状态与当前版本内容不一致。
*   旧确认人标识无法对应用户。

处理要求：

*   进入人工确认清单。
*   未确认前不允许擅自赋予新业务语义。
*   可以在隔离区保留原始数据。

## 2.3 P2：允许自动转换

存在明确且无歧义的转换规则。

例如：

*   SQLite 的 0/1 转 PostgreSQL BOOLEAN。
*   已确认格式的时间字符串转 TIMESTAMPTZ。
*   已验证 JSON 文本转 JSONB。
*   已确定的状态枚举映射。

处理要求：

*   自动转换。
*   记录转换规则和转换结果。
*   转换前后抽样核对。

## 2.4 P3：非阻断性质量问题

不影响核心业务关系，但需要记录。

例如：

*   非关键文本字段为空。
*   描述字段包含多余空格。
*   部分非关键统计值缺失。
*   原始字段与展示格式不统一。

处理要求：

*   保留原始值。
*   视业务规则决定是否规范化。
*   记录处理数量。

---

# 三、JSON 数据质量检查

旧数据库中多个字段使用 TEXT 保存 JSON。

涉及字段包括：

| 旧表 | 字段 |
| --- | --- |
| requirement\_analyses | analysis\_json |
| generation\_batches | validation\_report\_json |
| generation\_batches | review\_report\_json |
| test\_case\_generation\_batches | generation\_config\_json |
| test\_case\_generation\_batch\_points | point\_content\_json |
| test\_case\_generation\_batch\_points | collection\_validation\_report\_json |
| test\_case\_candidates | current\_content\_json |
| test\_case\_candidate\_versions | content\_json |
| test\_case\_validation\_records | report\_json |
| test\_case\_reviewer\_records | report\_json |
| test\_point\_history | before\_data |
| test\_point\_history | after\_data |

## 3.1 JSON 检查规则

每个 JSON 字段执行以下检查：

1.  是否为 NULL。
2.  是否为空字符串。
3.  是否符合 JSON 语法。
4.  JSON 根节点类型是否符合预期。
5.  必需字段是否存在。
6.  数值字段是否为正确类型。
7.  数组成员是否符合预期结构。
8.  是否包含无法识别的字段。
9.  是否存在非法的 NaN 或 Infinity 等非标准数值。
10.  是否存在异常大的 JSON 文本。

## 3.2 JSON 根类型约束

| 字段 | 预期类型 | 异常处理 |
| --- | --- | --- |
| analysis\_json | OBJECT | 不符合时隔离 |
| validation\_report\_json | OBJECT | 非法时保留原文并标记异常 |
| review\_report\_json | OBJECT | 非法时保留原文并标记异常 |
| generation\_config\_json | OBJECT | 非法时保留原文 |
| point\_content\_json | OBJECT | 非法时隔离对应选点记录 |
| collection\_validation\_report\_json | OBJECT | NULL 可接受 |
| current\_content\_json | OBJECT | 非法时隔离候选 |
| content\_json | OBJECT | 非法时隔离对应版本 |
| report\_json | OBJECT | 非法时隔离审核或校验记录 |
| before\_data | OBJECT 或 NULL | 保留原文 |
| after\_data | OBJECT 或 NULL | 保留原文 |

具体结构仍需要结合旧代码实际生产和消费逻辑确认。

## 3.3 JSON 迁移策略

建议同时保留：

*   原始 JSON 文本。
*   解析后的结构化 JSONB。
*   JSON 解析状态。
*   异常原因。

如果目标业务表只需要 JSONB，原始文本可以保存在迁移审计文件或异常隔离记录中，但必须确保可以通过旧表 ID 找回。

禁止：

*   JSON 解析失败后直接写入空对象。
*   自动删除无法识别的字段。
*   自动将字符串数字转换为数字而不记录。
*   为缺失的必需字段随意生成默认业务值。

## 3.4 JSON 异常处理矩阵

| 异常 | 等级 | 处理 |
| --- | --- | --- |
| NULL 且业务允许为空 | P2 | 正常迁移 |
| 空字符串且业务允许为空 | P2 | 转为 NULL，保留原值 |
| JSON 语法错误 | P1 / P0 | 保留原文，按业务重要性隔离 |
| 根节点类型错误 | P1 | 人工确认 |
| 必需字段缺失 | P1 | 不自动补造 |
| 版本内容无法解析 | P0 | 禁止作为有效版本迁移 |
| 非关键报告无法解析 | P1 | 保留原文，审核后迁移 |

---

# 四、外键完整性与孤立记录检查

SQLite 虽然在连接中启用了 `PRAGMA foreign_keys = ON`，但仍需对实际数据库进行完整性检查。

原因：

*   旧库可能在其他连接中写入。
*   旧库可能经过外部工具修改。
*   历史数据库可能来自不同版本。
*   旧数据库文件可能存在异常。

## 4.1 基础外键检查

```
PRAGMA foreign_key_check;
```

结果必须保存。

如果返回记录，必须逐条核对：

*   子表名称。
*   孤立记录 rowid。
*   父表名称。
*   外键序号。

## 4.2 重点业务关系检查

### 文档所属项目

```
SELECT d.id, d.project_id
FROM documents d
LEFT JOIN projects p ON p.id = d.project_id
WHERE p.id IS NULL;
```

### 需求分析引用文档

```
SELECT a.id, a.document_id
FROM requirement_analyses a
LEFT JOIN documents d ON d.id = a.document_id
WHERE d.id IS NULL;
```

### 测试点所属批次

```
SELECT p.id, p.batch_id
FROM test_points p
LEFT JOIN generation_batches b ON b.id = p.batch_id
WHERE b.id IS NULL;
```

### 测试点历史引用主体

```
SELECT h.id, h.test_point_id
FROM test_point_history h
LEFT JOIN test_points p ON p.id = h.test_point_id
WHERE p.id IS NULL;
```

### 测试用例批次选点

```
SELECT bp.id, bp.batch_id
FROM test_case_generation_batch_points bp
LEFT JOIN test_case_generation_batches b ON b.id = bp.batch_id
WHERE b.id IS NULL;
```

### 候选测试用例引用选点

```
SELECT c.id, c.batch_point_id
FROM test_case_candidates c
LEFT JOIN test_case_generation_batch_points bp
    ON bp.id = c.batch_point_id
WHERE bp.id IS NULL;
```

### 候选版本引用主体

```
SELECT v.id, v.candidate_id
FROM test_case_candidate_versions v
LEFT JOIN test_case_candidates c ON c.id = v.candidate_id
WHERE c.id IS NULL;
```

### 校验记录引用版本

```
SELECT vr.id, vr.candidate_id, vr.candidate_version_id
FROM test_case_validation_records vr
LEFT JOIN test_case_candidate_versions v
    ON v.id = vr.candidate_version_id
   AND v.candidate_id = vr.candidate_id
WHERE v.id IS NULL;
```

### Reviewer 记录引用版本

```
SELECT rr.id, rr.candidate_id, rr.candidate_version_id
FROM test_case_reviewer_records rr
LEFT JOIN test_case_candidate_versions v
    ON v.id = rr.candidate_version_id
   AND v.candidate_id = rr.candidate_id
WHERE v.id IS NULL;
```

### Reviewer 确认引用审核记录

```
SELECT rc.id, rc.reviewer_record_id
FROM test_case_reviewer_confirmations rc
LEFT JOIN test_case_reviewer_records rr
    ON rr.id = rc.reviewer_record_id
   AND rr.candidate_id = rc.candidate_id
   AND rr.candidate_version_id = rc.candidate_version_id
WHERE rr.id IS NULL;
```

## 4.3 外键异常处理

| 异常 | 等级 | 处理 |
| --- | --- | --- |
| 项目不存在 | P0 | 阻断对应项目链路 |
| 文档不存在 | P0 | 隔离需求分析 |
| 批次不存在 | P0 | 隔离测试点 |
| 测试点主体不存在 | P0 | 隔离历史记录 |
| 候选版本不存在 | P0 | 禁止迁移有效校验或审核 |
| Reviewer 记录不存在 | P0 | 隔离确认记录 |
| 旧数据中有合法的历史引用，但新结构缺少映射 | P1 | 补齐映射规则后重试 |

禁止通过自动插入空白父记录来解决孤立外键。

---

# 五、文档版本完整性检查

旧 `documents` 表同时承载文档主体和版本信息。

因此必须重点检查：

*   `project_id`
*   `document_key`
*   `version`
*   `is_active`
*   `is_deleted`
*   `file_path`

## 5.1 文档版本唯一性

```
SELECT project_id, document_key, version, COUNT(*) AS duplicate_count
FROM documents
GROUP BY project_id, document_key, version
HAVING COUNT(*) > 1;
```

发现重复时视为 P0，必须先确定冲突记录。

## 5.2 版本号连续性

```
SELECT
    project_id,
    document_key,
    MIN(version) AS min_version,
    MAX(version) AS max_version,
    COUNT(*) AS version_count
FROM documents
GROUP BY project_id, document_key;
```

版本号不连续不一定是错误。

例如：

*   V1 已删除。
*   V2、V3 仍保留。
*   某个版本曾因业务操作而被废弃。

因此不能为了连续性自动重编号。

## 5.3 有效版本检查

```
SELECT
    project_id,
    document_key,
    SUM(CASE WHEN is_active = 1 AND is_deleted = 0 THEN 1 ELSE 0 END)
        AS active_count
FROM documents
GROUP BY project_id, document_key
HAVING active_count > 1;
```

处理规则：

*   同一文档存在多个有效版本：P1。
*   没有有效版本：不自动选择最新版本，先确认旧系统业务规则。
*   只有已删除版本：保留历史，不自动恢复。
*   旧 `is_active` 与旧 Repository 查询规则不一致：以实际业务行为和数据证据共同核实。

特别注意：

旧 Repository 的 `list_documents` 会按最新未删除版本动态计算展示用的 `is_active`，不完全依赖数据库中保存的 `is_active` 字段。

迁移必须区分：

*   数据库实际存储的状态。
*   旧 Repository 查询时计算的状态。

不能混为一谈。

---

# 六、测试点历史完整性检查

旧测试点由：

*   `test_points`
*   `test_point_history`

共同保存。

但旧表并没有单独的测试点版本号。

## 6.1 检查历史事件数量

```
SELECT
    p.id,
    COUNT(h.id) AS history_count
FROM test_points p
LEFT JOIN test_point_history h
    ON h.test_point_id = p.id
GROUP BY p.id;
```

## 6.2 检查历史事件类型

```
SELECT action_type, COUNT(*) AS record_count
FROM test_point_history
GROUP BY action_type
ORDER BY action_type;
```

## 6.3 检查 before\_data / after\_data

需要确认：

*   是否为合法 JSON。
*   是否包含测试点内容。
*   是否包含操作状态。
*   是否能够与当前 `test_points.current_content` 对应。
*   是否存在时间顺序异常。

## 6.4 历史迁移规则

| 旧数据情况 | 迁移策略 |
| --- | --- |
| 有完整 after\_data | 保留原始历史事件 |
| 有 before\_data 和 after\_data | 保留变更前后快照 |
| 只有 after\_data | 保留已知的变更后内容 |
| 两者均为空 | 作为操作事件迁移，不生成内容版本 |
| 历史时间缺失 | 不得推造准确时间 |
| 历史事件顺序无法确定 | 保留旧 ID 和原时间文本，标记顺序不确定 |
| current\_content 与最后历史内容不同 | P1，人工核对 |

必须区分两类数据：

1.  测试点内容版本。
2.  测试点操作事件。

`approved`、`rejected`、`deleted` 等事件不一定代表内容发生变化。

不能把每一条历史事件都转换成一个内容版本。

---

# 七、测试用例版本一致性检查

这是整个迁移过程中最重要的检查领域之一。

涉及：

*   `test_case_candidates`
*   `test_case_candidate_versions`
*   `test_case_validation_records`
*   `test_case_reviewer_records`
*   `test_case_manual_reviews`
*   `test_case_reviewer_confirmations`

## 7.1 检查版本号重复

```
SELECT candidate_id, version_no, COUNT(*) AS duplicate_count
FROM test_case_candidate_versions
GROUP BY candidate_id, version_no
HAVING COUNT(*) > 1;
```

## 7.2 检查候选版本计数

```
SELECT
    c.id,
    c.current_version,
    COUNT(v.id) AS actual_version_count,
    MAX(v.version_no) AS max_version_no
FROM test_case_candidates c
LEFT JOIN test_case_candidate_versions v
    ON v.candidate_id = c.id
GROUP BY c.id, c.current_version;
```

注意：

`current_version` 不一定等于版本记录数量。

必须以版本表实际存在的 `version_no` 为准，不能使用 `COUNT(*)` 自动补出缺失版本。

## 7.3 检查当前内容一致性

将：

*   `test_case_candidates.current_content_json`
*   最高版本号对应的 `test_case_candidate_versions.content_json`

进行规范化 JSON 后比较。

结果分类：

| 情况 | 等级 | 处理 |
| --- | --- | --- |
| 内容完全一致 | P2 | 正常迁移 |
| JSON 格式不同但语义一致 | P2 | 记录规范化结果 |
| 内容不同 | P1 | 人工确认当前版本 |
| 候选没有版本记录 | P0 | 禁止直接迁移为有效候选 |
| 当前版本号不存在 | P0 | 禁止自动补版本 |
| 多条最高版本记录 | P0 | 先解决版本冲突 |

## 7.4 审核记录版本绑定

校验、AI Reviewer、人工审核和 Reviewer 确认必须绑定具体版本。

禁止：

*   只保留 candidate\_id。
*   自动把旧审核记录绑定到最新版本。
*   因为候选内容已经修改就覆盖旧审核记录。
*   将旧版本通过的结果迁移为新版本通过。

每一条审核历史都必须保留原始版本关联。

---

# 八、文件对象完整性检查

旧文件信息保存在 `documents`。

字段包括：

*   `file_path`
*   `file_type`
*   `file_hash`
*   `page_count`
*   `char_count`

## 8.1 文件检查项目

每一条存在 `file_path` 的记录必须检查：

1.  路径是否为空。
2.  路径是否存在。
3.  是否为普通文件。
4.  文件是否可读取。
5.  文件大小是否大于零。
6.  实际 SHA256 是否与旧 `file_hash` 一致。
7.  文件类型是否与真实文件格式一致。
8.  同一个文件是否被多个文档版本引用。
9.  是否存在不同路径但内容哈希相同的文件。
10.  文件是否位于允许迁移的目录内。

## 8.2 文件异常分类

| 情况 | 等级 | 处理 |
| --- | --- | --- |
| 文件存在且哈希一致 | P2 | 正常迁移 |
| 文件存在但旧 hash 为空 | P1 | 重算 SHA256，保留旧值为空的事实 |
| 文件存在但 hash 不一致 | P0 | 暂停该文件迁移 |
| 文件路径为空 | P1 | 判断是否仅有解析文本 |
| 文件不存在 | P0 / P1 | 根据业务保留要求决定隔离 |
| 文件大小为零 | P0 | 视为异常文件 |
| 文件格式与 file\_type 不一致 | P1 | 人工确认 |
| 多文档引用相同文件 | P2 | 可共享同一个 stored\_file |
| 路径越界或存在安全风险 | P0 | 禁止直接读取 |

## 8.3 文件迁移规则

旧 `file_path` 不得直接作为 V2.0 的 Object Key。

建议迁移流程：

1.  从旧路径读取文件。
2.  验证文件真实性。
3.  计算 SHA256。
4.  创建 `stored_files` 元数据。
5.  将文件写入新的存储后端。
6.  创建 `file_storage_objects`。
7.  建立 `file_attachments`。
8.  再次计算目标文件 SHA256。
9.  比较迁移前后哈希。
10.  只有全部通过后才标记迁移完成。

如果文件不存在，不能将 `stored_files.storage_status` 标记为正常可用。

---

# 九、时间字段完整性检查

旧 SQLite 时间主要以 TEXT 保存。

涉及所有含有：

*   `created_at`
*   `updated_at`
*   `deleted_at`
*   `reviewed_at`
*   `generated_at`
*   `started_at`
*   `completed_at`
*   `confirmed_at`

的表。

## 9.1 时间检查

检查：

*   NULL。
*   空字符串。
*   不可解析时间。
*   时区信息缺失。
*   时间格式不一致。
*   完成时间早于开始时间。
*   更新时间早于创建时间。
*   子事件时间明显早于父记录时间。

## 9.2 时间转换规则

| 旧时间类型 | 迁移策略 |
| --- | --- |
| 标准 UTC 时间 | 转换为 TIMESTAMPTZ |
| 带明确时区的时间 | 保留原时区语义 |
| 无时区时间 | 根据旧系统实际运行时区确认 |
| NULL | 保留 NULL |
| 空字符串 | 保留原始值并按目标规则处理 |
| 无法解析 | 隔离并人工确认 |

旧系统使用 SQLite `CURRENT_TIMESTAMP` 时，需要确认其原始时间语义，不能仅凭目标部署地区推断旧记录的时区。

建议迁移时同时保存：

*   原始时间文本。
*   转换后的 TIMESTAMPTZ。
*   时间解析状态。

## 9.3 时间逻辑检查

```
SELECT id, created_at, updated_at
FROM projects
WHERE updated_at < created_at;
```

```
SELECT id, started_at, completed_at
FROM test_case_generation_batches
WHERE started_at IS NOT NULL
  AND completed_at IS NOT NULL
  AND completed_at < started_at;
```

发现时间逆序不直接自动修复。

---

# 十、状态枚举转换与未知状态治理

旧 SQLite 的状态字段需要映射到 V2.0 的独立业务状态。

不能把不同领域的状态合并成一个通用 status。

## 10.1 项目状态

旧值：

*   active
*   archived

新表：

*   `projects.status`

建议直接映射。

## 10.2 需求分析任务状态

旧值：

*   pending
*   running
*   completed
*   failed

目标：

*   `ai_tasks.status`

需要结合 V2.0 任务状态枚举进一步确认。

旧数据没有明确的取消、排队和重试状态时，不得补造。

## 10.3 测试点批次最终状态

旧值：

*   ready\_for\_manual\_review
*   needs\_manual\_review
*   review\_failed
*   validation\_failed

目标：

*   `test_point_batches` 的业务结果状态或结果摘要字段。

这些值表达的是批次处理结果，不一定等同于新批次生命周期状态。

必须拆分：

*   批次运行状态。
*   AI 生成任务状态。
*   校验结果。
*   AI Review 结果。
*   人工审核状态。

## 10.4 测试点审核状态

旧 AI 状态：

*   not\_reviewed
*   approved
*   needs\_review

旧人工状态：

*   pending
*   approved
*   rejected

迁移时分别映射，不得将 AI 审核和人工审核合并。

## 10.5 测试用例审核状态

旧人工审核：

*   pending
*   approved
*   rejected

旧 Reviewer：

*   passed
*   needs\_review
*   failed

旧确认：

*   confirmed\_passed
*   confirmed\_issues
*   recheck\_required

三个状态体系分别保留。

## 10.6 未知状态处理

| 情况 | 处理 |
| --- | --- |
| 已知状态 | 按转换表映射 |
| NULL 且旧字段不允许为空 | 检查实际数据库差异 |
| 未知枚举值 | P1，人工确认 |
| 状态语义发生变化 | 建立专门转换规则 |
| 旧状态无法对应新状态 | 保留旧状态快照，不擅自转换 |

---

# 十一、ID 映射与重复数据检查

所有旧表主键均使用 TEXT。

V2.0 使用 UUID 时，需要检查：

*   旧 ID 是否为合法 UUID。
*   不同表之间是否存在同值 ID。
*   新 UUID 是否与已存在记录冲突。
*   外键映射是否一致。
*   是否存在重复迁移。

## 11.1 ID 策略

建议优先保留旧 ID：

如果旧 ID 符合目标 UUID 格式，并且满足目标表唯一性约束，可以直接保留。

如果旧 ID 不符合 UUID：

1.  生成新的 UUID。
2.  保存旧 ID 与新 ID 的映射。
3.  所有子表通过映射表转换。
4.  迁移审计保留旧 ID。
5.  不允许仅靠字符串拼接构造 UUID。

## 11.2 映射唯一性

同一旧记录：

*   只能映射到一个目标主体记录。
*   不能因为多次重试而生成多个目标记录。
*   不同目标表可以分别映射同一旧记录，但必须有明确拆分规则。

例如旧 `documents` 一条记录可能拆成：

*   一个逻辑文档主体。
*   一个文档版本。
*   一个文件元数据记录。

这是明确的一对多迁移，不属于重复迁移。

---

# 十二、异常隔离与迁移记录设计

不建议把所有异常数据直接塞入 V2.0 正式业务表。

迁移阶段应使用独立的迁移工作区或迁移审计存储。

建议维护以下逻辑记录：

## 12.1 迁移批次

记录一次完整迁移作业：

*   migration\_batch\_id
*   source\_database
*   source\_database\_hash
*   source\_schema\_version
*   target\_schema\_version
*   started\_at
*   completed\_at
*   status
*   total\_records
*   migrated\_records
*   skipped\_records
*   failed\_records

## 12.2 迁移记录映射

*   source\_table
*   source\_id
*   target\_table
*   target\_id
*   migration\_batch\_id
*   migration\_status
*   migrated\_at

## 12.3 异常记录

*   exception\_id
*   source\_table
*   source\_id
*   field\_name
*   exception\_type
*   severity
*   original\_value
*   normalized\_value
*   error\_message
*   resolution\_status
*   resolution\_note
*   resolved\_by
*   resolved\_at

## 12.4 异常状态

建议：

*   pending
*   investigating
*   resolved
*   accepted
*   rejected
*   skipped

注意：

这里的迁移工作区属于迁移过程的辅助数据，不代表需要新增到正式 48 张业务表中。

是否将迁移批次与异常记录永久保留为独立系统模块，后续再决定。

---

# 十三、迁移数据质量验收指标

正式迁移必须形成量化验收报告。

| 验收项 | 验收标准 |
| --- | --- |
| 旧库备份 | 100% 完成 |
| 旧表清单 | 与实际 SQLite 一致 |
| 字段清单 | 与实际 PRAGMA 一致 |
| 主键冲突 | 0 条未解决 |
| 核心外键孤立记录 | 0 条未解决 |
| JSON 解析异常 | 100% 已分类 |
| 有效测试用例版本缺失 | 0 条未解决 |
| 审核记录版本绑定错误 | 0 条未解决 |
| 文件哈希不一致 | 0 条未解决 |
| 状态未知值 | 100% 已处理或明确隔离 |
| ID 映射冲突 | 0 条未解决 |
| 数据数量差异 | 100% 有解释 |
| 关键历史链路 | 100% 可追溯 |
| 迁移异常记录 | 100% 有处理状态 |

注意：

“0 条未解决”不代表必须删除异常数据。

允许经过审批后将异常记录隔离，并在验收报告中明确说明。禁止把隔离数据算成已成功迁移的有效业务数据。

---

# 十四、迁移抽样验证方案

除全量数量核对外，还需要抽样验证业务链路。

## 14.1 文档链路

验证：

项目 → 文档主体 → 文档版本 → 文件对象 → 需求分析。

检查：

*   文档版本号。
*   文件哈希。
*   解析文本。
*   分析内容。
*   原始 ID 对应关系。

## 14.2 测试点链路

验证：

项目 → 需求分析 → 测试点批次 → 测试点 → 测试点历史。

检查：

*   测试点内容。
*   原始内容。
*   历史操作。
*   审核状态。
*   删除状态。

## 14.3 测试用例链路

验证：

测试用例批次 → 批次选点 → 候选用例 → 用例版本 → Python 校验 → AI Reviewer → 人工审核 → Reviewer 确认。

检查：

*   每个版本的内容。
*   每条校验记录绑定的版本。
*   每条 AI 审核绑定的版本。
*   人工审核记录。
*   Reviewer 确认关系。
*   历史 ID 映射。

## 14.4 抽样比例

建议：

*   总记录数小于 100：全量人工抽查。
*   100～10,000：每张核心表抽查至少 30 条，并覆盖异常样本。
*   大于 10,000：每张核心表抽查至少 1%，不少于 30 条，且不超过 500 条；另对全部 P0、P1 异常单独核验。

这是建议的验收抽样方案，不代表当前旧数据库已经完成抽样。

---

# 十五、本阶段结论

第八部分建立了旧 SQLite 数据迁移的数据质量规则，明确了：

1.  异常严重程度与处理方式。
2.  JSON 字段检查规则。
3.  外键与孤立记录检查。
4.  文档版本完整性检查。
5.  测试点历史一致性检查。
6.  测试用例版本与审核绑定检查。
7.  文件完整性与哈希验证。
8.  时间和状态转换规则。
9.  ID 映射与重复数据治理。
10.  异常隔离和迁移验收指标。

当前仍然没有实际读取 `data/gametest_ai.db`，因此本文件定义的是迁移检查标准，不是实际数据质量报告。

**阶段状态：规则设计完成，真实数据库质量扫描待执行。**

下一阶段建议：

**第九部分：V2.0 数据库最终 ER 关系核验与跨领域外键依赖审查。**

重点把 48 张表放在一起检查：

*   所有主外键是否闭合。
*   多租户复合外键是否正确。
*   循环外键如何处理。
*   Prompt Snapshot 与 AI Task Attempt 的关系。
*   文件附件与业务主体的关系。
*   批次与多个 AI Task 的关联。
*   测试点来源与需求分析的多对多关系。
*   各领域删除策略是否冲突。

在完成跨领域关系核验前，不进入最终 DDL 生成。

---

## 10. Requirement Analysis Job 迁移数据质量规则

V2.0 的 `requirement_analysis_jobs` 是独立业务实体，不得将旧 Job 直接转换成 AI Task。

### 10.1 目标关系

- 一个 Job 可以关联一个或多个 AI Task，通过 `ai_tasks.requirement_analysis_job_id` 专用复合外键建立 Job 1:N Task。
- 一个 AI Task 最多归属一个 Job，且组织、项目必须与 Job 一致。
- 一个 AI Task 可以有多个 Attempt；技术重试只新增 Attempt。
- 一个 Job 最多关联一条最终 `requirement_analyses` 结果。
- 新分析必须绑定 Job；旧历史分析只有在可验证证据唯一时才关联 Job。

### 10.2 旧 Job 迁移校验

- 旧库 1 条 Job 迁移为 1 条 `requirement_analysis_jobs`。
- 旧状态映射：pending→pending、running→running、completed→succeeded、failed→failed；未知状态必须进入人工核对。
- 旧表没有可靠触发用户字段，迁移 Job 使用 `trigger_source='legacy_import'`、`requested_by=NULL`，不得伪造用户身份。
- 旧 `document_id` 必须通过文档版本映射解析出新文档主体和具体版本。
- 旧库没有可证明的独立 AI Task、Attempt、Event 或 Usage 明细，不得为 Job 补造相关记录。
- 旧 8 条分析全部保留；无法唯一证明 Job 归属的记录设置 `job_id=NULL`、`is_legacy_import=TRUE`，并进入迁移异常清单。

### 10.3 迁移验收

1. 旧 Job 数量与新 Job 数量一致，且旧 ID 映射完整。
2. Job 的项目、文档主体、文档版本、状态及时间字段均有可追溯来源。
3. Job 的 `trigger_source` 为 `legacy_import`，不得补写历史用户。
4. `ai_tasks`、`ai_task_attempts`、`ai_task_events`、`ai_usage_records` 不得因旧 Job 存在而新增虚构记录。
5. 每条非 legacy 的新分析结果必须关联 Job；legacy 未关联记录必须有迁移原因。
