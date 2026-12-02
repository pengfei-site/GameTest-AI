# 0005_test_case_domain：测试用例领域字段级数据库设计规范
## 0005\_test\_case\_domain：测试用例领域字段级数据库设计规范

**文档状态：** DDL 设计稿  
**迁移编号：** `0005_test_case_domain`  
**目标数据库：** PostgreSQL 16+  
**目标表数量：** 9 张

---

## 一、设计目标

测试用例领域负责管理从测试点选择、用例生成、候选用例管理、版本迭代，到自动校验、AI Reviewer、人工审核和最终确认的完整业务流程。

V2.0 需要解决旧数据库中业务批次、候选用例、用例版本、校验记录及审核记录之间关联不够规范的问题。

本领域遵循以下设计原则：

1.  **业务批次与 AI Task 分离：** 一个测试用例生成业务批次允许关联多个 AI Task。
2.  **测试点输入快照：** 批次选择的测试点必须绑定具体历史版本，并保存当时的内容快照。
3.  **候选用例与版本分离：** 候选用例保存业务主体信息，用例版本保存具体内容。
4.  **版本不可覆盖：** 每次 AI 重新生成或人工修改均创建新版本。
5.  **审核记录版本化：** Python 校验、AI Reviewer、人工审核、Reviewer 确认均必须绑定具体用例版本。
6.  **历史记录可追溯：** 新版本不能覆盖旧版本的校验结果、审核结论和人工意见。
7.  **多租户隔离：** 所有组织级业务数据必须包含 `organization_id`，通过复合外键限制跨组织、跨项目关联。
8.  **业务状态独立：** 生成批次状态、AI Task 状态、候选用例状态和审核状态分别管理。

## 二、领域表清单

本领域共设计 9 张目标表。

| 序号 | 表名 | 表说明 |
| --- | --- | --- |
| 1 | `test_case_generation_batches` | 测试用例生成业务批次 |
| 2 | `test_case_batch_points` | 批次选点记录及测试点快照 |
| 3 | `test_case_generation_batch_tasks` | 业务批次与 AI Task 关联 |
| 4 | `test_case_candidates` | 候选测试用例主体 |
| 5 | `test_case_versions` | 测试用例版本历史 |
| 6 | `test_case_validations` | 自动化校验记录 |
| 7 | `test_case_review_records` | AI Reviewer 审核记录 |
| 8 | `test_case_manual_reviews` | 人工审核记录 |
| 9 | `test_case_reviewer_confirmations` | Reviewer 审核确认记录 |

### 2.1 与旧数据库的对应关系

旧数据库中已经存在 8 张测试用例相关表：

| 旧表名 | V2.0 目标表名 |
| --- | --- |
| `test_case_generation_batches` | `test_case_generation_batches` |
| `test_case_generation_batch_points` | `test_case_batch_points` |
| 无独立对应表 | `test_case_generation_batch_tasks` |
| `test_case_candidates` | `test_case_candidates` |
| `test_case_candidate_versions` | `test_case_versions` |
| `test_case_validation_records` | `test_case_validations` |
| `test_case_reviewer_records` | `test_case_review_records` |
| `test_case_manual_reviews` | `test_case_manual_reviews` |
| `test_case_reviewer_confirmations` | `test_case_reviewer_confirmations` |

V2.0 新增 `test_case_generation_batch_tasks`，用于规范业务批次与 AI Task 的一对多关系。

旧表名与目标表名的映射仅代表迁移方向，实际字段映射需要在正式迁移前依据旧数据库结构逐项核对。

---

## 三、公共字段与数据库规范

### 3.1 公共字段

本领域的组织级业务表统一包含：

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PRIMARY KEY | 记录唯一标识 |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

历史记录表以追加记录为主，不强制所有历史表都设置 `updated_at`。

### 3.2 数据类型规范

| 数据类型 | 使用场景 |
| --- | --- |
| UUID | 主键及关联 ID |
| VARCHAR | 名称、状态、类型 |
| TEXT | 描述、审核意见、错误信息 |
| INTEGER | 数量、顺序、版本号 |
| BOOLEAN | 开关状态 |
| TIMESTAMPTZ | 时间记录 |
| JSONB | 测试步骤、预期结果、配置及执行结果 |
| NUMERIC | 金额、成本等精确数值 |

### 3.3 多租户约束规范

所有组织级关联需要同时校验组织归属和业务归属。

例如：

*   候选用例必须属于对应组织和项目；
*   候选用例所属批次必须属于同一个组织和项目；
*   用例版本必须属于对应候选用例；
*   审核记录必须关联同一个候选用例的具体版本；
*   AI Task 必须属于对应组织及项目上下文。

不允许仅依靠应用层传入 UUID 来判断数据关联是否合法。

---

## 四、测试用例生成批次

### 4.1 表名

`test_case_generation_batches`

### 4.2 表职责

记录一次测试用例生成业务活动。

业务批次是用户可见的业务对象，不直接等同于 AI Task。

一个业务批次可以关联多个 AI Task，例如：

*   首次生成测试用例；
*   补充生成遗漏用例；
*   对部分用例重新生成；
*   用户主动发起再次生成。

### 4.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 批次 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `batch_name` | VARCHAR(200) | NOT NULL | 批次名称 |
| `status` | VARCHAR(32) | NOT NULL | 批次状态 |
| `generation_config` | JSONB | NOT NULL | 生成配置快照 |
| `selected_point_count` | INTEGER | NOT NULL DEFAULT 0 | 选中测试点数量 |
| `candidate_count` | INTEGER | NOT NULL DEFAULT 0 | 生成候选用例数量 |
| `requested_by_user_id` | UUID | NULL | 发起用户 |
| `started_at` | TIMESTAMPTZ | NULL | 开始时间 |
| `completed_at` | TIMESTAMPTZ | NULL | 完成时间 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

### 4.4 状态设计

`status` 建议使用以下值：

| 状态 | 说明 |
| --- | --- |
| `draft` | 草稿 |
| `pending` | 等待执行 |
| `running` | 执行中 |
| `completed` | 全部完成 |
| `partially_completed` | 部分完成 |
| `failed` | 执行失败 |
| `canceled` | 已取消 |

批次状态与 AI Task 状态分开管理。

