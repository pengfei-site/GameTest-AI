# 第十部分：最终业务规则冻结与 DDL 生成前决策清单
## 第十部分：最终业务规则冻结与 DDL 生成前决策清单

**文档性质：** 数据库业务规则冻结清单  
**目标数据库：** PostgreSQL  
**当前目标表数量：** 54 张（0001～0008）  
**迁移框架：** Alembic  
**当前阶段：** 设计决策与冻结准备  
**执行限制：** 不执行 DDL、不修改代码、不操作 GitHub。

---

# 一、阶段目标

本阶段将前九部分的设计内容转化为可以直接指导 DDL 编写的明确规则。

重点解决：

1.  哪些字段必须填写，哪些字段允许为空。
2.  哪些字段需要唯一约束。
3.  哪些关系必须使用复合外键。
4.  哪些状态属于数据库约束，哪些属于业务层流转。
5.  哪些记录不可修改，哪些记录允许软删除。
6.  测试点、测试用例和需求文档的版本规则。
7.  AI Task、Attempt、Prompt Snapshot 和 Usage 的关联规则。
8.  Reviewer、人工审核和确认记录的保存规则。
9.  文件存储对象和文件清理规则。
10.  多租户隔离和 Owner 保护规则。
11.  54 张表进入 DDL 阶段前必须满足的验收条件。

本文件将每项决策分成三个等级：

*   **已确认：** 用户明确确定，后续设计必须遵守。
*   **建议冻结：** 推荐采用的设计默认值，仍需业务确认。
*   **待确认：** 当前信息不足，不能擅自定案。

---

# 二、已经确认、不可反向修改的核心业务规则

| 编号 | 业务规则 | 冻结结果 |
| --- | --- | --- |
| F-001 | 一个组织是否允许多个 Owner | 允许 |
| F-002 | 一个测试点历史版本是否允许多个需求分析来源 | 允许 |
| F-003 | 一个业务批次是否允许多个 AI Task | 允许 |
| F-004 | 技术重试是否创建新的 AI Task | 不创建 |
| F-005 | 技术重试如何记录 | 在同一 AI Task 下创建新的 Attempt |
| F-006 | 测试点需求来源绑定哪个对象 | 具体 test\_point\_history\_id |
| F-007 | 批次与 AI Task 如何关联 | 使用领域专用关联表 |
| F-008 | 测试用例版本是否允许覆盖历史内容 | 不允许 |
| F-009 | 审核结果绑定哪个对象 | 具体 test\_case\_version\_id |
| F-010 | AI Usage 的记录粒度 | 每次真实模型调用一条 |
| F-011 | 一个 Attempt 是否允许多条 Usage | 允许 |
| F-012 | Prompt 已发布版本是否允许直接修改 | 不允许 |
| F-013 | Requirement Analysis Job、AI Task、Attempt 是否分层 | 独立三层；一个 Job 可关联一个或多个 Task，一个 Task 最多归属一个 Job；一个 Task 可有多个 Attempt |
| F-014 | 需求分析最终结果关联哪个对象 | 绑定 Requirement Analysis Job；一个 Job 最多一条最终分析结果 |

这些规则属于当前项目的业务基线，不应在后续 DDL 阶段重新解释成相反规则。

---

## 2.1 Requirement Analysis Job、AI Task 与 Attempt

- `requirement_analysis_jobs` 是一次完整需求分析业务流程的业务实体，固定绑定组织、项目、需求文档主体和具体文档版本。
- 一个 Job 可以关联一个或多个 AI Task；由 `ai_tasks.requirement_analysis_job_id` 专用复合外键关联，并校验同一组织、同一项目。
- 一个 AI Task 最多归属一个 Job；`task_type='requirement_analysis'` 时必须填写 `project_id` 和 `requirement_analysis_job_id`，其他 Task 类型不得填写该 Job 外键。
- 一个 AI Task 可拥有多个 Attempt；每次技术重试在原 Task 下追加 Attempt，不创建新 Task 或 Job。
- 一个 Job 最多产生一条最终 `requirement_analyses` 结果，通过 `requirement_analyses.job_id` 关联。
- 新建分析必须绑定 Job；仅迁移中无法证明历史 Job 归属的分析允许 `job_id=NULL`，并必须标记 `is_legacy_import=TRUE`。
- Job、Task、Attempt 各自维护状态，不允许用 Attempt 失败覆盖 Job 状态，也不允许用 Job 状态代替 Task 状态。
- Job 成功必须满足所有必需 Task 成功且最终分析结果已持久化；Job 创建与首个 Task 创建及关联必须在同一事务中完成。
- 用户主动重新分析创建新 Job；系统技术重试沿用原 Job 和 Task，创建新的 Attempt。

