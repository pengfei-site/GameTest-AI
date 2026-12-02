# 第九部分：最终 ER 关系核验与跨领域外键依赖审查
## 第九部分：最终 ER 关系核验与跨领域外键依赖审查

**文档性质：** 全库 ER 关系审查与外键依赖核验  
**目标数据库：** PostgreSQL  
**目标表数量：** 54 张  
**迁移框架：** Alembic  
**当前阶段：** 设计审查，不执行 DDL、不修改代码、不操作 GitHub。

---

# 一、审查目标

前八部分已经分别完成了数据库领域设计、字段规范、迁移基线和数据质量规则。

本阶段不再孤立地审查某一张表，而是从整个系统的业务链路出发，验证 54 张目标表之间的关系。

本阶段需要回答以下问题：

1.  每条业务链路是否具有完整的主体、历史和关联记录？
2.  每个外键是否能够保证记录属于正确的组织和项目？
3.  是否存在无法通过普通外键保证的数据一致性？
4.  是否存在循环外键或迁移依赖冲突？
5.  AI Task、Attempt、Prompt Snapshot 和 Usage 之间的关系是否合理？
6.  文件元数据、物理存储对象和业务附件是否分离正确？
7.  测试点、需求分析和测试用例之间是否保留完整来源链路？
8.  多个 Owner、多个需求来源、一个批次关联多个 AI Task 的规则是否得到落实？
9.  删除父记录时，是否会意外破坏历史数据？
10.  54 张表是否具备进入最终 DDL 设计的条件？

---

# 二、54 张目标表完整清单

## 2.1 身份、组织与权限领域：10 张

| 序号 | 表名 | 主要职责 |
| --- | --- | --- |
| 1 | users | 用户主体 |
| 2 | organizations | 组织主体 |
| 3 | roles | 角色目录 |
| 4 | permissions | 权限目录 |
| 5 | memberships | 用户组织成员关系 |
| 6 | role\_permissions | 角色权限关系 |
| 7 | user\_sessions | 用户登录会话 |
| 8 | email\_verification\_tokens | 邮箱验证令牌 |
| 9 | password\_reset\_tokens | 密码重置令牌 |
| 10 | organization\_invitations | 组织邀请 |

## 2.2 项目与需求领域：6 张

| 序号 | 表名 | 主要职责 |
| --- | --- | --- |
| 11 | projects | 项目主体 |
| 12 | requirement\_documents | 需求文档主体 |
| 13 | requirement\_document\_versions | 需求文档版本 |
| 14 | requirement\_analysis\_jobs | 需求分析业务 Job |
| 15 | requirement\_analyses | 需求分析结果 |
| 16 | requirement\_question\_resolutions | 需求问题确认记录 |

## 2.3 AI 平台与任务领域：6 张

| 序号 | 表名 | 主要职责 |
| --- | --- | --- |
| 17 | ai\_providers | AI 服务提供商 |
| 18 | ai\_model\_configs | AI 模型配置 |
| 19 | ai\_tasks | AI 业务任务 |
| 20 | ai\_task\_attempts | AI 任务执行尝试 |
| 21 | ai\_task\_events | AI 任务事件 |
| 22 | ai\_usage\_records | AI 模型调用用量 |

## 2.4 测试点领域：11 张

| 序号 | 表名 | 主要职责 |
| --- | --- | --- |
| 23 | test_point_batches | 测试点生成批次 |
| 24 | test_points | 测试点主体 |
| 25 | test_point_histories | 测试点历史版本 |
| 26 | test_point_sources | 测试点需求分析来源 |
| 27 | test_point_batch_tasks | 测试点批次与 AI Task 关联 |
| 28 | test_point_review_records | 测试点历史版本 AI Reviewer 审核记录 |
| 29 | test_point_manual_reviews | 测试点历史版本人工审核记录 |
| 30 | test_point_reviewer_confirmations | AI Reviewer 多人确认记录 |
| 31 | test_point_validations | 测试点历史版本 Python Validator 校验记录 |
| 32 | test_point_version_statuses | 测试点历史版本审核与质量校验状态汇总 |
| 33 | ai_task_regeneration_sources | 主动重新生成来源 Task、批次和测试点历史版本关系 |

## 2.5 测试用例领域：9 张

| 序号 | 表名 | 主要职责 |
| --- | --- | --- |
| 34 | test\_case\_generation\_batches | 测试用例生成批次 |
| 35 | test\_case\_batch\_points | 批次选点 |
| 36 | test\_case\_generation\_batch\_tasks | 用例批次与 AI Task 关联 |
| 37 | test\_case\_candidates | 测试用例候选主体 |
| 38 | test\_case\_versions | 测试用例版本 |
| 39 | test\_case\_validations | 测试用例校验记录 |
| 40 | test\_case\_review\_records | AI Reviewer 审核记录 |
| 41 | test\_case\_manual\_reviews | 人工审核记录 |
| 42 | test\_case\_review\_confirmations | Reviewer 确认记录 |

## 2.6 文件存储领域：4 张

| 序号 | 表名 | 主要职责 |
| --- | --- | --- |
| 43 | stored\_files | 文件逻辑元数据 |
| 44 | file\_storage\_objects | 文件物理存储对象 |
| 45 | file\_attachments | 文件业务附件关系 |
| 46 | file\_storage\_configs | 文件存储配置 |

## 2.7 AI Prompt 领域：4 张

| 序号 | 表名 | 主要职责 |
| --- | --- | --- |
| 47 | ai\_prompt\_templates | Prompt 模板主体 |
| 48 | ai\_prompt\_versions | Prompt 不可变版本 |
| 49 | ai\_prompt\_variables | Prompt 变量定义 |
| 50 | ai\_prompt\_execution\_snapshots | Prompt 执行快照 |

## 2.8 审计与系统配置领域：4 张

| 序号 | 表名 | 主要职责 |
| --- | --- | --- |
| 51 | audit\_logs | 操作审计日志 |
| 52 | organization\_settings | 组织配置 |
| 53 | user\_preferences | 用户偏好 |
| 54 | system\_settings | 平台系统配置 |

**合计：54 张目标表。**

---

# 三、全库核心 ER 关系总览

## 3.1 身份与组织关系

```
erDiagram
    USERS ||--o{ MEMBERSHIPS : joins
    ORGANIZATIONS ||--o{ MEMBERSHIPS : contains
    ROLES ||--o{ MEMBERSHIPS : assigns
    ROLES ||--o{ ROLE_PERMISSIONS : grants
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : defines
    USERS ||--o{ USER_SESSIONS : owns
    USERS ||--o{ EMAIL_VERIFICATION_TOKENS : verifies
    USERS ||--o{ PASSWORD_RESET_TOKENS : resets
    ORGANIZATIONS ||--o{ ORGANIZATION_INVITATIONS : invites
    USERS o|--o{ ORGANIZATION_INVITATIONS : invites
```

关系说明：

*   一个用户可以加入多个组织。
*   一个组织可以拥有多个成员。
*   一个成员在同一组织中第一版只有一个主角色。
*   同一组织允许多个 Owner。
*   角色和权限通过 `role_permissions` 建立多对多关系。
*   用户会话和认证令牌独立保存。
*   组织邀请在接受之前不必然对应有效 membership。

### 必须落实的约束

`memberships`：

*   UNIQUE(organization\_id, user\_id)。
*   外键分别指向组织、用户和角色。
*   Owner 数量不得被限制为 1。
*   删除或降级最后一个有效 Owner 时必须进行事务级保护。

不能仅依赖普通 CHECK 约束实现最后一个 Owner 的保护，因为该规则涉及同一组织的多行记录。

建议在事务中锁定组织记录，再检查 Owner 数量并执行角色变更。

---

## 3.2 项目与需求关系