一个批次可能包含多个任务，其中部分任务成功、部分任务失败，此时批次可以处于 `partially_completed`。

### 4.5 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   外键：`project_id` 关联 `projects.id`。
*   复合外键：`(organization_id, project_id)` 必须关联同组织项目。
*   复合唯一约束：`UNIQUE (organization_id, project_id, id)`。
*   检查约束：`selected_point_count >= 0`。
*   检查约束：`candidate_count >= 0`。
*   检查约束：`status` 必须属于规定状态集合。

### 4.6 索引设计

*   `idx_test_case_batches_org_project_created`：`(organization_id, project_id, created_at DESC)`。
*   `idx_test_case_batches_org_status`：`(organization_id, status, created_at DESC)`。

---

## 五、测试用例批次选点记录

### 5.1 表名

`test_case_batch_points`

### 5.2 表职责

记录测试用例生成批次选择的测试点。

每条记录不仅需要保存测试点主体 ID，还需要保存：

*   测试点历史版本 ID；
*   测试点当时的完整内容快照；
*   在批次中的选择顺序。

这样即使后续测试点发生修改，也不会影响已经生成的测试用例批次所使用的原始输入。

### 5.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 选点记录 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `batch_id` | UUID | NOT NULL | 生成批次 ID |
| `test_point_id` | UUID | NOT NULL | 测试点主体 ID |
| `test_point_history_id` | UUID | NOT NULL | 测试点历史版本 ID |
| `point_content_snapshot` | JSONB | NOT NULL | 测试点内容快照 |
| `selection_order` | INTEGER | NOT NULL | 批次选点顺序 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |

### 5.4 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   外键：`batch_id` 关联 `test_case_generation_batches.id`。
*   外键：`test_point_id` 关联 `test_points.id`。
*   外键：`test_point_history_id` 关联 `test_point_histories.id`。
*   复合外键：保证批次与项目、组织归属一致。
*   复合外键：保证历史版本属于指定测试点。
*   唯一约束：`UNIQUE (organization_id, project_id, batch_id, test_point_id)`。
*   检查约束：`selection_order >= 1`。

### 5.5 索引设计

*   `idx_case_batch_points_batch`：`(organization_id, batch_id, selection_order)`。
*   `idx_case_batch_points_history`：`(organization_id, test_point_history_id)`。

### 5.6 业务规则

1. 同一个测试点主体在同一测试用例生成批次中最多只能出现一次，且只能绑定一个 `test_point_history_id`；不允许同一主体的不同历史版本同时进入同一批次。
2.  必须引用测试点历史版本，不能只引用测试点主体。
3.  `point_content_snapshot` 保存当时实际参与 AI 生成的输入内容。
4.  快照创建后不允许被后续测试点修改覆盖。
5.  批次选点记录删除或修改需要受到批次状态和权限约束。
6.  后端创建批次和追加选点时必须按 `organization_id + batch_id + test_point_id` 校验唯一性；同一测试点主体再次选择任何历史版本均拒绝，返回 `DUPLICATE_TEST_POINT_IN_BATCH`。
7.  数据库 `UNIQUE (organization_id, batch_id, test_point_id)` 是最终一致性防线，并发重复插入由唯一约束拒绝。

---

## 六、测试用例批次与 AI Task 关联

### 6.1 表名

`test_case_generation_batch_tasks`

### 6.2 表职责

建立测试用例生成业务批次与 AI Task 的一对多关联。

该表是对已确认业务规则的数据库实现：

**一个测试用例生成业务批次允许关联多个 AI Task。**

不建议将 `task_id` 直接作为生成批次的单值字段，也不使用通用多态关联字段代替明确的业务关系。

### 6.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 关联记录 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `batch_id` | UUID | NOT NULL | 业务批次 ID |
| `task_id` | UUID | NOT NULL | AI Task ID |
| `task_role` | VARCHAR(40) | NOT NULL | 任务用途 |
| `execution_order` | INTEGER | NOT NULL | 执行顺序 |
| `relation_status` | VARCHAR(24) | NOT NULL | 关联处理状态 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |

### 6.4 task\_role 类型

| 类型 | 说明 |
| --- | --- |
| `initial_generation` | 首次生成 |
| `supplement_generation` | 补充生成 |
| `regeneration` | 重新生成 |
| `targeted_regeneration` | 定向重新生成 |

### 6.5 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   外键：`batch_id` 关联 `test_case_generation_batches.id`。
*   外键：`task_id` 关联 `ai_tasks.id`。
*   复合外键：确保批次、AI Task 的组织及项目上下文一致。
*   唯一约束：`UNIQUE (organization_id, batch_id, task_id)`。
*   唯一约束：`UNIQUE (organization_id, batch_id, execution_order)`。
*   检查约束：`execution_order >= 1`。

### 6.6 业务规则

1.  一个业务批次可以关联多个 AI Task。
2.  一个 AI Task 在同一批次中只能关联一次。
3.  普通技术重试仍由 `ai_task_attempts` 管理，不新增批次任务关联。
4.  用户主动重新生成并创建新的 AI Task 时，新增一条关联记录。
5.  业务关联状态与 AI Task 自身状态分开管理。

### 6.7 索引设计

*   `idx_case_batch_tasks_batch`：`(organization_id, batch_id)`。
*   `idx_case_batch_tasks_ai_task`：`(organization_id, task_id)`。

---

## 七、候选测试用例主体

### 7.1 表名

`test_case_candidates`

### 7.2 表职责

保存候选测试用例的业务主体信息。

候选用例主体负责记录：

*   所属组织和项目；
*   来源生成批次；
*   主要来源选点；
*   当前用例版本；
*   当前业务状态。

用例标题、步骤、预期结果等具体内容统一存放在 `test_case_versions`。

### 7.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 候选用例 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `generation_batch_id` | UUID | NOT NULL | 来源生成批次 |
| `source_batch_point_id` | UUID | NULL | 主要来源选点记录 |
| `current_version_id` | UUID | NULL | 当前用例版本 ID |
| `status` | VARCHAR(32) | NOT NULL | 候选用例状态 |
| `created_by_user_id` | UUID | NULL | 创建用户 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

### 7.4 状态设计