---

# 三、全库统一字段规则

## 3.1 主键

**建议冻结：**

所有业务表统一使用 UUID 主键。

字段：

```
id UUID PRIMARY KEY
```

要求：

*   数据库生成 UUID。
*   迁移旧数据时保留 ID 映射关系。
*   不使用自增整数作为新系统的业务主键。
*   不使用业务编号直接充当主键。

业务编号可以单独存在，例如：

*   project\_code
*   test\_point\_code
*   test\_case\_code
*   batch\_number

## 3.2 时间字段

统一采用：

```
TIMESTAMPTZ
```

统一使用 UTC 保存时间。

建议公共字段：

```
created_at
updated_at
deleted_at
```

其中：

| 字段 | 规则 |
| --- | --- |
| created\_at | NOT NULL |
| updated\_at | NOT NULL |
| deleted\_at | 可为空 |

并非所有表都需要 `updated_at` 和 `deleted_at`。

追加式历史表、事件表和审计表应避免引入没有业务意义的可变更新字段。

## 3.3 字段命名

统一使用 snake\_case。

禁止同一概念在不同领域使用不同命名。

例如：

| 概念 | 统一命名 |
| --- | --- |
| 组织 ID | organization\_id |
| 项目 ID | project\_id |
| 用户 ID | user\_id |
| 创建时间 | created\_at |
| 更新时间 | updated\_at |
| 删除时间 | deleted\_at |
| 当前版本 ID | current\_version\_id |
| 版本号 | version\_number |
| 状态 | status |

## 3.4 JSON 字段

建议使用 PostgreSQL `JSONB`。

适用：

*   AI 输入摘要。
*   AI 结构化输出。
*   事件详情。
*   Prompt 变量快照。
*   审计前后快照。
*   模型参数。
*   校验详情。

不适用：

*   需要频繁 JOIN 的核心关系。
*   需要唯一约束的业务字段。
*   需要独立索引和统计的核心状态字段。

原则：关系型数据使用独立字段，动态结构使用 JSONB。

## 3.5 文本字段长度

建议默认：

| 数据类型 | 推荐类型 |
| --- | --- |
| 邮箱 | VARCHAR(320) |
| 用户名 | VARCHAR(100) |
| 组织名称 | VARCHAR(200) |
| 项目名称 | VARCHAR(200) |
| 业务编号 | VARCHAR(100) |
| 状态 | VARCHAR(32) 或 VARCHAR(50) |
| SHA256 | CHAR(64) |
| 文件 MIME | VARCHAR(255) |
| Object Key | TEXT |
| Prompt 内容 | TEXT |
| 需求解析内容 | TEXT |

具体长度必须根据实际业务字段逐项核验，不应全部使用同一个 VARCHAR 长度。

---

# 四、身份与组织规则冻结

涉及表：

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

## 4.1 用户规则

**建议冻结：**

*   email\_normalized 必填。
*   email\_normalized 全局唯一。
*   邮箱保存原始展示值和标准化值。
*   password\_hash 不允许保存明文密码。
*   用户可以处于 active、disabled 等受控状态。
*   删除用户不应级联删除历史审核记录。

唯一约束：

```
UNIQUE (email_normalized)
```

## 4.2 组织规则

*   组织拥有独立 UUID。
*   组织名称不要求全局唯一。
*   组织编码如需唯一，应按业务范围确定。
*   组织归档不等同于物理删除。
*   组织删除不得级联删除业务历史。