```
erDiagram
    ORGANIZATIONS ||--o{ PROJECTS : owns
    PROJECTS ||--o{ REQUIREMENT_DOCUMENTS : contains
    REQUIREMENT_DOCUMENTS ||--o{ REQUIREMENT_DOCUMENT_VERSIONS : versions
    REQUIREMENT_DOCUMENTS ||--o| REQUIREMENT_ANALYSES : current_analysis
    REQUIREMENT_DOCUMENTS ||--o{ REQUIREMENT_ANALYSIS_JOBS : analyzed_document
    REQUIREMENT_DOCUMENT_VERSIONS ||--o{ REQUIREMENT_ANALYSIS_JOBS : analyzed_version
    REQUIREMENT_ANALYSIS_JOBS ||--o{ AI_TASKS : schedules
    REQUIREMENT_ANALYSIS_JOBS ||--o| REQUIREMENT_ANALYSES : produces
    REQUIREMENT_DOCUMENT_VERSIONS ||--o{ REQUIREMENT_ANALYSES : analyzed
    REQUIREMENT_ANALYSES ||--o{ REQUIREMENT_QUESTION_RESOLUTIONS : resolves
```

关系说明：

*   一个组织可以有多个项目。
*   一个项目可以有多个需求文档。
*   一个需求文档可以有多个版本。
*   一次需求分析业务流程由独立的 `requirement_analysis_jobs` 表示，固定绑定一个需求文档主体和具体版本。
*   每个需求文档主体通过 `current_analysis_id` 指向当前有效分析；该指针与 `current_version_id` 独立。
*   同一文档主体下成功完成的分析按 `completion_sequence` 排序；每次成功完成在文档行锁保护下递增序号并更新当前指针。
*   失败、取消、未完成分析不参与当前指针切换；上传新文档版本也不清空已有当前分析。

*   一个 Job 可以关联多个 AI Task；需求分析 Task 通过 `ai_tasks.requirement_analysis_job_id` 专用外键关联，且 Task 与 Job 必须属于同一组织、同一项目。
*   一个 Job 最多产生一条最终 `requirement_analyses` 结果；分析结果通过 `requirement_analyses.job_id` 关联 Job。新建分析必须绑定 Job；仅无法从旧数据证明关联的历史导入记录允许不绑定，并标记 legacy。
*   AI Task 的技术重试通过 `ai_task_attempts` 追加 Attempt，不创建新的 Job 或 Task。
*   一个需求分析结果可以产生多个待确认问题。
*   问题确认记录应保留历史，不覆盖原始分析结果。

### 关键外键

`requirement_documents.current_version_id` 必须确保当前版本属于自身文档。

不能只使用：

```
current_version_id -> requirement_document_versions.id
```

建议采用复合外键：

```
requirement_document_versions:
UNIQUE(organization_id, document_id, id)

requirement_documents:
FOREIGN KEY (
    organization_id,
    id,
    current_version_id
)
REFERENCES requirement_document_versions (
    organization_id,
    document_id,
    id
)
```

具体列名和约束命名以最终字段字典为准。

这样可以防止文档 A 的 current\_version\_id 错误引用文档 B 的版本。

### 需求分析的版本绑定

`requirement_analyses` 必须引用：

*   organization\_id
*   project\_id
*   requirement\_document\_id
*   requirement\_document\_version\_id

并确保这几个归属关系一致。

不能允许一个项目的需求分析引用另一个项目的文档版本。

`requirement_documents.current_analysis_id` 也必须绑定同一文档主体：

```
FOREIGN KEY (
    organization_id,
    project_id,
    id,
    current_analysis_id
)
REFERENCES requirement_analyses(
    organization_id,
    project_id,
    document_id,
    id
)
```

`requirement_analyses` 需要提供对应的复合唯一键 `(organization_id, project_id, document_id, id)`。

---

## 3.3 AI Task 与执行记录关系

```
erDiagram
    REQUIREMENT_ANALYSIS_JOBS ||--o{ AI_TASKS : owns
    AI_PROVIDERS ||--o{ AI_MODEL_CONFIGS : provides
    AI_PROVIDERS ||--o{ AI_TASK_ATTEMPTS : executes
    AI_MODEL_CONFIGS ||--o{ AI_TASK_ATTEMPTS : uses
    AI_TASKS ||--o{ AI_TASK_ATTEMPTS : retries
    AI_TASKS ||--o{ AI_TASK_EVENTS : emits
    AI_TASK_ATTEMPTS ||--o{ AI_TASK_EVENTS : produces
    AI_TASK_ATTEMPTS ||--o{ AI_USAGE_RECORDS : consumes
    AI_MODEL_CONFIGS ||--o{ AI_USAGE_RECORDS : records
```

### 关键业务规则

一个 AI Task 可以有多个 Attempt。

例如：

```
AI Task #100
├── Attempt #1：请求超时
├── Attempt #2：模型返回异常
└── Attempt #3：执行成功
```

三次技术执行仍属于同一个 AI Task。

不能因为技术重试就创建三个新的业务 Task。

### Usage 关系

一个 Attempt 可以产生多条真实模型调用记录。

例如：

```
Attempt #3
├── 模型调用 #1：需求分析
├── 模型调用 #2：结果补充
└── 模型调用 #3：Reviewer 检查
```

因此：

*   `ai_usage_records.attempt_id` 不得设置 UNIQUE。
*   每一次真实模型调用独立记录。
*   Token、费用、耗时和模型信息按调用记录保存。
*   不能将一个 Attempt 的全部调用压缩成一条无法追溯的用量记录。

### Provider 与 Model 一致性

`ai_task_attempts` 和 `ai_usage_records` 中如果同时记录 Provider 与 Model，必须保证 Model 确实属于对应 Provider。

建议使用复合唯一键：

```
ai_model_configs:
UNIQUE(organization_id, provider_id, id)
```

对于组织级模型配置，应验证组织归属一致。

平台级模型配置的 organization\_id 为 NULL 时，需要额外设计平台级资源的引用规则，不能直接套用普通复合外键并假定 NULL 可以提供完整隔离。

---

# 四、测试点领域关系核验

## 4.1 测试点 ER 关系

```
erDiagram
    PROJECTS ||--o{ TEST_POINT_BATCHES : owns
    PROJECTS ||--o{ TEST_POINTS : contains
    TEST_POINT_BATCHES ||--o{ TEST_POINTS : generates
    TEST_POINTS ||--o{ TEST_POINT_HISTORIES : versions
    TEST_POINT_HISTORIES ||--|| TEST_POINT_VERSION_STATUSES : has_status
    TEST_POINT_HISTORIES ||--o{ TEST_POINT_SOURCES : has_sources
    REQUIREMENT_ANALYSES ||--o{ TEST_POINT_SOURCES : originates
    TEST_POINT_BATCHES ||--o{ TEST_POINT_BATCH_TASKS : schedules
    AI_TASKS ||--o{ TEST_POINT_BATCH_TASKS : executes
```

## 4.2 多需求分析来源

已确认规则：

**一个测试点历史版本可以关联多个需求分析来源。**

例如：

```
测试点 TP-001
└── History V3
    ├── Requirement Analysis A
    ├── Requirement Analysis B
    └── Requirement Analysis C
```

必须通过 `test_point_sources` 实现。

不能在 `test_points` 中只设置一个 `requirement_analysis_id`，否则无法表达多来源。

来源关系绑定的是：

*   test\_point\_history\_id
*   requirement\_analysis\_id

而不是仅绑定 test\_point\_id。

这样历史版本的来源不会因为测试点后续修改而丢失。

## 4.3 测试点批次与 AI Task

一个测试点批次允许关联多个 AI Task。

```
Test Point Batch #1
├── AI Task #1：需求解析
├── AI Task #2：测试点生成
└── AI Task #3：AI Review
```

使用：

`test_point_batch_tasks`

不使用通用多态关系表。

必须区分：

*   批次状态。
*   AI Task 状态。
*   批次与 Task 的关联状态。
*   测试点生成结果状态。

这四者不能混用。



## 4.5 测试点历史版本审核关系（P1-03 / P1-04 / P1-05）

- test_point_histories 1:N test_point_review_records：每次 AI Reviewer 执行新增记录，审核记录必须绑定具体历史版本。
- test_point_histories 1:N test_point_manual_reviews：每次人工审核新增记录，审核记录必须绑定具体历史版本。
- test_point_review_records 1:N test_point_reviewer_confirmations：一条 AI Reviewer 审核结果可发起多个确认轮次；confirmation_round_id 区分轮次，每个被指定 Reviewer 在该轮一条记录。
- 三张表均位于 0004 测试点领域。0005 的测试用例审核表仍绑定 test_case_versions，不跨领域复用。
- Reviewer 确认轮次必须在单事务中写入完整指定人员集合，集合提交后固定；全部 approved 才通过，任意 rejected 不通过，存在 pending 则待确认，空集合不得通过。
- 外键必须包含 organization_id、project_id、test_point_id 和目标历史/审核记录 ID，防止跨组织、跨项目或跨测试点引用。