| 状态 | 说明 |
| --- | --- |
| `draft` | 草稿 |
| `generated` | 已生成 |
| `validating` | 校验中 |
| `reviewing` | 审核中 |
| `approved` | 当前版本已通过 |
| `rejected` | 当前版本已拒绝 |
| `needs_revision` | 需要修改 |
| `archived` | 已归档 |

### 7.5 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   外键：`generation_batch_id` 关联生成批次。
*   外键：`source_batch_point_id` 关联批次选点记录。
*   复合外键：确保候选用例与生成批次属于相同组织和项目。
*   复合外键：`(organization_id, project_id, generation_batch_id) → test_case_generation_batches(organization_id, project_id, id)`；`generation_batch_id` 必填。
*   可选来源选点复合外键：`(organization_id, project_id, generation_batch_id, source_batch_point_id) → test_case_batch_points(organization_id, project_id, batch_id, id)`；非空时必须属于同一批次。
*   复合唯一约束：`UNIQUE (organization_id, project_id, id)`。
*   `current_version_id` 通过复合外键引用自身候选用例的版本。

### 7.6 当前版本指针设计

`current_version_id` 必须保证指向当前候选用例自己的版本。

建议版本表建立：

`UNIQUE (organization_id, project_id, candidate_id, id)`

候选主体通过以下字段组合引用：

`(organization_id, project_id, id, current_version_id)`

确保当前版本与候选主体的组织、项目和候选 ID 完全一致。

由于候选主体与版本表之间存在循环引用，建议：

1.  先创建候选主体，`current_version_id` 暂时为 NULL；
2.  创建第一个版本；
3.  更新候选主体的 `current_version_id`；
4.  在同一事务中完成提交。

### 7.7 索引设计

*   `idx_case_candidates_batch`：`(organization_id, generation_batch_id)`。
*   `idx_case_candidates_status`：`(organization_id, project_id, status)`。
*   `idx_case_candidates_current_version`：`(organization_id, current_version_id)`。

---

## 八、测试用例版本

### 8.1 表名

`test_case_versions`

### 8.2 表职责

保存候选用例每一次生成和修改后的具体内容。

每次发生以下操作，都应创建新版本：

*   AI 首次生成；
*   AI 重新生成；
*   人工修改；
*   系统结构化调整；
*   外部数据导入。

历史版本创建后不可被新版本覆盖。

### 8.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 用例版本 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `candidate_id` | UUID | NOT NULL | 候选用例 ID |
| `version_number` | INTEGER | NOT NULL | 版本号 |
| `title` | VARCHAR(500) | NOT NULL | 用例标题 |
| `preconditions` | TEXT | NULL | 前置条件 |
| `steps` | JSONB | NOT NULL | 测试步骤 |
| `expected_results` | JSONB | NOT NULL | 预期结果 |
| `priority` | VARCHAR(20) | NULL | 用例优先级 |
| `tags` | JSONB | NOT NULL | 标签 |
| `case_content` | JSONB | NOT NULL | 完整结构化内容 |
| `change_type` | VARCHAR(32) | NOT NULL | 版本产生方式 |
| `change_summary` | TEXT | NULL | 版本变化说明 |
| `source_task_id` | UUID | NULL | 来源 AI Task |
| `created_by_user_id` | UUID | NULL | 创建用户 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 版本创建时间 |

### 8.4 change\_type 类型

| 类型 | 说明 |
| --- | --- |
| `ai_generated` | AI 首次生成 |
| `ai_regenerated` | AI 重新生成 |
| `manual_edit` | 人工修改 |
| `system_adjusted` | 系统结构化调整 |
| `imported` | 外部导入 |

### 8.5 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   外键：`candidate_id` 关联候选用例。
*   外键：`source_task_id` 关联 AI Task。
*   复合外键：确保候选用例属于同一组织和项目。
*   复合唯一约束：`UNIQUE (organization_id, project_id, candidate_id, id)`。
*   唯一约束：`UNIQUE (organization_id, candidate_id, version_number)`。
*   检查约束：`version_number >= 1`。
*   检查约束：`change_type` 必须属于规定类型集合。

### 8.6 JSONB 结构设计

`steps` 建议保存为数组：

```
[
  {
    "step": 1,
    "action": "进入指定功能页面",
    "data": "测试数据",
    "expected_result": "页面正常展示"
  }
]
```

`expected_results` 建议保存为数组：

```
[
  {
    "checkpoint": 1,
    "description": "操作完成后页面状态正确",
    "expected_value": "符合预期"
  }
]
```

具体字段结构应由后端统一 Pydantic Schema 定义，前后端共享同一套数据契约。

### 8.7 业务规则

1.  同一候选用例的版本号必须递增。
2.  版本号分配应在事务中锁定候选主体。
3.  历史版本内容不允许普通业务接口覆盖。
4.  新版本产生后，候选主体的 `current_version_id` 更新为新版本。
5.  校验与审核记录始终绑定实际被处理的版本。
6.  历史版本保留完整内容，不依赖当前版本反向推算。

### 8.8 索引设计

*   `idx_case_versions_candidate`：`(organization_id, candidate_id, version_number DESC)`。
*   `idx_case_versions_created`：`(organization_id, created_at DESC)`。
*   `idx_case_versions_source_task`：`(organization_id, source_task_id)`。

---

## 九、自动化校验记录

### 9.1 表名

`test_case_validations`

### 9.2 表职责

记录 Python 校验器或其他自动化校验程序对指定用例版本执行的校验结果。

一次用例版本可以有多条校验记录，每次执行均保留独立结果。

### 9.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 校验记录 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `candidate_id` | UUID | NOT NULL | 候选用例 ID |
| `test_case_version_id` | UUID | NOT NULL | 被校验版本 ID |
| `validator_type` | VARCHAR(40) | NOT NULL | 校验器类型 |
| `validator_version` | VARCHAR(80) | NULL | 校验器版本 |
| `status` | VARCHAR(24) | NOT NULL | 校验状态 |
| `result_summary` | TEXT | NULL | 校验摘要 |
| `result_details` | JSONB | NOT NULL | 详细校验结果 |
| `score` | NUMERIC(8,4) | NULL | 可选校验评分，评分口径未冻结前仅作扩展数据 |
| `error_count` | INTEGER | NOT NULL DEFAULT 0 | 错误数量 |
| `warning_count` | INTEGER | NOT NULL DEFAULT 0 | 警告数量 |
| `input_hash` | VARCHAR(128) | NULL | 输入内容摘要 |
| `started_at` | TIMESTAMPTZ | NULL | 开始时间 |
| `completed_at` | TIMESTAMPTZ | NULL | 完成时间 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |

### 9.4 状态设计

| 状态 | 说明 |
| --- | --- |
| `pending` | 等待校验 |
| `running` | 校验中 |
| `passed` | 校验通过 |
| `failed` | 校验未通过 |
| `error` | 校验程序异常 |
| `canceled` | 校验取消 |

`failed` 表示校验程序正常运行，但用例没有通过规则。

`error` 表示校验程序本身出现异常，无法得到有效结论。

### 9.5 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   复合外键：`(organization_id, project_id, candidate_id, test_case_version_id)` 引用 `test_case_versions` 对应唯一键。
*   `result_details` 不允许为 NULL。
*   校验结果只追加，不覆盖。

### 9.6 索引设计

*   `idx_case_validations_version`：`(organization_id, test_case_version_id, created_at DESC)`。
*   `idx_case_validations_candidate_status`：`(organization_id, candidate_id, status)`。

---

## 十、AI Reviewer 审核记录

### 10.1 表名

`test_case_review_records`

### 10.2 表职责

记录 AI Reviewer 对指定测试用例版本的审核过程和审核结论。

与 Python 自动校验不同，AI Reviewer 主要负责：

*   测试场景完整性；
*   测试步骤合理性；
*   前置条件完整性；
*   预期结果准确性；
*   业务逻辑覆盖；
*   用例质量和潜在遗漏。

### 10.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | AI 审核记录 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `candidate_id` | UUID | NOT NULL | 候选用例 ID |
| `test_case_version_id` | UUID | NOT NULL | 被审核版本 ID |
| `ai_task_id` | UUID | NULL | AI Task ID |
| `task_attempt_id` | UUID | NULL | AI Task 执行 Attempt |
| `reviewer_model_id` | UUID | NULL | Reviewer 模型配置 ID |
| `reviewer_type` | VARCHAR(50) | NOT NULL | Reviewer 类型 |
| `score` | NUMERIC(8,4) | NULL | 可选审核评分 |
| `prompt_version_id` | UUID | NULL | Prompt 版本 ID |
| `status` | VARCHAR(24) | NOT NULL | 执行状态 |
| `decision` | VARCHAR(24) | NULL | 审核结论 |
| `review_summary` | TEXT | NULL | 审核摘要 |
| `findings` | JSONB | NOT NULL | 问题明细 |
| `review_snapshot` | JSONB | NOT NULL | 审核输入快照（原始输入证据） |
| `review_result` | JSONB | NOT NULL | 规范化审核结果及结构化结论 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `completed_at` | TIMESTAMPTZ | NULL | 完成时间 |

### 10.4 状态与结论

`status`：

*   `pending`
*   `running`
*   `completed`
*   `failed`
*   `canceled`

`decision`：

*   `approved`
*   `rejected`
*   `needs_revision`
*   `warning`

执行状态和审核结论分开保存，不能将审核程序执行失败直接解释为审核不通过。

### 10.5 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   复合外键：绑定对应候选用例和精确版本。
*   外键：`ai_task_id` 关联 AI Task。
*   外键：`task_attempt_id` 关联 AI Task Attempt。
*   外键：`reviewer_model_id` 关联模型配置。
*   外键：`prompt_version_id` 关联 Prompt 版本。
*   `findings` 保存原始问题明细，`review_snapshot` 保存输入快照，`review_result` 保存规范化审核结果；三者语义不同，不得相互覆盖。

对于 AI Task、Attempt、模型配置和 Prompt 版本，应进一步建立对应的组织范围复合外键，确保审核执行上下文一致。

### 10.6 索引设计

*   `idx_case_reviews_version`：`(organization_id, test_case_version_id, created_at DESC)`。
*   `idx_case_reviews_candidate`：`(organization_id, candidate_id, created_at DESC)`。
*   `idx_case_reviews_task`：`(organization_id, ai_task_id)`。

---

## 十一、人工审核记录

### 11.1 表名

`test_case_manual_reviews`

### 11.2 表职责

记录测试人员或审核人员对指定用例版本进行的人工审核。

人工审核必须绑定具体版本，确保审核意见和审核结论对应当时实际看到的用例内容。

### 11.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 人工审核记录 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `candidate_id` | UUID | NOT NULL | 候选用例 ID |
| `test_case_version_id` | UUID | NOT NULL | 被审核版本 ID |
| `reviewer_user_id` | UUID | NULL | 审核用户 ID |
| `reviewer_name_snapshot` | VARCHAR(200) | NULL | 审核人名称快照 |
| `decision` | VARCHAR(24) | NOT NULL | 审核结论 |
| `comment` | TEXT | NULL | 审核意见 |
| `reviewed_at` | TIMESTAMPTZ | NULL | 实际审核时间 |
| `review_details` | JSONB | NOT NULL | 结构化审核内容 |
| `rejection_reason` | TEXT | NULL | 拒绝原因 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 审核时间 |

### 11.4 审核结论

| 结论 | 说明 |
| --- | --- |
| `approved` | 通过 |
| `rejected` | 不通过 |
| `needs_revision` | 需要修改 |

### 11.5 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   复合外键：绑定对应候选用例及精确版本。
*   外键：`reviewer_user_id` 关联用户，采用 `ON DELETE RESTRICT`。
*   审核用户必须属于对应组织，并拥有相应审核权限。
*   审核人被删除或离开组织后，历史审核记录仍需保留。
*   审核人 ID 可空，但一旦写入 User UUID，采用 `ON DELETE RESTRICT` 保留历史关联；名称快照仅作展示补充，不能替代 User 外键。

### 11.6 索引设计

*   `idx_case_manual_reviews_version`：`(organization_id, test_case_version_id, created_at DESC)`。
*   `idx_case_manual_reviews_reviewer`：`(organization_id, reviewer_user_id, created_at DESC)`。

### 11.7 业务规则

1.  每次人工审核新增一条记录。
2.  不允许直接覆盖原有审核意见。
3.  新版本产生后，原版本审核结果仍然保留。
4.  审核权限由组织成员角色及权限系统统一控制。