## 4.3 Membership 规则

建议：

```
UNIQUE (organization_id, user_id)
```

第一版每个成员只有一个主角色。

多个 Owner 通过多个 membership 角色为 owner 实现。

禁止：

```
UNIQUE (organization_id, role_id)
```

因为这会错误限制一个组织内只能有一个 Owner。

## 4.4 Owner 保护

建议冻结：

1.  一个组织必须始终存在至少一个有效 Owner。
2.  不允许删除或降级最后一个有效 Owner。
3.  Owner 变更必须使用数据库事务。
4.  事务中锁定组织主体记录。
5.  在锁内重新检查有效 Owner 数量。
6.  只有检查通过后才能提交变更。

该规则不使用普通 CHECK 约束实现。

## 4.5 Token 规则

邮箱验证、密码重置和邀请 Token：

*   数据库只保存 Token Hash。
*   Token 原文只在发放时返回。
*   Token 必须有过期时间。
*   Token 使用后必须标记已消费。
*   同一 Token 不允许重复消费。
*   撤销和过期状态必须能够区分。

建议：

```
token_hash
expires_at
consumed_at
revoked_at
created_at
```

具体是否需要 `revoked_at` 取决于各 Token 的业务场景。

---

# 五、项目与需求规则冻结

涉及表：

*   projects
*   requirement\_documents
*   requirement\_document\_versions
*   requirement\_analyses
*   requirement\_question\_resolutions

## 5.1 项目规则

建议：

*   项目必须属于一个组织。
*   项目必须有名称。
*   项目业务编号在组织内唯一。
*   项目归档后不允许创建新的业务数据，具体限制由服务层实现。

建议唯一约束：

```
UNIQUE (organization_id, project_code)
```

如果允许空 project\_code，则应采用部分唯一索引或明确的非空规则。

## 5.2 需求文档规则

*   文档主体与版本分离。
*   文档主体保留当前版本指针。
*   文档内容变化时创建新版本。
*   不允许直接覆盖已经被分析引用的历史版本。
*   版本号在同一文档内递增。

建议：

```
UNIQUE (organization_id, document_id, version_number)
```

## 5.3 需求分析规则

每次分析必须绑定：

*   organization\_id
*   project\_id
*   requirement\_document\_id
*   requirement\_document\_version\_id

同一文档版本允许多次分析。

因此不建议对：

```
organization_id
requirement_document_version_id
```

建立简单唯一约束。

分析记录应保存：

*   分析状态。
*   分析结果。
*   分析输入摘要。
*   AI Task 关联。
*   Prompt 执行快照关联或可追溯标识。
*   创建时间和完成时间。

## 5.4 问题确认记录

建议采用追加式记录。

同一问题可以出现：

*   首次提出。
*   用户确认。
*   用户修正。
*   后续重新确认。

不得直接覆盖原始 AI 分析结果。

问题的稳定标识和问题版本如何定义，需在最终字段字典中明确。

---

# 六、AI Task 与执行记录规则冻结

涉及表：

*   ai\_providers
*   ai\_model\_configs
*   ai\_tasks
*   ai\_task\_attempts
*   ai\_task\_events
*   ai\_usage\_records

## 6.1 AI Task

AI Task 代表一次业务层面的 AI 工作。

建议必填：

*   task\_type
*   status
*   organization\_id（平台级任务例外需明确）
*   input\_snapshot 或 input\_summary
*   idempotency\_key（适用的任务类型）
*   created\_at

业务任务不能与一次 HTTP 请求混为一谈。

## 6.2 Attempt

一个 Task 可以拥有多个 Attempt。

建议：

```
UNIQUE (ai_task_id, attempt_number)
```

attempt\_number 在同一 Task 内递增。

Attempt 保存：

*   开始时间。
*   结束时间。
*   使用的 Provider。
*   使用的 Model。
*   执行状态。
*   错误分类。
*   错误详情摘要。

不允许技术重试时新建一个业务 Task。