## 4.6 测试点版本 Python Validator 校验关系（P1-06）

- test_point_histories 1:N test_point_validations：一个测试点历史版本可有多个校验轮次；每个轮次可有多个执行尝试。
- 每条 test_point_validations 必须通过 organization_id、project_id、test_point_id、test_point_history_id 复合外键绑定同一历史版本。
- validation_group_id 聚合一次校验请求及其系统重试；attempt_number 标识尝试序号；retry_of_validation_id 指向同轮次上一尝试。
- 人工保存新版本与首条 queued 校验记录在同一事务内提交；Worker 事务提交后通过行锁与 SKIP LOCKED 领取。
- trigger_event_id 对保存事件提供幂等；每次系统重试追加一条记录，不覆盖失败尝试。
- 只有该版本最新 validation_group_id 的最终状态为 passed，才表示版本校验通过。新版本不得继承旧版本的通过结果。

## 4.7 测试点历史版本状态汇总（P1-07）

- `test_point_histories` 1:1 `test_point_version_statuses`：每个历史版本恰有一条状态汇总；状态表通过组织、项目、测试点和历史版本复合外键绑定版本，并以 `UNIQUE (organization_id, test_point_history_id)` 防止重复。
- 状态表维护 validation_status、ai_review_status、reviewer_confirmation_status、manual_review_status 四个维度；AI Reviewer 原始 decision 与多人确认结果分开表达；状态枚举、计算规则及并发更新约束以 0004 第十二章为准。
- `test_points.current_history_id` 关联当前版本的状态行，主体展示当前版本状态；历史版本展示自身状态。新版本不继承旧状态。
- 状态行与新版本在同一事务创建；审核/校验明细与状态投影在同一事务更新。状态行可由明细记录重建。
- 状态汇总不承载发布状态或发布资格；P1-08 单独处理。
- 手动重新校验创建新 validation_group_id；旧轮次保留。无法证明历史校验数据绑定具体测试点版本时执行空迁移。

## 4.8 测试点当前历史版本

`test_points.current_history_id` 必须引用属于自身的历史版本；主体当前状态展示通过该指针关联 `test_point_version_statuses`，历史版本状态则直接按自身 history ID 查询。

建议复合外键：

```
test_point_histories:
UNIQUE(organization_id, project_id, test_point_id, id)

test_points:
FOREIGN KEY (
    organization_id,
    project_id,
    id,
    current_history_id
)
REFERENCES test_point_histories (
    organization_id,
    project_id,
    test_point_id,
    id
)
```

这样可以防止当前历史版本指向其他测试点。

---

# 五、测试用例领域关系核验

## 5.1 测试用例 ER 关系

```
erDiagram
    PROJECTS ||--o{ TEST_CASE_GENERATION_BATCHES : owns
    TEST_CASE_GENERATION_BATCHES ||--o{ TEST_CASE_BATCH_POINTS : selects
    TEST_POINT_HISTORIES ||--o{ TEST_CASE_BATCH_POINTS : snapshots
    TEST_CASE_GENERATION_BATCHES ||--o{ TEST_CASE_GENERATION_BATCH_TASKS : schedules
    AI_TASKS ||--o{ TEST_CASE_GENERATION_BATCH_TASKS : executes
    TEST_CASE_BATCH_POINTS ||--o{ TEST_CASE_CANDIDATES : produces
    TEST_CASE_CANDIDATES ||--o{ TEST_CASE_VERSIONS : versions
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_VALIDATIONS : validates
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_REVIEW_RECORDS : reviews
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_MANUAL_REVIEWS : manual_reviews
    TEST_CASE_REVIEW_RECORDS ||--o{ TEST_CASE_REVIEW_CONFIRMATIONS : confirms
```

## 5.2 批次选点必须保存快照

`test_case_batch_points` 不能只保存 test\_point\_id。

至少应保存：

*   test\_point\_id
*   test\_point\_history\_id
*   point\_content\_snapshot

**P1-02 唯一性约束：** 同一 `organization_id + batch_id + test_point_id` 只能有一条选点记录；一个批次内同一测试点主体最多选择一个历史版本。唯一约束不能只按 `test_point_history_id` 建立，否则同一测试点的两个历史版本仍可同时进入一个批次。

原因：

测试点在用例生成之后可能继续修改。

如果只保存 test\_point\_id，未来无法确定生成测试用例时实际使用的是哪一版测试点内容。

## 5.3 批次与 AI Task 的关系

一个测试用例生成批次可以关联多个 AI Task。

```
Test Case Batch #1
├── AI Task #1：候选生成
├── AI Task #2：候选补充
├── AI Task #3：AI Reviewer
└── AI Task #4：批次结果整理
```

使用：

`test_case_generation_batch_tasks`

技术重试仍由每个 AI Task 的 Attempt 管理。

## 5.4 候选主体与版本关系

一个候选主体可以拥有多个不可覆盖版本。

```
Candidate #1
├── Version 1
├── Version 2
└── Version 3
```

`test_case_candidates.current_version_id` 必须引用属于自身的版本。

建议：

```
test_case_versions:
UNIQUE(organization_id, project_id, candidate_id, id)

test_case_candidates:
FOREIGN KEY (
    organization_id,
    project_id,
    id,
    current_version_id
)
REFERENCES test_case_versions (
    organization_id,
    project_id,
    candidate_id,
    id
)
```

注意：这会形成候选主体与版本表之间的循环依赖。

必须在最终 DDL 中单独安排约束创建顺序。

不能为了避免循环依赖而删除 current\_version\_id 的归属约束。

## 5.5 审核记录必须绑定精确版本

以下记录必须绑定具体的 `test_case_version_id`：

*   Python 校验。
*   AI Reviewer 审核。
*   人工审核。
*   Reviewer 确认。

禁止只绑定候选主体。

例如：

```
Candidate #1
├── Version 1：审核通过
├── Version 2：修改内容
└── Version 3：待审核
```

Version 1 的审核通过不能自动继承到 Version 2 或 Version 3。

### Reviewer 确认关系

Reviewer 确认记录必须保证：

*   对应 Reviewer 审核记录存在。
*   对应候选主体一致。
*   对应测试用例版本一致。

建议在 Reviewer 审核记录中建立复合唯一键，再由确认表使用复合外键引用。

## 5.6 当前仍待冻结的规则

以下规则尚不能从 ER 关系本身推断：

1.  同一版本是否允许多次 AI Reviewer 审核。
2.  同一版本是否允许多次人工审核。
3.  Reviewer 确认是否允许多人分别确认。
4.  人工修改产生新版本后，是否自动触发 Python 校验。
5.  新版本尚未审核时，候选主体的业务状态如何显示。
6.  是否允许发布一个尚未完成全部审核的版本。

这些规则需要业务层确认，不能在数据库中擅自确定。

---

# 六、文件存储领域关系核验

## 6.1 文件 ER 关系

```
erDiagram
    FILE_STORAGE_CONFIGS ||--o{ FILE_STORAGE_OBJECTS : stores
    STORED_FILES ||--o{ FILE_STORAGE_OBJECTS : has_objects
    STORED_FILES ||--o{ FILE_ATTACHMENTS : attached_as
```

## 6.2 三层文件模型

文件领域必须保持三层分离：

```
stored_files
    文件逻辑元数据
        │
        ├── file_storage_objects
        │       物理存储位置
        │
        └── file_attachments
                业务使用关系
```

### stored\_files

保存：

*   文件名称。
*   文件类型。
*   文件大小。
*   SHA256。
*   组织归属。
*   文件状态。

### file\_storage\_objects

保存：

*   存储配置。
*   Bucket。
*   Object Key。
*   物理副本状态。
*   是否为主要副本。

### file\_attachments

保存：

*   关联文件。
*   业务对象类型。
*   业务对象 ID。
*   附件用途。
*   创建时间。

## 6.3 多态附件的外键限制

`file_attachments` 如果采用：

```
target_type
target_id
```

这种多态关联方式，数据库无法通过一个普通外键同时保证目标表记录存在。