---

## 十二、Reviewer 确认记录

### 12.1 表名

`test_case_reviewer_confirmations`

### 12.2 表职责

记录 Reviewer 对指定版本的 AI Reviewer 审核结果进行最终确认的过程。

该表与 AI Reviewer 审核记录分开，避免将 AI 自动给出的审核结论直接视为业务流程最终确认。

### 12.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 确认记录 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `project_id` | UUID | NOT NULL | 所属项目 |
| `candidate_id` | UUID | NOT NULL | 候选用例 ID |
| `test_case_version_id` | UUID | NOT NULL | 被确认版本 ID |
| `review_record_id` | UUID | NULL | AI Reviewer 记录 ID |
| `confirmed_by_user_id` | UUID | NULL | Reviewer 确认用户 ID |
| `decision` | VARCHAR(24) | NOT NULL | 确认结论 |
| `comment` | TEXT | NULL | 确认意见 |
| `confirmed_at` | TIMESTAMPTZ | NULL | 实际确认时间 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 确认时间 |

### 12.4 确认结论

| 结论 | 说明 |
| --- | --- |
| `confirmed` | 确认审核结果 |
| `rejected` | 不接受审核结果 |
| `re_review` | 要求重新审核 |
| `needs_revision` | 要求修改用例 |

### 12.5 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   复合外键：绑定候选用例和具体版本。
*   外键：`review_record_id` 关联 AI Reviewer 记录。
*   外键：`confirmed_by_user_id` 关联用户，采用 `ON DELETE RESTRICT`。
*   如果填写 `review_record_id`，必须保证对应 AI Reviewer 记录属于相同组织、项目、候选用例和版本。
*   Reviewer 必须拥有对应组织中的确认权限。
*   确认记录采用追加方式，不覆盖历史确认。

### 12.6 索引设计

*   `idx_case_confirmations_version`：`(organization_id, test_case_version_id, created_at DESC)`。
*   `idx_case_confirmations_reviewer`：`(organization_id, confirmed_by_user_id, created_at DESC)`。

---

## 十三、九张表之间的关联关系

### 13.1 核心关系

| 主表 | 关联表 | 关系 | 说明 |
| --- | --- | --- | --- |
| `test_case_generation_batches` | `test_case_batch_points` | 1:N | 一个批次包含多个选点记录 |
| `test_case_generation_batches` | `test_case_generation_batch_tasks` | 1:N | 一个批次关联多个 AI Task |
| `test_case_generation_batches` | `test_case_candidates` | 1:N | 一个批次生成多个候选用例 |
| `test_case_candidates` | `test_case_versions` | 1:N | 一个候选用例拥有多个版本 |
| `test_case_versions` | `test_case_validations` | 1:N | 一个版本可执行多次自动校验 |
| `test_case_versions` | `test_case_review_records` | 1:N | 一个版本可有多条 AI Reviewer 记录 |
| `test_case_versions` | `test_case_manual_reviews` | 1:N | 一个版本可有多条人工审核记录 |
| `test_case_versions` | `test_case_reviewer_confirmations` | 1:N | 一个版本可有多条确认记录 |
| `test_case_review_records` | `test_case_reviewer_confirmations` | 1:N | 一条 AI Reviewer 记录可有多次确认 |

### 13.2 关系示意

```
test_case_generation_batches
    ├── test_case_batch_points
    ├── test_case_generation_batch_tasks
    └── test_case_candidates
            └── test_case_versions
                    ├── test_case_validations
                    ├── test_case_review_records
                    │       └── test_case_reviewer_confirmations
                    └── test_case_manual_reviews
```

### 13.3 关键约束

所有审核和校验记录均应关联 `test_case_versions.id`，而不是只关联 `test_case_candidates.id`。

候选用例主体的 `current_version_id` 仅用于快速获取当前版本，不能替代历史版本关联。

---

## 十四、核心业务规则

### 14.1 测试用例版本管理

*   候选用例主体与用例版本分离。
*   每次修改产生新版本。
*   历史版本不可覆盖。
*   当前版本指针始终指向最新有效业务版本。
*   历史审核结果不自动继承到新版本。

### 14.2 Python 校验与 AI Reviewer

Python 校验和 AI Reviewer 是两个独立处理流程：

| 对比项 | Python 校验 | AI Reviewer |
| --- | --- | --- |
| 主要职责 | 结构和规则校验 | 业务逻辑与质量审核 |
| 主要输入 | 用例结构化数据 | 用例内容及审核上下文 |
| 结果 | 校验结果 | 审核结论 |
| 历史记录 | `test_case_validations` | `test_case_review_records` |
| 版本关联 | 必须 | 必须 |

### 14.3 人工审核与 Reviewer 确认

*   人工审核和 Reviewer 确认分别保存。
*   两者均绑定具体版本。
*   每次审核或确认均保留独立记录。
*   用户权限统一由 RBAC 控制。

### 14.4 状态管理

需要区分以下状态：

| 状态类型 | 所属对象 | 说明 |
| --- | --- | --- |
| 批次状态 | `test_case_generation_batches` | 生成批次业务进度 |
| Task 状态 | `ai_tasks` | AI 任务执行进度 |
| 候选状态 | `test_case_candidates` | 当前候选用例业务状态 |
| 校验状态 | `test_case_validations` | 自动校验执行状态 |
| AI 审核状态 | `test_case_review_records` | AI Reviewer 执行状态 |
| 人工审核结论 | `test_case_manual_reviews` | 人工审核结果 |
| 确认结论 | `test_case_reviewer_confirmations` | Reviewer 确认结果 |

不同领域的状态不能直接混用。

---

## 十五、旧数据库迁移设计

### 15.1 旧表映射

| 旧数据库表 | V2.0 目标表 | 迁移策略 |
| --- | --- | --- |
| `test_case_generation_batches` | `test_case_generation_batches` | 保留批次业务信息 |
| `test_case_generation_batch_points` | `test_case_batch_points` | 补充历史版本映射及快照 |
| `test_case_candidates` | `test_case_candidates` | 保留候选主体 |
| `test_case_candidate_versions` | `test_case_versions` | 保留版本历史 |
| `test_case_validation_records` | `test_case_validations` | 保留校验历史 |
| `test_case_reviewer_records` | `test_case_review_records` | 保留 AI Reviewer 历史 |
| `test_case_manual_reviews` | `test_case_manual_reviews` | 保留人工审核历史 |
| `test_case_reviewer_confirmations` | `test_case_reviewer_confirmations` | 保留确认历史 |