## 6.3 Event

AI Task Event 采用追加式记录。

建议：

```
UNIQUE (ai_task_id, sequence_number)
```

sequence\_number 在同一个 Task 内递增。

不允许通过更新旧事件来伪造执行过程。

## 6.4 Usage

每次真实模型调用创建一条 Usage。

建议字段：

*   ai\_task\_id
*   attempt\_id
*   provider\_id
*   model\_config\_id
*   input\_tokens
*   output\_tokens
*   total\_tokens
*   cost\_amount
*   currency
*   duration\_ms
*   request\_id
*   created\_at

要求：

*   金额使用 NUMERIC，不使用浮点数。
*   货币代码统一规范。
*   Token 数值不得为负。
*   duration\_ms 不得为负。
*   attempt\_id 不允许 UNIQUE。

如果同一个 Attempt 调用了多个模型，应分别记录实际调用。

## 6.5 AI 状态

必须分开定义：

*   Task 状态。
*   Attempt 状态。
*   Event 类型。
*   业务批次状态。

不允许让四种状态共享一个未经区分的枚举。

---

# 七、测试点规则冻结

涉及表：

*   test\_point\_batches
*   test\_points
*   test\_point\_histories
*   test\_point\_sources
*   test\_point\_batch\_tasks

## 7.1 测试点主体

建议：

*   测试点必须属于一个项目。
*   测试点主体保存稳定身份和业务编号。
*   内容变化时创建新历史版本。
*   current\_history\_id 必须属于自身测试点。
*   版本号在同一测试点内唯一。

建议：

```
UNIQUE (organization_id, project_id, test_point_id, version_number)
```

## 7.2 测试点来源

已确认：

一个测试点历史版本可以关联多个需求分析来源。

建议：

```
UNIQUE (
    organization_id,
    test_point_history_id,
    requirement_analysis_id
)
```

如果同一需求分析允许多条不同类型的来源关系，需要把来源类型纳入唯一约束。

来源记录必须绑定具体历史版本。

## 7.3 测试点批次

一个批次可以关联多个 AI Task。

关联表：

```
test_point_batch_tasks
```

建议：

```
UNIQUE (organization_id, batch_id, ai_task_id)
```

如果同一个 AI Task 允许在同一批次中承担多个不同角色，则应将 relation\_type 纳入唯一约束：

```
UNIQUE (
    organization_id,
    batch_id,
    ai_task_id,
    relation_type
)
```

具体采用哪一种，需结合实际批次执行流程确认。

---

# 八、测试用例规则冻结

涉及表：

*   test\_case\_generation\_batches
*   test\_case\_batch\_points
*   test\_case\_generation\_batch\_tasks
*   test\_case\_candidates
*   test\_case\_versions
*   test\_case\_validations
*   test\_case\_review\_records
*   test\_case\_manual\_reviews
*   test\_case\_review\_confirmations

## 8.1 批次选点

每条选点记录必须保存：

*   test\_point\_id
*   test\_point\_history\_id
*   point\_content\_snapshot

同一个批次内，同一个测试点主体最多只能出现一条选点记录；该记录必须绑定且只能绑定一个历史版本，不允许同一测试点的不同历史版本同时进入一个批次。

数据库唯一约束统一为：

```
UNIQUE (
    organization_id,
    batch_id,
    test_point_id
)
```

该约束按测试点主体 ID 去重，而不是按历史版本 ID 去重。

## 8.2 批次与 AI Task

使用：

```
test_case_generation_batch_tasks
```

不使用通用多态关联表。

建议唯一性：

```
UNIQUE (
    organization_id,
    batch_id,
    ai_task_id,
    relation_type
)
```

该设计允许同一个 AI Task 在同一批次承担不同角色。

如果业务禁止这种情况，可进一步收紧唯一约束。

## 8.3 候选主体与版本

建议：

```
UNIQUE (
    organization_id,
    project_id,
    candidate_id,
    version_number
)
```

候选主体 current\_version\_id 必须引用属于自身的版本。

所有版本不可覆盖。