因此必须由服务层校验：

1.  target\_type 是否属于允许范围。
2.  target\_id 对应的业务记录是否存在。
3.  业务记录是否属于同一组织。
4.  当前用户是否有权访问该业务记录。
5.  文件是否允许关联到该业务对象。

### 强一致性建议

需求文档源文件如果属于关键业务数据，建议在 `requirement_document_versions` 中保留明确的 `source_file_id` 外键。

这样关键文件关系不必依赖多态附件校验。

## 6.4 删除关系

*   删除文件附件不应直接删除文件主体。
*   删除逻辑文件不应立即删除所有物理副本。
*   删除物理对象之前必须检查是否仍有有效引用。
*   文件清理应经过延迟清理流程。
*   文件存储配置被引用时不得直接删除。

---

# 七、Prompt 与 AI 执行链路核验

## 7.1 Prompt ER 关系

```
erDiagram
    AI_PROMPT_TEMPLATES ||--o{ AI_PROMPT_VERSIONS : versions
    AI_PROMPT_VERSIONS ||--o{ AI_PROMPT_VARIABLES : defines
    AI_PROMPT_VERSIONS ||--o{ AI_PROMPT_EXECUTION_SNAPSHOTS : snapshots
    AI_TASK_ATTEMPTS ||--o{ AI_PROMPT_EXECUTION_SNAPSHOTS : executes
```

## 7.2 Prompt 模板与版本

一个模板可以拥有多个版本。

已发布版本不可直接修改。

例如：

```
Prompt Template: test_case_generation
├── Version 1
├── Version 2
└── Version 3（当前发布）
```

回滚时重新指向旧的已发布版本，不修改历史版本内容。

## 7.3 Prompt Snapshot 与 Attempt

这是跨领域最重要的关系之一。

一次模型执行必须能够还原：

*   使用了哪个 Prompt 模板。
*   使用了哪个 Prompt 版本。
*   输入数据的摘要。
*   有效参数。
*   执行场景。
*   变量版本。

建议：

`ai_prompt_execution_snapshots` 关联：

*   ai\_task\_id
*   attempt\_id
*   prompt\_template\_id
*   prompt\_version\_id

同时保留可验证的输入摘要和参数快照。

### 技术重试规则

普通技术重试必须复用：

*   原始 Prompt 版本。
*   原始输入快照。
*   原始有效参数。

不能因为重试就悄悄使用新的 Prompt 版本。

建议增加 `source_snapshot_id` 或等价的快照复用机制，以表达后续 Attempt 复用了哪个原始执行快照。

如果一次 Attempt 内发生多次真实模型调用，可以由多个 Usage 记录分别记录实际调用，但不能因此伪造多个不同的业务输入快照。

### 尚需冻结

需要明确：

*   一次 Attempt 是否允许多个不同场景的 Prompt Snapshot。
*   一个 Snapshot 是否只属于一个 Attempt，还是允许被多个 Attempt 复用。
*   复用快照时，是否建立独立的执行引用记录。

在这几个问题明确前，不应对 Snapshot 与 Attempt 关系强行设置过窄的 UNIQUE 约束。

---

# 八、审计与配置领域关系核验

```
erDiagram
    USERS ||--o{ USER_PREFERENCES : configures
    ORGANIZATIONS ||--o{ ORGANIZATION_SETTINGS : configures
    USERS o|--o{ AUDIT_LOGS : acts
    ORGANIZATIONS o|--o{ AUDIT_LOGS : scopes
```

## 8.1 审计日志

`audit_logs` 可以关联：

*   organization\_id。
*   actor\_user\_id。
*   action。
*   resource\_type。
*   resource\_id。
*   before\_snapshot。
*   after\_snapshot。

部分系统级操作可能没有 organization\_id。

因此平台级审计记录需要允许 organization\_id 为 NULL。

不能要求所有审计日志都必须属于一个组织。

审计日志采用追加式策略，普通业务流程不允许覆盖或删除历史记录。

## 8.2 配置层级

建议配置优先级：

```
平台默认配置
    ↓
组织级覆盖配置
    ↓
用户偏好配置
```

但不是所有配置都允许用户覆盖。

例如：

| 配置类型 | 平台 | 组织 | 用户 |
| --- | --- | --- | --- |
| 默认主题 | 支持 | 可选 | 可覆盖 |
| AI Provider | 支持 | 可覆盖 | 不直接覆盖安全策略 |
| AI 模型权限 | 支持 | 可限制 | 不得绕过 |
| 计费规则 | 支持 | 可按授权覆盖 | 不允许 |
| 安全策略 | 支持 | 可收紧 | 不允许放宽 |

`user_preferences.theme`：

*   system
*   light
*   dark

默认 system，允许用户手动切换。

---

# 九、跨领域外键完整性矩阵

以下矩阵是最终 DDL 设计前必须逐项核验的关系。

| 来源表 | 目标表 | 关系 | 核验重点 |
| --- | --- | --- | --- |
| memberships | organizations | N:1 | 组织归属 |
| memberships | users | N:1 | 用户归属 |
| memberships | roles | N:1 | 主角色 |
| projects | organizations | N:1 | 租户隔离 |
| requirement\_documents | projects | N:1 | 项目归属 |
| requirement\_document\_versions | requirement\_documents | N:1 | 版本归属 |
| requirement\_analysis\_jobs | requirement\_documents | N:1 | Job 固定绑定文档主体和组织/项目 |
| requirement\_analysis\_jobs | requirement\_document\_versions | N:1 | Job 固定绑定具体文档版本 |
| ai\_tasks | requirement\_analysis\_jobs | N:1 | (organization_id, project_id, job_id) 复合外键；仅需求分析 Task 可关联 |
| requirement\_analyses | requirement\_analysis\_jobs | 0..1:1 | 一个 Job 最多一条最终分析结果，复合外键校验来源范围 |
| requirement\_analyses | requirement\_document\_versions | N:1 | 精确文档版本 |
| requirement\_documents | requirement\_analyses | 0..1 current pointer | current_analysis_id 复合外键确保当前分析属于同一文档 |
| requirement\_analyses | requirement\_documents | N:1 | completion_sequence 在同一文档主体内唯一，记录成功完成顺序 |
| requirement\_question\_resolutions | requirement\_analyses | N:1 | (organization_id, project_id, requirement_analysis_id) 复合外键；问题键和修订号绑定具体 Analysis |
| ai\_model\_configs | ai\_providers | N:1 | Provider 一致性 |
| ai\_tasks | projects | N:1 | 项目归属 |
| ai\_task\_attempts | ai\_tasks | N:1 | Task 归属 |
| ai\_task\_attempts | ai\_model\_configs | N:1 | 模型归属 |
| ai\_task\_events | ai\_tasks | N:1 | 事件归属 |
| ai\_usage\_records | ai\_task\_attempts | N:1 | Attempt 归属 |
| test\_point\_batches | projects | N:1 | 项目归属 |
| test\_points | projects | N:1 | 项目归属 |
| test\_point\_histories | test\_points | N:1 | 历史归属 |
| test\_point\_sources | test\_point\_histories | N:1 | 精确历史版本 |
| test\_point\_sources | requirement\_analyses | N:1 | 需求来源 |
| test\_point\_batch\_tasks | test\_point\_batches | N:1 | 批次归属 |
| test\_point\_batch\_tasks | ai\_tasks | N:1 | AI Task 归属 |
| test\_case\_generation\_batches | projects | N:1 | 项目归属 |
| test\_case\_batch\_points | test\_case\_generation\_batches | N:1 | 批次归属 |
| test\_case\_batch\_points | test\_point\_histories | N:1 | 选点历史快照 |
| test\_case\_generation\_batch\_tasks | test\_case\_generation\_batches | N:1 | 批次归属 |
| test\_case\_generation\_batch\_tasks | ai\_tasks | N:1 | AI Task 归属 |
| test\_case\_candidates | test\_case\_batch\_points | N:1 | 选点归属 |
| test\_case\_versions | test\_case\_candidates | N:1 | 候选归属 |
| test\_case\_validations | test\_case\_versions | N:1 | 版本归属 |
| test\_case\_review\_records | test\_case\_versions | N:1 | 版本归属 |
| test\_case\_manual\_reviews | test\_case\_versions | N:1 | 版本归属 |
| test\_case\_review\_confirmations | test\_case\_review\_records | N:1 | Reviewer 审核归属 |
| file\_storage\_objects | stored\_files | N:1 | 文件归属 |
| file\_storage\_objects | file\_storage\_configs | N:1 | 存储配置 |
| file\_attachments | stored\_files | N:1 | 文件归属 |
| ai\_prompt\_versions | ai\_prompt\_templates | N:1 | 模板归属 |
| ai\_prompt\_variables | ai\_prompt\_versions | N:1 | Prompt 版本 |
| ai\_prompt\_execution\_snapshots | ai\_prompt\_versions | N:1 | Prompt 版本 |
| ai\_prompt\_execution\_snapshots | ai\_task\_attempts | N:1 或复用关系 | 需要冻结 |
| organization\_settings | organizations | N:1 | 组织配置 |
| user\_preferences | users | N:1 | 用户配置 |