`test_case_generation_batch_tasks` 属于 V2.0 新增关系表，旧库中不存在完全对应的独立目标结构。

### 15.2 迁移要求

1.  为旧记录建立旧 ID 与新 UUID 的映射。
2.  迁移用例版本时保留原有版本顺序。
3.  校验记录应尽可能绑定原始版本。
4.  AI Reviewer 记录应尽可能绑定原始版本。
5.  人工审核记录应尽可能绑定原始版本。
6.  无法确认版本关联的历史审核记录进入待核对清单。
7.  缺失的审核人、审核时间、模型信息不得伪造。
8.  原始 JSON 内容迁移前必须完成格式验证。
9.  旧批次与 AI Task 的关联必须从真实执行数据中提取。
10.  无法可靠识别的历史关联不得通过猜测补齐。
11.  迁移前必须按 `(organization_id, batch_id, test_point_id)` 检查旧选点记录重复组；同一主体出现多个历史版本时不得静默丢弃或任意选择，必须生成迁移异常清单并在人工裁定前阻断该批次的目标迁移。

### 15.3 迁移 ID 映射

建议在迁移过程中统一维护：

| 字段 | 说明 |
| --- | --- |
| `source_table` | 旧表名 |
| `source_id` | 旧记录 ID |
| `target_table` | 新表名 |
| `target_id` | 新 UUID |
| `migration_status` | 迁移状态 |
| `error_message` | 迁移错误 |
| `migrated_at` | 迁移时间 |

通过唯一约束避免重复迁移同一条旧记录。

---

## 十六、待确认业务规则

以下事项目前尚未得到明确确认，属于待冻结决策。

| 决策项 | 建议方案 | 设计影响 |
| --- | --- | --- |
| 人工修改后是否自动重新校验 | 新版本必须重新校验，触发时机由工作流配置决定 | 影响自动化流程 |
| 人工修改后是否自动触发 AI Reviewer | 默认不自动触发，可配置 | 影响 AI 成本及任务调度 |
| 旧版本通过、新版本待审核时的候选状态 | 以当前版本状态为准 | 避免错误继承历史通过状态 |
| Reviewer 确认是否允许多次 | 允许追加多次确认记录 | 保留确认历史 |
| Reviewer 确认是否必须引用 AI Reviewer 记录 | 建议允许为空 | 兼容人工审核后直接确认 |
| 一条用例是否可以来自多个测试点 | 需要进一步确认 | 决定是否新增候选用例与选点关联表 |

### 16.1 多测试点来源扩展

当前 `test_case_candidates.source_batch_point_id` 只记录主要来源选点。

如果产品确认一条测试用例允许同时来源于多个测试点，应新增：

`test_case_candidate_points`

建议字段：

| 字段名 | 数据类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 关联记录 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `candidate_id` | UUID | NOT NULL | 候选用例 ID |
| `batch_point_id` | UUID | NOT NULL | 批次选点 ID |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |

该表通过复合唯一约束防止重复来源，并通过复合外键保证候选用例和批次选点属于相同组织、项目和批次。

该扩展是否纳入 V2.0 第一版，需要产品规则确认后再冻结。

---

## 十七、数据库设计风险与注意事项

| 风险 | 影响 | 处理方案 |
| --- | --- | --- |
| 候选用例与版本之间存在循环外键 | 建表和创建记录顺序复杂 | 先创建主体和版本，再更新当前版本指针 |
| 并发创建版本 | 可能出现版本号冲突 | 锁定候选主体并在事务中分配版本号 |
| 历史审核只关联候选主体 | 无法还原审核时的具体内容 | 强制关联精确版本 |
| 批次选点不保存快照 | 测试点修改后历史输入发生变化 | 保存历史版本 ID 和内容快照 |
| 批次与 Task 混为一体 | 无法支持多次生成和补充生成 | 独立业务批次及关联表 |
| 多租户复合关联不足 | 可能产生跨组织数据引用 | 使用复合外键 |
| JSONB 内容缺乏统一结构 | 前后端数据格式不一致 | 使用统一 Pydantic Schema |
| 旧审核数据无法对应版本 | 历史追溯不完整 | 建立迁移异常清单，不伪造关联 |
| 候选状态继承旧版本审核结果 | 新版本可能错误显示通过 | 当前状态以当前版本为准 |

---

## 十八、0005 迁移实施顺序

建议本阶段 Alembic 迁移按以下顺序实施：

1.  创建 `test_case_generation_batches`。
2.  创建 `test_case_batch_points`。
3.  创建 `test_case_generation_batch_tasks`。
4.  创建 `test_case_candidates`。
5.  创建 `test_case_versions`。
6.  为候选用例增加当前版本复合外键。
7.  创建 `test_case_validations`。
8.  创建 `test_case_review_records`。
9.  创建 `test_case_manual_reviews`。
10.  创建 `test_case_reviewer_confirmations`。
11.  添加索引、CHECK 约束及完整复合外键。
12.  添加必要的数据库权限及历史版本保护机制。

候选主体与版本之间的循环引用需要分阶段创建约束，不应直接一次性创建所有互相引用的外键。

---

## 十九、本阶段设计验收标准

- [ ] 9 张目标表字段定义完整。
- [ ] 一个业务批次支持关联多个 AI Task。
- [ ] 批次选点保存测试点历史版本及内容快照。
- [ ] 候选用例主体与用例版本分离。
- [ ] 当前版本指针只能引用当前候选自己的版本。
- [ ] 历史版本不可覆盖。
- [ ] Python 校验绑定精确版本。
- [ ] AI Reviewer 绑定精确版本。
- [ ] 人工审核绑定精确版本。
- [ ] Reviewer 确认绑定精确版本。
- [ ] 历史审核记录不可被新版本覆盖。
- [ ] 多租户复合外键设计完整。
- [ ] 旧数据库 8 张表迁移映射明确。
- [ ] 历史缺失信息有异常处理策略。
- [ ] 待确认业务规则已明确列出。