## 8.4 Python 校验

每次校验绑定：

*   test\_case\_version\_id
*   validator\_type
*   status
*   result
*   created\_at

同一个版本可以有多次校验。

不应对 test\_case\_version\_id 单独设置 UNIQUE。

## 8.5 AI Reviewer 审核

每条审核记录绑定精确用例版本。

同一版本可以存在多条审核记录。

建议保存：

*   reviewer\_type
*   reviewer\_model
*   review\_status
*   review\_result
*   created\_at

是否允许同一 Reviewer 对同一版本重复审核，需要业务冻结。

## 8.6 人工审核

建议采用追加式记录。

人工审核必须保留：

*   reviewer\_user\_id。
*   test\_case\_version\_id。
*   review\_result。
*   review\_comment。
*   created\_at。

旧数据没有审核人时，不允许伪造 reviewer\_user\_id。

## 8.7 Reviewer 确认

Reviewer 确认必须绑定对应的 AI Reviewer 审核记录。

必须确保：

*   确认记录引用的审核记录存在。
*   确认记录引用的用例版本一致。
*   审核记录与确认记录的候选归属一致。

是否允许多人确认暂不冻结。

---

# 九、文件存储规则冻结

涉及表：

*   stored\_files
*   file\_storage\_objects
*   file\_attachments
*   file\_storage\_configs

## 9.1 文件主体

建议保存：

*   original\_filename
*   mime\_type
*   size\_bytes
*   sha256
*   organization\_id
*   status
*   created\_at

SHA256 用于文件完整性和内容识别。

是否允许相同组织重复上传相同内容，需要业务决定。

不能默认将 SHA256 设置为全局唯一，因为同一文件内容可能被不同组织独立上传，权限和生命周期也不同。

## 9.2 物理存储对象

一个逻辑文件可以对应多个物理对象。

建议：

```
UNIQUE (storage_config_id, bucket, object_key)
```

同一个文件的多个物理副本需要有明确的主副本规则。

同一文件在同一时间只能有一个有效主副本，建议通过部分唯一索引实现。

## 9.3 文件附件

允许一个文件关联多个业务对象。

多态附件关系必须由服务层验证目标对象存在及组织一致。

需求文档源文件建议使用明确外键，而不是仅依赖多态附件。

## 9.4 删除与清理

建议流程：

```
文件逻辑删除
    ↓
标记待清理
    ↓
检查业务引用
    ↓
检查物理副本
    ↓
延迟清理
    ↓
删除物理对象
    ↓
记录清理结果
```

**已确认规则（覆盖本节早期建议）：** 文件默认延迟删除 7 天（604800 秒），并支持配置；删除请求创建时固化期限快照，后续配置变更不追溯修改既有截止时间。

---

# 十、Prompt 规则冻结

涉及表：

*   ai\_prompt\_templates
*   ai\_prompt\_versions
*   ai\_prompt\_variables
*   ai\_prompt\_execution\_snapshots

## 10.1 模板规则

*   平台可以提供默认模板。
*   组织可以创建自己的模板或覆盖默认模板。
*   模板场景必须明确。
*   模板主体不直接保存所有历史内容。

## 10.2 版本规则

*   已发布版本不可修改。
*   新内容通过新版本保存。
*   回滚通过重新发布历史版本或调整发布指针实现。
*   历史执行必须引用原始 Prompt 版本。

## 10.3 Snapshot 规则

Snapshot 必须能够追溯：

*   Prompt 模板。
*   Prompt 版本。
*   输入摘要。
*   有效参数。
*   执行场景。
*   关联 AI Task / Attempt。

敏感信息不得写入 Snapshot。

## 10.4 技术重试

普通技术重试：

*   复用原 Prompt 版本。
*   复用原始输入快照。
*   复用原有效参数。
*   不创建新的业务 Prompt 版本。

用户主动重新生成：

*   创建新的业务执行记录。
*   保存新的输入快照。
*   根据实际发布规则确定 Prompt 版本。

## 10.5 需要进一步确认

必须明确：