注意：该矩阵列出核心关系，并非 54 张表的全部字段级外键清单。认证令牌、角色权限、邀请、存储配置、审计等关系还需要在最终 DDL 字典中逐项展开。

---

# 十、多租户隔离审查

多租户隔离是 V2.0 的基础约束，不能仅依赖 API 查询时附加 organization\_id。

## 10.1 组织级数据

以下领域的数据必须具备组织归属或明确的平台级归属规则：

*   项目。
*   需求文档。
*   需求分析。
*   AI 任务。
*   测试点。
*   测试用例。
*   文件。
*   Prompt 自定义模板。
*   组织配置。
*   AI Provider 和 Model 的组织级覆盖配置。

## 10.2 复合外键原则

对于同一组织内的关联，建议采用：

```
UNIQUE(organization_id, id)
```

或包含项目、主体 ID 的更严格复合唯一约束。

例如：

```
projects:
UNIQUE(organization_id, id)

test_points:
UNIQUE(organization_id, project_id, id)
```

子表通过复合外键引用父表。

## 10.3 平台级资源例外

以下资源可能属于平台级：

*   平台默认 Provider。
*   平台默认 Model。
*   平台默认 Prompt。
*   系统配置。

这些资源的 organization\_id 可以为 NULL。

不能简单依赖：

```
FOREIGN KEY (organization_id, resource_id)
```

来实现平台级和组织级资源的完整隔离。

因为 PostgreSQL 默认 MATCH SIMPLE 的复合外键在任意引用列为 NULL 时，不会要求完整匹配。

因此需要采用以下方式之一：

1.  分离平台级和组织级资源。
2.  增加专用的引用约束与唯一索引。
3.  使用受控的服务层校验。
4.  通过明确的资源作用域字段和 CHECK 约束组合实现。

最终选择必须在 DDL 阶段冻结。

## 10.4 禁止跨组织引用

必须重点防止：

*   组织 A 的项目引用组织 B 的需求文档。
*   组织 A 的测试点来源引用组织 B 的需求分析。
*   组织 A 的用例候选引用组织 B 的批次选点。
*   组织 A 的 AI Task 使用组织 B 无权访问的模型配置。
*   组织 A 的附件关联组织 B 的文件。

仅仅分别存在两个有效外键，不代表它们的组织归属一致。

必须通过复合外键或可靠的事务级业务校验保证。

---

# 十一、循环外键与迁移依赖审查

## 11.1 已识别循环关系

| 表 A | 表 B | 循环原因 | 处理方式 |
| --- | --- | --- | --- |
| requirement\_documents | requirement\_document\_versions | 文档指向当前版本，版本又属于文档 | 分阶段创建约束 |
| test\_points | test\_point\_histories | 测试点指向当前历史，历史属于测试点 | 分阶段创建约束 |
| test\_case\_candidates | test\_case\_versions | 候选指向当前版本，版本属于候选 | 分阶段创建约束 |

## 11.2 推荐处理方式

采用两阶段创建：

**第一阶段：**

*   创建主体表。
*   创建历史版本表。
*   创建普通父子外键。
*   暂时不创建 current\_version\_id 外键。

**第二阶段：**

*   确认主体和版本表均已存在。
*   创建复合唯一约束。
*   创建 current\_version\_id 的复合外键。
*   创建必要索引。

如果使用 Alembic，需要把这些约束安排在合适的 revision 中。

## 11.3 不允许的处理方式

*   删除 current\_version\_id 外键以规避循环。
*   将版本归属检查全部交给前端。
*   使用无法验证主体归属的普通外键替代复合外键。
*   为了让迁移通过而插入空白历史版本。

---

# 十二、删除策略与历史保护审查

建议按业务关系明确删除规则。

| 数据类型 | 建议删除策略 | 原因 |
| --- | --- | --- |
| 用户 | RESTRICT / 软删除 | 保留历史操作人 |
| 组织 | RESTRICT / 归档 | 保留租户历史 |
| 项目 | RESTRICT / 软删除 | 防止删除整条业务链 |
| 需求文档 | 软删除 | 保留历史版本 |
| 需求文档版本 | RESTRICT | 分析记录可能引用 |
| 需求分析 | RESTRICT | 测试点来源可能引用 |
| AI Task | RESTRICT | 执行和用量记录依赖 |
| AI Task Attempt | RESTRICT | 事件和用量记录依赖 |
| 测试点 | 软删除 | 保留历史版本 |
| 测试点历史 | RESTRICT | 来源和用例批次可能引用 |
| 测试用例候选 | 软删除 | 保留审核历史 |
| 测试用例版本 | RESTRICT | 审核记录依赖 |
| 文件主体 | 延迟清理 | 可能存在多个业务引用 |
| 文件存储对象 | 延迟清理 | 可能仍是有效副本 |
| Prompt 模板 | 软删除 / 归档 | 历史执行快照依赖 |
| Prompt 版本 | RESTRICT | 执行历史依赖 |
| 审计日志 | 禁止普通删除 | 审计完整性 |

核心原则：

**业务主体可以归档或软删除，但历史证据不能因主体删除而级联消失。**

---

# 十三、Alembic 迁移依赖图核验

当前规划的 8 个迁移领域：

| Revision | 领域 | 表数 |
| --- | --- | --- |
| 2 | identity / organization | 10 |
| 3 | project / requirement | 6 |
| 4 | AI platform / tasks | 6 |
| 5 | test point | 9 |
| 6 | test case | 9 |
| 7 | file storage | 4 |
| 8 | AI Prompt | 4 |
| 9 | audit / system config | 4 |
|  | 合计 | 52 |

## 13.1 迁移依赖关系

```
flowchart TD
    A["0001 Identity / Organization"]
    B["0002 Project / Requirement"]
    C["0003 AI Platform / Tasks"]
    D["0004 Test Point"]
    E["0005 Test Case"]
    F["0006 File Storage"]
    G["0007 AI Prompt"]
    H["0008 Audit / Config"]

    A --> B
    B --> C
    A --> C
    A --> F
    A --> G
    A --> H

    B --> D
    C --> D

    B --> E
    C --> E
    D --> E

    A --> D
    A --> E
    B --> F
    C --> G
```

其中 0003 必须依赖 0002：0003 创建的 `ai_tasks.requirement_analysis_job_id` 复合外键引用 0002 创建的 `requirement_analysis_jobs`。0003 也依赖 0001 提供的组织、用户和模型相关基础表。

这张图表达的是领域依赖示意，不是已经冻结的 Alembic revision ID 或唯一依赖顺序。

## 13.2 多父 revision 规则

Alembic 支持一个 revision 具有多个父 revision。

例如：

`0005_test_case_domain` 同时依赖：

*   0001 身份组织。
*   0002 项目需求。
*   0003 AI 任务。
*   0004 测试点。

不能为了方便而强行把所有 revision 串成单父节点链。

实际依赖必须根据具体外键创建时机确定。

## 13.3 文件和 Prompt 的依赖

需求文档版本可能需要引用文件主体。

因此如果文件外键在 0006 创建，需要选择：

*   在 0006 中创建文件表，并补充需求文档版本的 source\_file\_id 外键；
*   或重新安排文件领域的基础表创建顺序。

Prompt Snapshot 需要引用 AI Task Attempt。

因此 0007 必须依赖 0003。

## 13.4 迁移版本命名

建议采用清晰的 revision 标识：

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

实际 Alembic revision 使用唯一 revision ID。