---

## 二十、下一阶段

下一阶段进入：

**0006\_file\_storage：文件存储领域字段级数据库设计**

预计设计 4 张目标表：

1.  `stored_files`
2.  `file_storage_objects`
3.  `file_attachments`
4.  `file_storage_configs`

重点设计：

*   文件元数据与文件二进制内容分离；
*   本地存储、MinIO、S3 兼容存储；
*   需求文档源文件关联；
*   文件解析结果及元数据；
*   文件哈希和重复文件识别；
*   文件附件与业务对象关联；
*   文件删除及生命周期管理；
*   组织级文件隔离；
*   旧数据库文件迁移及完整性校验。

本阶段设计完成后，再继续 0007 Prompt 模板与版本管理、0008 审计和系统配置领域设计。

### AUTH-06 历史操作者外键删除策略同步

以下字段统一采用 ON DELETE RESTRICT，保留 User 逻辑删除后的历史 UUID 关联：
- test_case_generation_batches.requested_by_user_id
- test_case_candidates.created_by_user_id
- test_case_versions.created_by_user_id
- test_case_manual_reviews.reviewer_user_id
- test_case_reviewer_confirmations.confirmed_by_user_id

本文件现有目标表名称为 test_case_reviewer_confirmations，而已确认的外键清单使用 test_case_reviewer_confirmations。为避免未经确认的表重命名，本次保留本文件现有表名，正式整合时须统一表名。Reviewer 名称快照不能替代 User 外键；User 最终物理删除仍受上述历史记录外键约束。

## MERGE-02 补充：测试用例领域九表复合外键矩阵

| 子表 | 父表 | 子列 → 父候选键 |
|---|---|---|
| test_case_generation_batches | projects | (org,project) → (org,id) |
| test_case_batch_points | batches | (org,project,batch_id) → (org,project,id) |
| test_case_batch_points | test_points | (org,project,test_point_id) → 同列 |
| test_case_batch_points | histories | (org,project,test_point_id,test_point_history_id) → (org,project,test_point_id,id) |
| test_case_generation_batch_tasks | batches | (org,project,batch_id) → (org,project,id) |
| test_case_generation_batch_tasks | ai_tasks | (org,project,task_id) → (org,project,id) |
| test_case_candidates | batches | (org,project,generation_batch_id) → (org,project,id) |
| test_case_candidates | batch_points | (org,project,generation_batch_id,source_batch_point_id) → 对应候选键 |
| test_case_versions | candidates | (org,project,candidate_id) → (org,project,id) |
| test_case_versions | ai_tasks | (org,project,source_task_id) → (org,project,id)，可空 |
| test_case_validations/review_records/manual_reviews/reviewer_confirmations | versions | (org,project,candidate_id,test_case_version_id) → (org,project,candidate_id,id) |
| test_case_review_records | tasks/attempts | (org,project,ai_task_id)；(org,ai_task_id,task_attempt_id) |
| test_case_review_records | model_configs/prompt_versions | ID FK + 作用域/Provider 一致性触发器 |
| test_case_manual_reviews | memberships | (org,reviewer_user_id) → (org,user_id) |
| test_case_reviewer_confirmations | review_records | (org,project,candidate_id,test_case_version_id,review_record_id) → 同版本审核记录 |
| test_case_reviewer_confirmations | memberships | (org,confirmed_by_user_id) → (org,user_id) |

所有父候选键必须真实存在；current_version_id 使用 (org,project,id,current_version_id) 循环复合 FK，后置创建。可选引用整组为空或整组有效。审核/确认用户外键 RESTRICT；Membership 历史行保留。AI 执行上下文中的 Model/Prompt 作用域也必须校验。


## MERGE-02 补充：0005 九张表字段级候选键与复合外键冻结草案

### 父表候选键（必须在 FK 前建立）

- `test_case_generation_batches`：`UNIQUE (organization_id, project_id, id)`。
- `test_case_batch_points`：`UNIQUE (organization_id, project_id, batch_id, id)`；如需按选点精确关联，再建立 `UNIQUE (organization_id, project_id, batch_id, test_point_id, id)`。
- `test_case_generation_batch_tasks`：`UNIQUE (organization_id, project_id, batch_id, task_id)`。
- `test_case_candidates`：`UNIQUE (organization_id, project_id, id)`。
- `test_case_versions`：`UNIQUE (organization_id, project_id, candidate_id, id)`。
- `test_case_review_records`：`UNIQUE (organization_id, project_id, candidate_id, test_case_version_id, id)`。
- 被引用的上游表必须提供既有候选键：projects(org,id)、test_points(org,project,id)、test_point_histories(org,project,test_point,id)、ai_tasks(org,project,id)、ai_task_attempts(org,task,id)。

### 九张表必须建立的引用

```sql
-- 批次与项目
FOREIGN KEY (organization_id, project_id)
REFERENCES projects (organization_id, id)
ON DELETE RESTRICT;

-- 批次选点：批次、测试点主体、精确历史版本
FOREIGN KEY (organization_id, project_id, batch_id)
REFERENCES test_case_generation_batches (organization_id, project_id, id)
ON DELETE RESTRICT;

FOREIGN KEY (organization_id, project_id, test_point_id)
REFERENCES test_points (organization_id, project_id, id)
ON DELETE RESTRICT;

FOREIGN KEY (organization_id, project_id, test_point_id, test_point_history_id)
REFERENCES test_point_histories (organization_id, project_id, test_point_id, id)
ON DELETE RESTRICT;

-- 批次与 AI Task：必须同组织、同项目
FOREIGN KEY (organization_id, project_id, batch_id)
REFERENCES test_case_generation_batches (organization_id, project_id, id)
ON DELETE RESTRICT;

FOREIGN KEY (organization_id, project_id, ai_task_id)
REFERENCES ai_tasks (organization_id, project_id, id)
ON DELETE RESTRICT;

-- 候选主体与批次/主要来源选点
FOREIGN KEY (organization_id, project_id, generation_batch_id)
REFERENCES test_case_generation_batches (organization_id, project_id, id)
ON DELETE RESTRICT;

FOREIGN KEY (organization_id, project_id, generation_batch_id, source_batch_point_id)
REFERENCES test_case_batch_points (organization_id, project_id, batch_id, id)
ON DELETE RESTRICT;

-- 版本与候选主体、来源 Task
FOREIGN KEY (organization_id, project_id, candidate_id)
REFERENCES test_case_candidates (organization_id, project_id, id)
ON DELETE RESTRICT;

FOREIGN KEY (organization_id, project_id, source_task_id)
REFERENCES ai_tasks (organization_id, project_id, id)
ON DELETE RESTRICT;

-- 校验、AI 审核、人工审核、Reviewer 确认都绑定精确版本
FOREIGN KEY (organization_id, project_id, candidate_id, test_case_version_id)
REFERENCES test_case_versions (organization_id, project_id, candidate_id, id)
ON DELETE RESTRICT;
```