1.  同一 Attempt 是否允许多个不同 Prompt Snapshot。
2.  多个 Attempt 是否允许共享同一个 Snapshot。
3.  如果共享，是否保留每次 Attempt 的执行引用。
4.  用户主动重新生成是否一定创建新 AI Task，还是仅创建新的 Attempt。

建议区分“技术重试”和“用户主动重新生成”，不能只根据 Attempt 数量判断。

---

# 十一、审计与系统配置规则冻结

涉及表：

*   audit\_logs
*   organization\_settings
*   user\_preferences
*   system\_settings

## 11.1 审计日志

建议：

*   追加式写入。
*   不允许普通 UPDATE。
*   不允许普通 DELETE。
*   organization\_id 可以为空，用于平台级事件。
*   actor\_user\_id 可以为空，用于系统任务。
*   保存 action、resource\_type、resource\_id。
*   根据安全需求保存 before\_snapshot 和 after\_snapshot。

## 11.2 组织配置

建议：

```
UNIQUE (organization_id, setting_key)
```

组织级配置不能跨组织读取或修改。

## 11.3 用户偏好

建议：

```
UNIQUE (user_id, preference_key)
```

主题：

```
system
light
dark
```

默认 system。

用户偏好不能覆盖安全策略和计费规则。

## 11.4 系统配置

建议：

```
UNIQUE (setting_key)
```

Secret 必须加密或通过外部 Secret 管理服务引用。

不得在普通配置查询接口中返回密钥明文。

---

# 十二、建议冻结的数据库约束

## 12.1 通用 CHECK

建议：

*   金额不得为负数。
*   Token 数量不得为负数。
*   文件大小不得为负数。
*   版本号必须大于零。
*   Attempt 编号必须大于零。
*   sequence\_number 必须大于零。
*   结束时间不得早于开始时间。
*   Token 过期时间必须晚于创建时间。
*   组织状态和业务状态必须符合受控枚举。

## 12.2 通用 UNIQUE

建议：

| 表 | 唯一约束 |
| --- | --- |
| users | email\_normalized |
| memberships | organization\_id + user\_id |
| role\_permissions | role\_id + permission\_id |
| projects | organization\_id + project\_code |
| requirement\_document\_versions | document\_id + version\_number |
| ai\_task\_attempts | ai\_task\_id + attempt\_number |
| ai\_task\_events | ai\_task\_id + sequence\_number |
| test\_point\_histories | test\_point\_id + version\_number |
| test\_point\_sources | history\_id + analysis\_id（必要时加 source\_type） |
| test\_case\_versions | candidate\_id + version\_number |
| test\_case\_batch\_points | batch\_id + history\_id |
| organization\_settings | organization\_id + setting\_key |
| user\_preferences | user\_id + preference\_key |
| system\_settings | setting\_key |

以上是约束方向，最终 DDL 应将租户字段纳入需要跨租户隔离的复合唯一键和复合外键。

---

# 十三、必须采用的复合外键规则

以下关系不得只依赖简单 ID 外键：

| 业务关系 | 必须保证 |
| --- | --- |
| 文档当前版本 | 版本属于当前文档 |
| 测试点当前历史 | 历史属于当前测试点 |
| 候选当前版本 | 版本属于当前候选 |
| 测试点来源 | 历史版本与需求分析组织一致 |
| 批次选点 | 历史版本属于正确项目 |
| 测试用例候选 | 候选属于正确批次和项目 |
| 测试用例审核 | 审核记录与版本一致 |
| Reviewer 确认 | 确认与审核记录对应 |
| AI Attempt | Task 与组织归属一致 |
| AI Usage | Attempt、Task、模型和 Provider 一致 |

如果 PostgreSQL 的复合外键需要父表具有复合 UNIQUE，则必须先创建对应的唯一约束。

---

# 十四、当前仍待用户确认的业务决策

以下事项是进入最终 DDL 前最需要收口的内容。