上述名称只是可读命名建议，不能将名称本身当作 Alembic 的 revision ID。

---

# 十四、关系审查发现的问题与修正清单

以下是进入最终 DDL 前必须解决的事项。

| 编号 | 问题 | 风险 | 处理要求 |
| --- | --- | --- | --- |
| ER-001 | current\_version\_id 循环外键 | 高 | 分阶段创建约束 |
| ER-002 | 多租户复合外键不完整 | 严重 | 检查所有跨领域引用 |
| ER-003 | 平台级资源 organization\_id 为 NULL | 高 | 单独设计作用域约束 |
| ER-004 | 文件附件采用多态关系 | 高 | 服务层验证目标存在和组织一致 |
| ER-005 | Prompt Snapshot 与 Attempt 复用关系 | 高 | 冻结快照复用模型 |
| ER-006 | Usage 与 Attempt 可能被错误设为一对一 | 高 | 明确一个 Attempt 多条 Usage |
| ER-007 | Reviewer 确认与审核版本关系 | 严重 | 采用复合外键 |
| ER-008 | 测试点来源只绑定主体 | 严重 | 绑定具体历史版本 |
| ER-009 | 批次与 AI Task 使用通用多态关系 | 高 | 使用两个专用关联表 |
| ER-010 | 文档版本当前指针可能跨文档 | 严重 | 使用复合外键 |
| ER-011 | 测试点历史当前指针可能跨主体 | 严重 | 使用复合外键 |
| ER-012 | 候选当前版本可能跨候选 | 严重 | 使用复合外键 |
| ER-013 | 删除策略可能级联删除审核历史 | 严重 | 对历史证据使用 RESTRICT |
| ER-014 | 多 Owner 最后一个 Owner 被删除 | 严重 | 事务级保护 |
| ER-015 | 多来源关联缺少组织一致性约束 | 高 | 检查来源复合外键 |
| ER-016 | 审计日志平台级记录无法归属组织 | 中 | organization\_id 允许 NULL |
| ER-017 | 业务批次和 AI Task 状态混用 | 高 | 分离各领域状态 |
| ER-018 | 文件对象和文件逻辑主体删除规则混用 | 高 | 延迟物理清理 |

---

# 十五、最终 DDL 前必须冻结的业务规则

以下事项属于业务规则，不能仅凭数据库设计推断。

| 编号 | 待确认事项 | 当前建议 |
| --- | --- | --- |
| BR-001 | 一个成员是否允许多个角色 | 第一版一个主角色 |
| BR-002 | Reviewer 是否允许多人确认 | 暂不冻结 |
| BR-003 | 同一版本是否允许多次审核 | 保留追加式审核记录 |
| BR-004 | 新版本是否自动重新校验 | 建议自动触发，但需确认 |
| BR-005 | 未完成审核的候选能否发布 | 默认不允许，需确认 |
| BR-006 | 一个 Attempt 是否允许多个 Prompt Snapshot | 按真实调用场景确定 |
| BR-007 | Prompt Snapshot 是否允许跨 Attempt 复用 | 建议使用 source\_snapshot\_id 表达 |
| BR-008 | 文件物理副本保留期限 | 需要业务确认 |
| BR-009 | 组织级 Provider 与平台级 Provider 的覆盖规则 | 需要冻结 |
| BR-010 | 组织删除和项目删除的最终策略 | 建议归档优先 |

已确认规则不得重复列为待确认：

*   一个组织允许多个 Owner。
*   一个测试点历史版本允许多个需求分析来源。
*   一个业务批次允许关联多个 AI Task。
*   技术重试由同一个 AI Task 下的多个 Attempt 管理。

---

# 十六、本阶段验收标准

ER 关系审查通过需要满足：

- [ ] 54 张目标表均纳入关系图。
- [ ] `requirement_analysis_jobs` 固定绑定组织、项目、需求文档主体及具体文档版本。
- [ ] `ai_tasks` 使用 (organization_id, project_id, requirement_analysis_job_id) 复合外键，确保需求分析 Task 与 Job 同组织、同项目。
- [ ] 一个 Job 最多关联一条最终 `requirement_analyses` 结果。
- [ ] 0003 Alembic revision 依赖 0002，确保 Job 表先于 AI Task 外键创建。
- [ ] `requirement_documents.current_analysis_id` 只能指向同一文档主体下的分析结果。
- [ ] 成功分析通过文档行锁、完成序号和同一事务更新当前有效分析指针。
- [ ] 失败、取消、未完成分析及文档新版本上传不会错误覆盖当前有效分析。
- [ ] `open_questions[]` 每个问题都有服务端生成的 question_key，并与问题确认记录一一对应。
- [ ] 新 Analysis 使用新的 question_key；旧 Analysis 的确认历史不能继承到新 Analysis。
- [ ] 只有最新 revision 的 confirmed 算已解决；pending、rejected、deferred、needs_more_information 均必须阻断测试点生成。
- [ ] 测试点生成任务创建在同一事务内锁定当前 Analysis、检查所有问题并创建批次/Task/Outbox；映射缺失时失败关闭。
- [ ] 每张业务表的组织归属规则明确。
- [ ] 所有核心外键具有明确的目标表。
- [ ] 文档版本 current\_version\_id 归属约束完整。
- [ ] 测试点历史 current\_history\_id 归属约束完整。
- [ ] 测试用例 current\_version\_id 归属约束完整。
- [ ] 测试点需求来源绑定具体历史版本。
- [ ] 批次与 AI Task 使用专用关联表。
- [ ] Attempt 与 Usage 保持一对多。
- [ ] Prompt Snapshot 与 Attempt 的复用规则冻结。
- [ ] 文件附件多态关系具有服务层验证方案。
- [ ] Reviewer 确认与具体用例版本一致。
- [ ] 删除策略不会破坏历史证据。
- [ ] 多 Owner 保护机制明确。
- [ ] Alembic revision 依赖关系无循环。
- [ ] 平台级资源与组织级资源的外键策略明确。

---

# 十七、本阶段结论

本阶段完成了 54 张目标表的跨领域关系审查，明确了以下架构要求：

1.  身份、组织和项目关系必须支持完整的多租户隔离。
2.  需求分析必须绑定具体需求文档版本。
3.  AI Task、Attempt、Event 和 Usage 必须分层管理。
4.  测试点历史版本必须支持多个需求来源。
5.  业务批次与 AI Task 通过专用关联表建立多对多关系。
6.  测试用例所有审核记录必须绑定具体版本。
7.  文件元数据、物理存储和业务附件必须分离。
8.  Prompt 版本和执行快照必须支持历史复现。
9.  循环外键必须在 Alembic 中分阶段创建。
10.  多租户约束必须覆盖跨领域外键。
11.  删除操作不得破坏历史证据。
12.  多 Owner 保护必须通过事务级机制实现。

**当前阶段状态：ER 关系设计审查完成，跨领域待冻结事项仍需确认。**

本文件不代表 PostgreSQL DDL 已经完成，也不代表所有关系已经通过真实数据库验证。

下一阶段建议：

**第十部分：V2.0 数据库最终业务规则冻结与 DDL 生成前决策清单。**

该阶段将把前九部分仍未确定的事项集中整理，逐项确定：

*   字段是否必填。
*   唯一约束和复合唯一约束。
*   外键删除策略。
*   状态枚举。
*   历史版本规则。
*   Prompt 快照复用规则。
*   Reviewer 审核和确认规则。
*   文件清理规则。
*   多租户隔离规则。
*   Alembic 迁移依赖。

只有这些事项完成冻结，才进入最终 DDL 生成阶段。

## 4.9 测试点版本发布门禁（P1-08）

- 项目 `projects` 保存 `require_ai_review`、`require_reviewer_confirmation`、`require_manual_review` 三个独立审核策略字段；全 NULL 表示未配置，全非 NULL 表示已配置，部分配置由 CHECK 拒绝。
- 发布资格不新增关系表，由后端读取目标 `test_point_histories` 对应的 `test_point_version_statuses` 和所属项目审核策略即时计算。
- Validator 永远要求 passed；三个审核维度按项目策略分别判断，必需环节必须 approved；策略未配置、状态行缺失或必需环节未通过均拒绝。
- 多人确认仍关联具体 AI Reviewer 审核记录；多人确认可被要求而 AI Reviewer decision 不作为发布条件，但确认结果不得覆盖原始 decision。
- 发布资格不成为第五个版本状态维度，不新增发布资格表，不改变既有发布动作和发布定义；后端同事务执行门禁，审计写入现有审计机制。