上面为约束列组合规范；实际 DDL 生成时每条约束必须分配唯一名称并放入对应子表，不得把同一段 SQL 原样重复创建在多张表。

### AI Reviewer 执行上下文

- `test_case_review_records.ai_task_id` 与 `task_attempt_id` 作为一个可选引用组：两者必须同时 NULL 或同时非 NULL；非 NULL 时用 `(organization_id,ai_task_id,task_attempt_id)` → `ai_task_attempts(organization_id,task_id,id)`。
- AI Task 本身另用 `(organization_id,project_id,ai_task_id)` → `ai_tasks(organization_id,project_id,id)`，防止 Reviewer Task 属于其他项目。
- `reviewer_model_id`、`prompt_version_id` 非 NULL 时必须验证其平台/组织作用域允许当前审核组织；Model 还必须属于实际 Provider。复用 0003/0007 的 NULL-safe 触发器模式，不得只验证 ID 存在。
- 人工审核 `reviewer_user_id`、确认 `confirmed_by_user_id` 非 NULL 时，分别用 `(organization_id,user_id)` 引用 `memberships(organization_id,user_id)`；Membership 保留 removed/suspended 历史行。
- `test_case_reviewer_confirmations.review_record_id` 非 NULL 时，必须使用 `(organization_id,project_id,candidate_id,test_case_version_id,review_record_id)` 复合 FK，确认记录不能引用另一候选或另一版本的审核记录。

### 可选引用与删除规则

- source_batch_point_id、source_task_id、review_record_id、reviewer_user_id、confirmed_by_user_id 等可空引用，必须明确整组 NULL 或整组有效；不允许部分列 NULL 绕过 MATCH SIMPLE。
- Candidate.current_version_id 使用 `(organization_id,project_id,id,current_version_id)` → `test_case_versions(organization_id,project_id,candidate_id,id)`，在候选和版本表创建后分阶段添加。
- 所有批次、选点、候选、版本、校验、审核和确认历史 FK 使用 ON DELETE RESTRICT。
- 此矩阵不决定测试用例审核通过策略或发布门禁；不得套用 0004 测试点策略。



## D01～D05 正式字段同步覆盖条款（2026-12-02）

本节为本领域前文字段表和 MERGE-02 示例列名的规范覆盖条款；如早期段落存在名称冲突，以本节及对应表的规范字段为准。

### D01 批次字段

`test_case_generation_batches` 的规范字段为 `batch_name VARCHAR(200) NOT NULL`、`generation_config JSONB NOT NULL`、`selected_point_count INTEGER NOT NULL DEFAULT 0`、`candidate_count INTEGER NOT NULL DEFAULT 0`。旧字典中的 `name` 迁移为 `batch_name`。`total_count`、`completed_count`、`failed_count` 暂不进入目标结构；它们是待判定口径的旧统计字段，禁止直接映射到选点数或候选数。其业务计量对象和重算规则冻结前，迁移时保留原值至迁移暂存/异常审计数据。

### D02 批次 Task 关联

`test_case_generation_batch_tasks` 统一使用 `task_id`、`task_role`、`execution_order`、`relation_status`。其中 `task_id` 引用 `ai_tasks(organization_id, project_id, id)`；关联状态与 AI Task 自身状态分离。历史 `ai_task_id` 原值映射 `task_id`；`relation_type` 仅经枚举映射后迁移为 `task_role`；历史状态未知或混合 Task 状态语义时隔离，不静默回填。无法从历史记录证明顺序时不得伪造 `execution_order`。

### D03 Candidate 来源

`generation_batch_id UUID NOT NULL` 是候选主体的必填来源批次；`source_batch_point_id UUID NULL` 是可选主要来源选点。非空时必须属于该候选的 `generation_batch_id`。旧 `origin_batch_id` 只可按原值映射；缺失或跨项目来源进入异常清单，不得补造批次。当前字段只表达零个或一个主要来源选点，不代表支持多对多来源。

### D04 Candidate 当前版本复合 FK

Candidate 表没有 `candidate_id` 列，当前版本指针必须以自身主键 `id` 作为候选上下文：

```sql
FOREIGN KEY (organization_id, project_id, id, current_version_id)
REFERENCES test_case_versions (organization_id, project_id, candidate_id, id)
ON DELETE RESTRICT;
```

父表必须先建立 `UNIQUE (organization_id, project_id, candidate_id, id)`。该循环 FK 在两表创建后添加；当前版本指针允许 NULL。

### D05 版本与审核/校验字段

`test_case_validations`、`test_case_review_records`、`test_case_manual_reviews`、`test_case_reviewer_confirmations` 统一使用 `test_case_version_id`，且复合引用列为 `(organization_id, project_id, candidate_id, test_case_version_id)`。AI Reviewer 的实际执行上下文仍使用 `ai_task_id` + `task_attempt_id`，模型字段使用 `reviewer_model_id`。Review Record 的 `findings`、`review_snapshot` 和 `review_result` 分别表示原始发现、输入快照和规范化审核结果，不互相替代。

历史内容字段转换须按 JSON Schema 迁移：`expected_result` → `expected_results` 需按约定包装为数组；`content_snapshot` → `case_content` 保留 JSONB 原值并校验结构；`change_reason` → `change_summary` 可保留原文。未通过结构校验的记录隔离，不能静默丢弃或填造缺失值。

**验收状态：** 本节为静态设计规范同步，不等于 Alembic 迁移已实现或 PostgreSQL 约束已执行；D01～D05 均保持 `pending`，直至迁移、数据核验及 PostgreSQL 正负向测试完成。