| 编号 | 问题 | 推荐默认值 |
| --- | --- | --- |
| D-001 | 一个成员是否允许多个角色 | 第一版一个主角色 |
| D-002 | 测试用例批次是否允许同一测试点不同历史版本同时入批 | **已确认：不允许；同一测试点主体在同一批次最多只能选择一个版本** |
| D-003 | 同一批次同一个 AI Task 是否允许不同 relation\_type | 允许 |
| D-004 | 同一版本是否允许多次 AI Reviewer 审核 | 允许，追加记录 |
| D-005 | 同一版本是否允许多次人工审核 | 允许，追加记录 |
| D-006 | Reviewer 是否允许多人确认 | 允许，但需要明确确认规则 |
| D-007 | 人工修改后是否自动触发 Python 校验 | 建议自动触发 |
| D-008 | 新版本待审核时，候选主体状态如何显示 | 显示最新版本待审核 |
| D-009 | 是否允许未审核通过的版本发布 | 默认不允许 |
| D-010 | 一个 Attempt 是否允许多个 Prompt Snapshot | 已由 MERGE-01 冻结：每个 Prompt-managed Attempt 恰有一条独立 Snapshot 行 |
| D-011 | 多个 Attempt 是否可以复用一个 Prompt Snapshot | 允许，通过 source\_snapshot\_id 或引用关系表达 |
| D-012 | 用户主动重新生成是否创建新的 AI Task | 建议创建新的业务 Task |
| D-013 | 同一组织是否允许重复上传相同 SHA256 文件 | 允许，独立逻辑文件 |
| D-014 | 文件删除延迟 | 建议默认 24 小时 |
| D-015 | 组织级 Provider 是否允许覆盖平台级配置 | 允许，但必须遵守平台安全策略 |
| D-016 | 项目和组织是否支持软删除 | 支持，历史数据保留 |

---


### 14.1 历史决策项状态校正（以已确认记录为准）

本表原始 D-001～D-016 是早期决策草案，部分内容已被后续用户确认和领域专项设计覆盖。不得继续将旧建议视为当前有效规则：

| 编号 | 当前有效结论 | 当前状态/边界 |
|---|---|---|
| D-001 | 一个 Membership 只有一个主角色 | 已确认；不得据此限制一个组织只能有一个 Owner |
| D-002 | 同一测试用例批次中，同一测试点主体最多选一个历史版本 | 已确认；唯一约束为 `(organization_id, batch_id, test_point_id)` |
| D-004/D-005 | 测试点版本的 AI Reviewer 与人工审核允许追加历史记录 | 测试点领域已明确；测试用例领域必须按 0005 独立规则实施，不得跨域推定所有审核策略相同 |
| D-006 | 测试点多人 Reviewer 确认采用固定轮次、全员 approved 才通过 | 测试点领域已确认；测试用例 Reviewer 确认的参与者/轮次/撤销规则仍待冻结 |
| D-007 | 人工修改测试点后自动创建新版本并同事务入队 Python Validator | 测试点领域已确认；测试用例人工修改触发规则仍按 0005 待决项处理 |
| D-008 | 测试用例候选主体状态的派生规则 | 仍待冻结；不得把候选 status 当作版本审核/校验状态 |
| D-009 | 测试点版本发布资格按项目审核策略实时派生并 fail-closed | 已确认；不代表测试用例领域已定义发布资格或发布动作 |
| D-010/D-011 | Prompt Snapshot 与 Attempt 的基数及重试复用关系 | 仍待冻结；0007 DDL 的 UNIQUE(attempt_id) 与共享原始快照的表达存在冲突，阻断最终冻结 |
| D-012 | 用户主动重新生成创建新的业务 AI Task；技术重试沿用原 Task 并追加 Attempt | 已确认；主动重新生成来源链必须持久化 |
| D-014 | 文件默认延迟删除 7 天，可配置 | 已确认；删除时固化期限快照，不追溯既有删除请求 |
| D-015 | 平台 Provider/Prompt 与组织级覆盖、复制、升级优先级 | 仍待冻结；按 0003/0007 的作用域规则分别确认，不能用早期“允许覆盖”概括所有资源 |
| D-013/D-016 | 相同 SHA256 文件去重策略、项目/组织软删除完整策略 | 当前资料不足以视为已确认；保持待核验/待冻结，不自动推导 |