## ACC-P1-06 / P1-09：用户主动重新生成来源关系核验

0004 新增 `ai_task_regeneration_sources`，每行绑定新批次、新 Task、来源批次、来源 Task 和来源测试点历史版本。关系通过复合外键同时约束 organization_id、project_id、批次-Task 关联及历史版本所属批次；采用 RESTRICT 保留历史。一个新 Task 可有多条来源行，唯一约束阻止同一来源版本重复登记。服务层校验来源批次创建时非 obsolete、至少一条来源、来源链无环，并在一个事务内创建新批次、新 Task、批次关联和来源行。

该表位于 0004 测试点领域，避免 0003 AI 平台领域反向依赖测试点批次/历史版本。全库目标表数由 53 调整为 54；0004 由 10 调整为 11 张。技术重试仍只增加 Attempt，不增加业务批次或来源关系。


---

# 十八、MERGE-02：全库多租户复合外键矩阵

**范围：** 0001～0008 全部 54 张目标表。  
**目的：** 逐条验证父资源 ID、组织、项目及精确父主体归属；区分数据库 FK、NULL-safe 作用域触发器和多态关系例外。本节是本轮 MERGE-02 的统一设计补充。

## 18.1 约束模式

| 模式 | 适用情形 | 约束方式 |
|---|---|---|
| T1 组织级 | 同组织父子资源 | UNIQUE(org,id) + 复合 FK |
| T2 项目级 | 同组织同项目 | UNIQUE(org,project,id) + 复合 FK |
| T3 精确父主体 | 版本/审核/校验/确认 | FK 同时包含 org、project、parent_id、child_id |
| T4 平台或组织可选作用域 | 父 organization_id 可 NULL | 单列 ID FK + CHECK + NULL-safe 触发器 |
| T5 可选复合引用 | Attempt 等可空引用 | CHECK 整组全空或全有效 + 复合 FK |
| T6 全局身份 | User 等身份主体 | User FK + RESTRICT；需要成员资格时另 FK Membership |
| T7 多态引用 | resource_type/resource_id | 类型触发器或同事务服务校验，明确登记例外 |

默认 PostgreSQL MATCH SIMPLE 在任一引用列为 NULL 时会跳过整组 FK。故平台 NULL 作用域不能被描述为已由普通复合 FK 验证。全局历史 User 引用也不等于当前组织 Membership。

## 18.2 54 张表逐领域矩阵

### 0001 身份与组织（10 张）

| 表 | 父表/引用 | 归属约束 |
|---|---|---|
| users | — | 全局根表 |
| organizations | — | 租户根表 |
| roles | organizations | organization_id NULL=平台角色；非 NULL=组织角色；CHECK + 部分唯一索引 |
| permissions | — | 全局目录，scope 区分 platform/organization |
| memberships | organizations/users/roles | org FK、User FK；role_id 单列 FK + 触发器只允许平台角色或同组织角色 |
| role_permissions | roles/permissions | 两个 ID FK + 现有权限作用域触发器 |
| user_sessions | users | 全局 User FK，RESTRICT |
| email_verification_tokens | users | 全局 User FK，按令牌生命周期处理 |
| password_reset_tokens | users | 全局 User FK，按令牌生命周期处理 |
| organization_invitations | organizations/roles/users | org、role、inviter FK；role 作用域触发器 |

### 0002 项目与需求（6 张）

| 子表 | 父表 | 必须引用列 |
|---|---|---|
| projects | organizations | organization_id |
| requirement_documents | projects | (org,project_id) |
| requirement_document_versions | documents | (org,document_id) |
| requirement_analysis_jobs | documents/versions | (org,project,document_id)；(org,project,document_id,document_version_id) |
| requirement_analyses | jobs/projects/documents/versions | (org,project,job_id)；(org,project)；(org,document_id)；(org,project,document_id,version_id) |
| requirement_question_resolutions | analyses/projects | (org,project)；(org,project,analysis_id) |

Document 的 current_version/current_analysis 指针必须绑定同组织、同项目、同文档主体；循环 FK 后置创建。0002 既有复合键继续作为后续领域依赖。

### 0003 AI 平台与任务（6 张）

| 子表 | 父表 | 必须验证 |
|---|---|---|
| ai_providers | organizations | 平台 NULL 或有效组织；部分唯一索引 |
| ai_model_configs | ai_providers | Provider 存在；Model 与 Provider 作用域 NULL-safe 相等 |
| ai_tasks | organizations/projects/jobs/providers/models/users | (org,project)、(org,project,job)；Provider/Model 为平台或同组织；requested_by 为全局 User |
| ai_task_attempts | tasks/providers/models | (org,task)；实际 Provider/Model 属于平台或同组织且彼此一致，并与 Task 固定配置一致 |
| ai_task_events | tasks/attempts | (org,task)；(org,task,attempt) |
| ai_usage_records | tasks/attempts/providers/models | (org,task)；(org,task,attempt)；Provider/Model 与 Attempt 实际调用一致 |

候选键：ai_tasks UNIQUE(org,id)、UNIQUE(org,project,id)；ai_task_attempts UNIQUE(org,id)、UNIQUE(org,task,id)；ai_model_configs 补 UNIQUE(org,provider_id,id) 供组织级关系引用。Provider/Model 的 nullable scope 使用单列 FK + NULL-safe 触发器；不得依赖 MATCH SIMPLE。Usage.attempt_id 不得 UNIQUE。

### 0004 测试点（11 张）

| 子表 | 父表 | 必须验证 |
|---|---|---|
| test_point_batches | projects | (org,project) |
| test_points | projects | (org,project) |
| test_point_histories | points/batches/batch_tasks | (org,project,test_point)；来源批次同项目；来源 Task 确实属于来源批次 |
| test_point_sources | histories/analyses | (org,project,test_point,history)；(org,project,analysis) |
| test_point_batch_tasks | batches/ai_tasks | **增加 project_id**；(org,project,batch)、(org,project,task) |
| ai_task_regeneration_sources | batches/tasks/batch_tasks/histories | 保留现有完整 org/project/batch/task/history 复合 FK |
| test_point_review_records | histories/ai_tasks | 精确 history；可选 Task (org,project,task) |
| test_point_manual_reviews | histories/memberships | 精确 history；(org,reviewer_user_id) |
| test_point_reviewer_confirmations | review_records/memberships | (org,project,test_point,review_record)；(org,reviewer_user_id) |
| test_point_validations | histories/self retry/memberships | 精确 history、自引用同轮次；triggered_by 非空时 (org,user) |
| test_point_version_statuses | histories | 精确 history；UNIQUE(org,history_id) |

**项目级缺口：** 当前 test_point_batch_tasks 只有 organization_id，无法证明批次与 AI Task 属于同一项目。增加 NOT NULL project_id、项目级候选键和复合 FK；source_batch_id/source_ai_task_id 必须同时 NULL 或同时非 NULL。

### 0005 测试用例（9 张）

| 子表 | 父表 | 必须引用列 |
|---|---|---|
| test_case_generation_batches | projects | (org,project) |
| test_case_batch_points | batches | (org,project,batch_id) |
| test_case_batch_points | test_points | (org,project,test_point_id) |
| test_case_batch_points | histories | (org,project,test_point_id,history_id) |
| test_case_generation_batch_tasks | batches/ai_tasks | (org,project,batch_id)；(org,project,task_id) |
| test_case_candidates | batches/batch_points | (org,project,generation_batch_id)；(org,project,batch_id,source_batch_point_id) |
| test_case_versions | candidates/ai_tasks | (org,project,candidate_id)；source_task 可选 (org,project,task_id) |
| test_case_validations | versions | (org,project,candidate_id,version_id) |
| test_case_review_records | versions/tasks/attempts/models/prompts | 精确版本；Task (org,project,task)；Attempt (org,task,attempt)；Model/Prompt 另验作用域 |
| test_case_manual_reviews | versions/memberships | 精确版本；(org,reviewer_user_id) |
| test_case_reviewer_confirmations | versions/review_records/memberships | 精确版本；review_record 同 candidate/version；(org,confirmed_by_user_id) |

Candidate.current_version_id 使用 (org,project,candidate,current_version_id) 复合 FK，循环约束后置创建。所有可选复合引用整组全空或全有效。

### 0006 文件存储（4 张）

| 子表 | 父表 | 必须验证 |
|---|---|---|
| stored_files | organizations/users | org FK；uploaded_by 为全局 User |
| file_storage_objects | stored_files/storage_configs | (org,file_id)；配置为平台 NULL 或同组织 |
| file_attachments | stored_files/业务对象 | (org,file_id)；多态目标由类型触发器/服务事务校验存在及组织 |
| file_storage_configs | organizations/users | NULL=平台，否则组织 FK；平台/组织默认唯一索引分开 |

Storage Config 使用单列 FK + NULL-safe 触发器。多态附件明确为 T7 例外，不以普通 FK 冒充闭环。

### 0007 AI Prompt（4 张）

| 子表 | 父表 | 必须验证 |
|---|---|---|
| ai_prompt_templates | organizations/users | NULL=平台模板，否则组织 FK；scope CHECK |
| ai_prompt_versions | templates/users | template 存在；版本作用域与模板 NULL-safe 相等；当前发布版本属于同模板 |
| ai_prompt_variables | versions/templates | template_id、version_id、organization_id 三者一致 |
| ai_prompt_execution_snapshots | tasks/attempts/templates/versions/self | Snapshot org NOT NULL 且等于 Task；Attempt 属于同 Task；Prompt 版本属于模板；模板为平台或同组织；source 指向同 Task 根快照 |

**字段语义修订：** Template 的 organization_id 表示资产所有者作用域；Version/Variable 必须与 Template 作用域一致，允许 NULL。Snapshot 的 organization_id 表示执行租户，必须 NOT NULL。版本/变量旧字段说明中“NOT NULL、执行 Task 组织”的语义冲突必须修正。跨 NULL 作用域关系用单列 FK + NULL-safe 触发器。

### 0008 审计与系统配置（4 张）

| 子表 | 父表 | 必须验证 |
|---|---|---|
| audit_logs | organizations/users/ai_tasks | task_id 非空则 organization_id 非空；(org,task) 复合 FK；actor 是全局 User |
| organization_settings | organizations/users | org FK；UNIQUE(org,setting_key)；updated_by 全局 User |
| user_preferences | users | User FK；UNIQUE(user_id) |
| system_settings | users | 平台级，不设 organization_id；updated_by 全局 User |

audit_logs.resource_type/resource_id 是多态标识，由产生审计记录的业务事务保证组织上下文。

## 18.3 候选键、删除策略和 Alembic 顺序

| 领域 | 必须先有的父表候选键 |
|---|---|
| 0001 | memberships UNIQUE(org,user)；角色作用域由触发器验证 |
| 0002 | projects UNIQUE(org,id)；documents UNIQUE(org,project,id)；versions/jobs/analyses 的 org/project/document 组合候选键 |
| 0003 | tasks UNIQUE(org,id)、UNIQUE(org,project,id)；attempts UNIQUE(org,task,id)；models UNIQUE(org,provider,id) |
| 0004 | batches/points/histories 的 org/project/主体候选键；batch_tasks UNIQUE(org,project,batch,task) |
| 0005 | candidates UNIQUE(org,project,id)；versions UNIQUE(org,project,candidate,id) |
| 0006 | stored_files UNIQUE(org,id)；storage config scope 索引 |
| 0007 | templates/versions UNIQUE(template_id,id) 等 |
| 0008 | tasks UNIQUE(org,id) 供 audit_logs 复合 FK |

迁移依赖：0001 → 0002 → 0003 → 0004 → 0005；0006 依赖 0001/0002；0007 依赖 0001/0003；0008 依赖 0001/0003。循环 current_version/current_analysis/current_history/current_published_version 约束在主体和版本表都创建后单独添加。触发器在所依赖的父表、候选键均就绪后创建。

删除策略：业务主体、版本、Task、Attempt、分析、审核、校验、确认、快照、审计历史引用 RESTRICT；令牌和用户偏好沿用各自已冻结生命周期；文件继续遵守既有 7 天延迟删除。不得用 CASCADE 规避跨租户约束。

### 18.4A ON DELETE 行为矩阵（本领域复合引用）

| 子表/关系 | ON DELETE | 依据 |
|---|---|---|
| memberships → organizations/users/roles | RESTRICT | 成员历史与角色分配保留 |
| role_permissions → roles/permissions | RESTRICT | 权限配置显式迁移，不级联抹除 |
| user_sessions → users | RESTRICT | 会话由受控失效流程处理 |
| email_verification_tokens/password_reset_tokens → users | CASCADE | 一次性认证令牌生命周期；不承载业务历史 |
| organization_invitations → organizations/roles/inviter | RESTRICT | 邀请审计与角色引用保留 |
| projects → organizations；需求文档/版本/Job/Analysis/Question 之间 | RESTRICT | 需求历史和分析来源保留 |
| AI Model/Task/Attempt/Event/Usage 之间 | RESTRICT | 执行与费用审计历史保留 |
| 测试点主体/历史/来源/批次任务/审核/校验/状态 | RESTRICT | 版本、来源及审核证据保留 |
| 测试用例批次/选点/候选/版本/校验/审核/确认 | RESTRICT | 用例生成快照和审核历史保留 |
| stored_files/file_storage_objects/file_attachments | RESTRICT + 受控生命周期 | 继续执行 7 天延迟删除和物理副本检查，不因 FK 级联物理删除 |
| file_storage_objects → file_storage_configs | RESTRICT | 配置被引用时不得物理删除 |
| Prompt templates/versions/variables/snapshots | RESTRICT | Prompt 执行历史不可因模板变更丢失 |
| audit_logs → organizations/actors/tasks | RESTRICT | 审计历史保留；平台级 organization_id 可 NULL |
| organization_settings → organizations | RESTRICT | 组织配置受控清理 |
| user_preferences → users | CASCADE | 按既有用户偏好生命周期规则 |
| system_settings.updated_by → users | RESTRICT | 保留平台配置修改人历史 |

该矩阵不改变已冻结的令牌清理、User 逻辑删除、文件 7 天延迟删除规则。CASCADE 只限明确的一次性令牌和个人偏好，不得扩展到业务历史。

## 18.5 MERGE-02 状态

**本轮形成了 54 张表逐领域矩阵和约束模式，但 MERGE-02 仍不关闭。** 第十一部分《全库多租户复合外键与租户作用域矩阵（MERGE-02）》为跨领域逐表矩阵基线；本章保留关系摘要，实施时以第十一部分的列组合、候选键和删除策略为准。尚需把下列事项同步到 DDL/字段字典并验证：

1. 0004 test_point_batch_tasks.project_id、项目级候选键/FK 已同步 DDL 与字段字典；仍需数据库验证。
2. 0003 Event/Usage 同 Task Attempt 复合 FK 与 Provider/Model 作用域触发器规范已同步；仍需 PostgreSQL 验证。
3. 0001 Membership/Invitation 角色作用域触发器规范已补入；仍需验证并发角色作用域变更。
4. 0005 九表逐字段 FK、候选键和触发器规范。
5. 0006 Storage Config NULL-safe 触发器规范已补入；附件多态关系仍需确定并验收类型分派校验。
6. 0007 Prompt Version/Variable organization_id 已修订为资产所有者作用域；Snapshot 模板/版本作用域触发器仍需完整实施。
7. 0008 audit_logs Task 组织复合 FK 和 CHECK 已同步 DDL/字段字典。
8. 全部 FK 列顺序、候选键、MATCH、ON DELETE、索引和 Alembic 创建顺序完成 PostgreSQL 实际验证。

**状态：部分完成（矩阵已形成），仍为阻断项。**


### 18.6 权威矩阵引用与差异处理

跨领域逐表矩阵已独立整理为字段字典第十一部分。第十八章作为 ER 层级关系摘要；如两处出现差异，先登记差异并回到 0001～0008 DDL 核验，不得直接以摘要覆盖领域 DDL。第十一部分中的触发器、多态引用和候选键仍须落实到最终 Alembic revision 并通过真实 PostgreSQL 验收。