### 14.2 全库表数量基线修订

本文件早期版本中的 48 张、47 张目标表数量已过期。当前基线为 **54 张**：0001～0008 分别为 10、6、6、11、9、4、4、4 张。0004 的第 11 张表为 `ai_task_regeneration_sources`。旧数字仅可用于解释历史修订过程，不得用于当前 DDL/Alembic 验收。

# 十五、DDL 生成前验收清单

## 15.1 结构验收

- [ ] 54 张目标表名称和职责已确认。
- [ ] 所有字段名称已统一。
- [ ] 所有字段类型已确认。
- [ ] 所有必填字段已确认。
- [ ] 所有 NULL 规则已确认。
- [ ] 所有默认值已确认。
- [ ] 所有 UNIQUE 已确认。
- [ ] 所有 CHECK 已确认。
- [ ] 所有 FK 已确认。
- [ ] 所有复合 FK 已确认。
- [ ] 所有索引已确认。

## 15.2 业务验收

- [ ] 多 Owner 规则已落实。
- [ ] 多需求来源规则已落实。
- [ ] 批次与 AI Task 一对多规则已落实。
- [ ] Attempt 技术重试规则已落实。
- [ ] 测试点历史不可覆盖规则已落实。
- [ ] 测试用例版本不可覆盖规则已落实。
- [ ] 审核精确版本绑定规则已落实。
- [ ] Prompt 快照复用规则已落实。
- [ ] Usage 每次真实调用一条规则已落实。
- [ ] 文件删除和清理规则已落实。
- [ ] 多租户隔离规则已落实。

## 15.3 迁移验收

- [ ] 旧 SQLite 16 张表已完成真实盘点。
- [ ] 旧表字段和约束已导出。
- [ ] 旧数据量已统计。
- [ ] 旧数据主键映射方案已确定。
- [ ] 文件迁移映射已确认。
- [ ] 历史版本缺失问题已确认。
- [ ] 旧数据异常处理规则已确认。
- [ ] 迁移失败回滚策略已确认。
- [ ] 迁移后数据校验 SQL 已准备。

## 15.4 Alembic 验收

- [ ] 8 个领域 revision 已确认。
- [ ] 多父 revision 依赖已确认。
- [ ] 循环 FK 分阶段创建。
- [ ] 种子数据迁移策略已确认。
- [ ] downgrade 策略已确认。
- [ ] 空数据库建库测试计划已准备。
- [ ] 旧数据迁移测试计划已准备。

---

# 十六、本阶段结论

前九部分已经建立了 V2.0 数据库目标架构。

本阶段进一步将关键业务规则整理为：

1.  已确认规则。
2.  建议冻结规则。
3.  待用户确认规则。
4.  数据库约束规则。
5.  服务层事务规则。
6.  历史数据保护规则。
7.  DDL 生成前验收规则。

目前不建议直接进入生产 DDL 编写，原因是仍存在部分需要用户明确的业务规则，以及旧 SQLite 数据库尚需真实结构盘点的问题。

**本阶段状态：业务规则已整理，尚待最终确认。**

下一阶段：

**第十一部分：旧 SQLite 数据库结构与数据迁移审计。**

这一阶段需要以真实旧数据库为依据，确认 16 张旧表的完整名称、字段、主外键、索引、记录数量、数据质量及其到当前 54 张新表的映射。

在真实旧库完成盘点前，不会虚构旧表名称或迁移映射。

## MERGE-02 权威矩阵引用

全库 54 张表的组织/项目/父子资源复合外键、平台 NULL-safe 作用域、候选键、删除策略和迁移依赖统一见字段字典第十一部分《全库多租户复合外键与租户作用域矩阵（MERGE-02）》。本文件的早期通用规则作为历史背景保留；如有冲突，以已核验的领域 DDL 与第十一部分矩阵为当前工作基线，未完成 PostgreSQL 验收前不视为最终冻结。
