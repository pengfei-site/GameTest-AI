# 0004_test_point_domain：测试点领域 DDL 设计
## 0004\_test\_point\_domain：测试点领域 DDL 设计

**文档状态：** DDL 设计稿  
**迁移编号：** `0004_test_point_domain`  
**目标数据库：** PostgreSQL 16+  
**目标表数量：** 11 张

---

## 一、设计范围

本次创建 11 张表：

| 序号 | 表名 | 用途 |
| --- | --- | --- |
| 1 | `test_point_batches` | 测试点生成业务批次 |
| 2 | `test_points` | 测试点主体 |
| 3 | `test_point_histories` | 测试点历史版本 |
| 4 | `test_point_sources` | 测试点与需求分析来源关联 |
| 5 | `test_point_batch_tasks` | 测试点业务批次与 AI Task 关联 |
| 6 | `test_point_review_records` | 测试点历史版本的 AI Reviewer 审核记录（追加式） |
| 7 | `test_point_manual_reviews` | 测试点历史版本的人工审核记录（追加式） |
| 8 | `test_point_reviewer_confirmations` | AI Reviewer 审核轮次中的多人确认记录 |
| 9 | `test_point_validations` | 测试点历史版本的 Python Validator 执行与重试记录 |
| 10 | `test_point_version_statuses` | 测试点历史版本的审核与质量校验状态汇总 |
| 11 | `ai_task_regeneration_sources` | 用户主动重新生成的新 Task 与来源 Task、批次、历史版本的逐条追溯关系 |

### 核心关系

```
projects
   │
   ├── requirement_analyses
   │
   └── test_point_batches
             │
             ├── test_point_batch_tasks ── ai_tasks
             │
             └── test_points
                    │
                    └── test_point_histories
                            ├── test_point_sources
                            │       └── requirement_analyses
                            ├── test_point_version_statuses
                            └── ai_task_regeneration_sources
                                    ├── 新 Task / 新批次
                                    └── 来源 Task / 来源批次 / 来源历史版本
```

设计原则：

*   测试点主体与测试点历史版本分离。
*   测试点内容变化时新增历史记录，不覆盖历史。
*   一个测试点可以有多个需求分析来源。
*   来源必须绑定具体测试点历史版本。
*   人工修改成功保存后，必须为新历史版本自动创建 Python Validator 校验任务；版本与入队记录原子提交。
*   业务批次与 AI Task 使用专用关联表。
*   一个业务批次可以关联多个 AI Task。
*   一个 AI Task 可以产生多个测试点候选结果，但业务结果必须经过明确的归属和确认流程。

---

## 二、核心业务规则

### 1\. 测试点主体与历史版本分离

例如：

```
测试点 TP001
    │
    ├── History V1
    │      ├── 标题：验证登录成功
    │      └── 内容：原始测试点描述
    │
    ├── History V2
    │      ├── 标题：验证账号密码登录成功
    │      └── 内容：补充账号密码条件
    │
    └── History V3
           ├── 标题：验证账号密码及异常登录
           └── 内容：增加异常情况
```

`test_points` 表负责维护测试点的稳定身份和当前版本指针。

`test_point_histories` 保存每次内容变化。

历史版本不允许被新内容覆盖。

### 2\. 测试点允许多个需求分析来源

一个测试点可能同时来源于：

*   需求文档 A 的分析结果。
*   需求文档 B 的分析结果。
*   同一需求文档不同版本的分析结果。

例如：

```
测试点 TP001
    │
    ├── 来源 1：需求分析 A1
    ├── 来源 2：需求分析 A2
    └── 来源 3：需求分析 B1
```

来源关系必须绑定测试点的具体历史版本，避免后来修改测试点后，历史来源关系被错误覆盖。

### 3\. 批次与 AI Task 一对多

```
测试点生成批次 B001
    │
    ├── AI Task T001
    ├── AI Task T002
    └── AI Task T003
```

每条关联记录保存任务用途、顺序和执行信息。

技术重试仍由 AI Task 内部的 Attempt 管理，不会新增批次关联记录。

---

## 三、DDL 草案

### 1\. test\_point\_batches

测试点生成业务批次。

```
CREATE TABLE test_point_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,

    batch_number INTEGER NOT NULL,

    name VARCHAR(200),

    status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'queued',
            'running',
            'partially_completed',
            'completed',
            'failed',
            'canceled',
            'obsolete'
        )),

    generation_config JSONB NOT NULL DEFAULT '{}'::JSONB,

    total_tasks INTEGER NOT NULL DEFAULT 0,
    completed_tasks INTEGER NOT NULL DEFAULT 0,
    failed_tasks INTEGER NOT NULL DEFAULT 0,

    total_points INTEGER NOT NULL DEFAULT 0,

    requested_by UUID,

    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_test_point_batches_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_test_point_batches_org_project_id
        UNIQUE (organization_id, project_id, id),

    CONSTRAINT uq_test_point_batches_number
        UNIQUE (organization_id, project_id, batch_number),

    CONSTRAINT fk_test_point_batches_project
        FOREIGN KEY (organization_id, project_id)
        REFERENCES projects(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_test_point_batches_requested_by
        FOREIGN KEY (requested_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_test_point_batches_number
        CHECK (batch_number > 0),

    CONSTRAINT ck_test_point_batches_counters
        CHECK (
            total_tasks >= 0
            AND completed_tasks >= 0
            AND failed_tasks >= 0
            AND total_points >= 0
        )
);
```

索引：

```
CREATE INDEX idx_test_point_batches_project
    ON test_point_batches(
        organization_id,
        project_id,
        created_at DESC
    );

CREATE INDEX idx_test_point_batches_status
    ON test_point_batches(organization_id, status);
```

#### 字段说明

| 字段 | 说明 |
| --- | --- |
| `project_id` | 所属项目 |
| `batch_number` | 项目内批次序号 |
| `name` | 批次名称 |
| `status` | 业务批次状态 |
| `generation_config` | 本次生成配置快照 |
| `total_tasks` | 关联 AI Task 数量 |
| `completed_tasks` | 完成的 Task 数量 |
| `failed_tasks` | 失败的 Task 数量 |
| `total_points` | 本批次产生的测试点数量 |
| `requested_by` | 发起用户 |

#### 业务规则

*   一个项目可以有多个测试点生成批次。
*   同一项目的批次编号不可重复。
*   批次状态根据关联 Task 和业务结果汇总。
*   任务失败不一定代表整个批次失败。
*   如果部分任务成功，批次可以处于 `partially_completed`。
*   `generation_config` 保存用户提交的生成配置快照。

计数字段属于汇总数据，不能由前端直接传入。应由服务端在事务中维护，或通过统计查询计算。

---

### 2\. test\_points

测试点主体表。

```
CREATE TABLE test_points (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,

    current_history_id UUID,

    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN (
            'active',
            'archived',
            'deleted'
        )),

    created_by UUID,
    updated_by UUID,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archived_at TIMESTAMPTZ,

    CONSTRAINT uq_test_points_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_test_points_org_project_id
        UNIQUE (organization_id, project_id, id),

    CONSTRAINT fk_test_points_project
        FOREIGN KEY (organization_id, project_id)
        REFERENCES projects(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_test_points_created_by
        FOREIGN KEY (created_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_test_points_updated_by
        FOREIGN KEY (updated_by)
        REFERENCES users(id)
        ON DELETE RESTRICT
);
```

索引：

```
CREATE INDEX idx_test_points_project
    ON test_points(
        organization_id,
        project_id,
        created_at DESC
    );

CREATE INDEX idx_test_points_status
    ON test_points(organization_id, project_id, status);
```

#### 设计说明

测试点主体不直接存储标题、描述等可变内容。

这些字段放入历史版本表。

这样做的好处是：

*   可以保留完整修改历史。
*   可以还原过去某个时间点的测试点内容。
*   可以追踪不同版本的来源。
*   可以明确测试用例究竟使用了哪个测试点版本。

`current_history_id` 指向当前有效版本。

---

### 3\. test\_point\_histories

测试点历史版本表。

```
CREATE TABLE test_point_histories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    test_point_id UUID NOT NULL,

    version_number INTEGER NOT NULL,

    title VARCHAR(255) NOT NULL,
    content TEXT NOT NULL,

    category VARCHAR(100),
    priority VARCHAR(30),

    tags JSONB NOT NULL DEFAULT '[]'::JSONB,

    change_type VARCHAR(30) NOT NULL DEFAULT 'created'
        CHECK (change_type IN (
            'created',
            'ai_generated',
            'manual_updated',
            'ai_regenerated',
            'imported'
        )),

    change_summary TEXT,

    source_batch_id UUID,
    source_ai_task_id UUID,

    created_by UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_test_point_histories_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_test_point_histories_org_project_id
        UNIQUE (organization_id, project_id, id),

    CONSTRAINT uq_test_point_histories_org_project_batch_id
        UNIQUE (organization_id, project_id, source_batch_id, id),

    CONSTRAINT uq_test_point_histories_org_project_source_task_history
        UNIQUE (organization_id, project_id, source_batch_id, source_ai_task_id, id),

    CONSTRAINT uq_test_point_histories_point_version
        UNIQUE (
            organization_id,
            test_point_id,
            version_number
        ),

    CONSTRAINT uq_test_point_histories_point_history
        UNIQUE (
            organization_id,
            project_id,
            test_point_id,
            id
        ),

    CONSTRAINT fk_test_point_histories_point
        FOREIGN KEY (
            organization_id,
            project_id,
            test_point_id
        )
        REFERENCES test_points(
            organization_id,
            project_id,
            id
        )
        ON DELETE RESTRICT,

    CONSTRAINT fk_test_point_histories_batch
        FOREIGN KEY (organization_id, project_id, source_batch_id)
        REFERENCES test_point_batches(organization_id, project_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_test_point_histories_created_by
        FOREIGN KEY (created_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_test_point_histories_version
        CHECK (version_number > 0),

    CONSTRAINT ck_test_point_histories_source_task_requires_batch
        CHECK (source_ai_task_id IS NULL OR source_batch_id IS NOT NULL)
);
```

索引：

```
CREATE INDEX idx_test_point_histories_point
    ON test_point_histories(
        organization_id,
        test_point_id,
        version_number DESC
    );

CREATE INDEX idx_test_point_histories_project
    ON test_point_histories(
        organization_id,
        project_id,
        created_at DESC
    );

CREATE INDEX idx_test_point_histories_batch
    ON test_point_histories(source_batch_id)
    WHERE source_batch_id IS NOT NULL;

CREATE INDEX idx_test_point_histories_source_task
    ON test_point_histories(organization_id, source_batch_id, source_ai_task_id)
    WHERE source_ai_task_id IS NOT NULL;
```

#### 字段说明

| 字段 | 说明 |
| --- | --- |
| `version_number` | 同一测试点内的版本序号 |
| `title` | 测试点标题 |
| `content` | 测试点详细描述 |
| `category` | 测试点分类 |
| `priority` | 测试优先级 |
| `tags` | 标签 |
| `change_type` | 本次版本变化类型 |
| `change_summary` | 修改摘要 |
| `source_batch_id` | 产生该版本的业务批次 |
| `source_ai_task_id` | 实际产生该版本的 AI Task；V2 新建 AI 生成版本必须填写，并通过批次-Task 关联外键确认 Task 确实属于来源批次；人工编辑或无法证明来源的 legacy 版本可为空 |

#### 版本规则

*   新建测试点时创建 V1。
*   AI 重新生成后创建新版本。
*   人工修改后创建新版本。
*   历史版本不得直接覆盖。
*   版本编号在同一个测试点内递增。

创建历史版本与更新当前版本指针必须在同一个数据库事务内完成。

建议使用锁定测试点主体行的方式分配版本号，避免两个并发编辑请求生成相同版本号。

#### 当前版本外键

在历史表创建完成后添加：

```
ALTER TABLE test_points
ADD CONSTRAINT fk_test_points_current_history
FOREIGN KEY (
    organization_id,
    project_id,
    id,
    current_history_id
)
REFERENCES test_point_histories(
    organization_id,
    project_id,
    test_point_id,
    id
)
ON DELETE RESTRICT;
```

这确保当前历史版本属于当前测试点和项目。

新建测试点时可以先创建主体，再创建 V1，最后更新 `current_history_id`。

---

### 4\. test\_point\_sources

测试点与需求分析来源关联表。

这是本批次最重要的关系表之一。

一个测试点历史版本可以关联多个需求分析来源。

```
CREATE TABLE test_point_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,

    test_point_id UUID NOT NULL,
    test_point_history_id UUID NOT NULL,

    requirement_analysis_id UUID NOT NULL,

    source_type VARCHAR(30) NOT NULL DEFAULT 'requirement_analysis'
        CHECK (source_type IN (
            'requirement_analysis'
        )),

    source_reference JSONB NOT NULL DEFAULT '{}'::JSONB,

    relevance_note TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_test_point_sources_relation
        UNIQUE (
            organization_id,
            test_point_history_id,
            requirement_analysis_id
        ),

    CONSTRAINT fk_test_point_sources_history
        FOREIGN KEY (
            organization_id,
            project_id,
            test_point_id,
            test_point_history_id
        )
        REFERENCES test_point_histories(
            organization_id,
            project_id,
            test_point_id,
            id
        )
        ON DELETE RESTRICT,

    CONSTRAINT fk_test_point_sources_analysis
        FOREIGN KEY (
            organization_id,
            project_id,
            requirement_analysis_id
        )
        REFERENCES requirement_analyses(
            organization_id,
            project_id,
            id
        )
        ON DELETE RESTRICT
);
```

索引：

```
CREATE INDEX idx_test_point_sources_history
    ON test_point_sources(
        organization_id,
        test_point_history_id
    );

CREATE INDEX idx_test_point_sources_analysis
    ON test_point_sources(
        organization_id,
        requirement_analysis_id
    );

CREATE INDEX idx_test_point_sources_point
    ON test_point_sources(
        organization_id,
        test_point_id
    );
```

#### 关联规则

例如：

```
测试点 TP001
    │
    └── History V2
           │
           ├── 需求分析 A1
           ├── 需求分析 A2
           └── 需求分析 B1
```

来源关系绑定 `test_point_history_id`，而不是只绑定 `test_point_id`。

这样当测试点更新到 V3 时，V2 的来源关系不会自动改变。

#### source\_reference

用于保存更细粒度的来源信息，例如：

```
{
  "requirement_section": "登录模块",
  "question_key": "login-rule-001",
  "source_excerpt": "用户连续输错密码后需要触发限制"
}
```

注意：

*   `requirement_analysis_id` 是正式关联。
*   `source_reference` 是辅助定位快照。
*   不应该只把来源 ID 存入 JSON。
*   如果以后要引用具体需求问题，建议在问题确认领域增加稳定的问题主体 ID，再建立明确外键。

#### 来源完整性

上面的复合外键假设 `requirement_analyses` 有：

```
UNIQUE (organization_id, project_id, id)
```

如果第二批正式 DDL 尚未加入该约束，需要在后续迁移中补充后再创建来源表。

---

### 5\. test\_point\_batch\_tasks

测试点生成业务批次与 AI Task 关联表。

一个业务批次可以关联多个 AI Task。

```
CREATE TABLE test_point_batch_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,

    batch_id UUID NOT NULL,
    ai_task_id UUID NOT NULL,

    task_role VARCHAR(50) NOT NULL DEFAULT 'generation',

    execution_order INTEGER NOT NULL DEFAULT 1,

    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'running',
            'succeeded',
            'failed',
            'canceled',
            'skipped'
        )),

    is_required BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_test_point_batch_tasks_relation
        UNIQUE (organization_id, project_id, batch_id, ai_task_id),

    CONSTRAINT uq_test_point_batch_tasks_order
        UNIQUE (
            organization_id,
            project_id,
            batch_id,
            execution_order
        ),

    CONSTRAINT fk_test_point_batch_tasks_batch
        FOREIGN KEY (organization_id, project_id, batch_id)
        REFERENCES test_point_batches(organization_id, project_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_test_point_batch_tasks_task
        FOREIGN KEY (organization_id, project_id, ai_task_id)
        REFERENCES ai_tasks(organization_id, project_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_test_point_batch_tasks_order
        CHECK (execution_order > 0)
);
```

索引：

```
CREATE INDEX idx_test_point_batch_tasks_batch
    ON test_point_batch_tasks(
        organization_id,
        project_id,
        batch_id,
        execution_order
    );

CREATE INDEX idx_test_point_batch_tasks_task
    ON test_point_batch_tasks(organization_id, project_id, ai_task_id);

CREATE INDEX idx_test_point_batch_tasks_status
    ON test_point_batch_tasks(
        organization_id,
        batch_id,
        status
    );

ALTER TABLE test_point_histories
ADD CONSTRAINT fk_test_point_histories_source_batch_task
    FOREIGN KEY (organization_id, project_id, source_batch_id, source_ai_task_id)
    REFERENCES test_point_batch_tasks(organization_id, project_id, batch_id, ai_task_id)
    ON DELETE RESTRICT;

ALTER TABLE test_point_histories
ADD CONSTRAINT ck_test_point_histories_source_pair
CHECK (
    (source_batch_id IS NULL AND source_ai_task_id IS NULL)
    OR
    (source_batch_id IS NOT NULL AND source_ai_task_id IS NOT NULL)
);
```

#### task\_role 建议

```
generation       测试点生成
regeneration     测试点重新生成
review           AI 审核
supplement       补充生成
```

#### 为什么单独建立关联表？

因为业务批次与 AI Task 并不是一对一。

例如：

```
批次 B001
    ├── Task T001：分析需求模块 A
    ├── Task T002：分析需求模块 B
    ├── Task T003：合并测试点
    └── Task T004：AI 质量检查
```

关联表能够保留：

*   任务用途。
*   执行顺序。
*   是否为必需任务。
*   当前任务在批次中的状态。

普通技术重试由 `ai_task_attempts` 负责，不需要新增批次关联记录。

---

### 6. ai_task_regeneration_sources

用户主动重新生成时，新业务批次及新 AI Task 必须通过本表逐条记录来源任务、来源批次和来源测试点历史版本。一个新 Task 可以引用多个来源 Task / 批次 / 历史版本；每条记录表示一个明确的来源版本，不使用 JSON 多态 ID 代替外键。

```
CREATE TABLE ai_task_regeneration_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,

    new_batch_id UUID NOT NULL,
    new_ai_task_id UUID NOT NULL,

    source_batch_id UUID NOT NULL,
    source_ai_task_id UUID NOT NULL,
    source_test_point_history_id UUID NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_ai_task_regeneration_sources_version
        UNIQUE (organization_id, new_ai_task_id, source_test_point_history_id),

    CONSTRAINT fk_ai_task_regeneration_sources_new_batch
        FOREIGN KEY (organization_id, project_id, new_batch_id)
        REFERENCES test_point_batches(organization_id, project_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_regeneration_sources_new_task
        FOREIGN KEY (organization_id, project_id, new_ai_task_id)
        REFERENCES ai_tasks(organization_id, project_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_regeneration_sources_source_batch
        FOREIGN KEY (organization_id, project_id, source_batch_id)
        REFERENCES test_point_batches(organization_id, project_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_regeneration_sources_source_task
        FOREIGN KEY (organization_id, project_id, source_ai_task_id)
        REFERENCES ai_tasks(organization_id, project_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_regeneration_sources_new_batch_task
        FOREIGN KEY (organization_id, project_id, new_batch_id, new_ai_task_id)
        REFERENCES test_point_batch_tasks(organization_id, project_id, batch_id, ai_task_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_regeneration_sources_source_batch_task
        FOREIGN KEY (organization_id, project_id, source_batch_id, source_ai_task_id)
        REFERENCES test_point_batch_tasks(organization_id, project_id, batch_id, ai_task_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_regeneration_sources_history
        FOREIGN KEY (
            organization_id,
            project_id,
            source_batch_id,
            source_ai_task_id,
            source_test_point_history_id
        )
        REFERENCES test_point_histories(
            organization_id,
            project_id,
            source_batch_id,
            source_ai_task_id,
            id
        )
        ON DELETE RESTRICT,

    CONSTRAINT ck_ai_task_regeneration_sources_distinct
        CHECK (
            new_batch_id <> source_batch_id
            AND new_ai_task_id <> source_ai_task_id
        )
);
```

索引：

```
CREATE INDEX idx_ai_task_regeneration_sources_new_task
    ON ai_task_regeneration_sources(organization_id, new_ai_task_id);

CREATE INDEX idx_ai_task_regeneration_sources_source_task
    ON ai_task_regeneration_sources(organization_id, source_ai_task_id);

CREATE INDEX idx_ai_task_regeneration_sources_source_batch
    ON ai_task_regeneration_sources(organization_id, source_batch_id);
```

#### 外键所需候选键补充

在前述表定义中增加以下唯一约束，供本表使用：

- `test_point_batches`：`UNIQUE (organization_id, project_id, id)`。
- `test_point_histories`：`UNIQUE (organization_id, project_id, id)`、`UNIQUE (organization_id, project_id, source_batch_id, id)` 及 `UNIQUE (organization_id, project_id, source_batch_id, source_ai_task_id, id)`。

`test_point_batch_tasks` 已具有 `UNIQUE (organization_id, batch_id, ai_task_id)`；`ai_tasks` 已具有 `UNIQUE (organization_id, project_id, id)`。以上复合外键共同保证来源与目标均属于同一组织、同一项目，且来源 Task 确实关联来源批次、目标 Task 确实关联新批次，来源历史版本确实由来源批次和该来源 Task 共同产生。

#### 业务约束

1. 本表只记录用户主动重新生成的业务来源；普通技术重试不写入本表。
2. 新 Task 可有多条来源记录，以支持一次重新生成引用多个历史版本、多个来源批次或多个来源 Task。
3. 新批次、新 Task、目标批次任务关联及全部来源记录必须在同一事务中创建；任一来源无法校验则整体回滚。
4. 用户主动重新生成时，来源批次必须属于同一组织和项目，且创建当时不得为 `obsolete`；否则返回 `SOURCE_BATCH_OBSOLETE`。
5. 来源版本必须属于所记录的来源批次，且该历史版本的 `source_ai_task_id` 必须与来源关系中的 `source_ai_task_id` 一致；来源历史版本不可被替换为该测试点的“当前版本”。V2 新建 AI 生成版本必须同时写入 `source_batch_id` 和 `source_ai_task_id`。
6. 每个新 Task 至少有一条来源记录；此最小基数由任务创建服务在事务提交前校验。
7. 来源批次、来源 Task、来源历史版本均采用 `ON DELETE RESTRICT`；历史记录通过归档/obsolete 保留，不通过物理删除断开来源链。
8. 多次主动重新生成形成有向来源链；每条边均指向更早创建的来源任务/批次/版本，服务层拒绝自引用和循环引用。关系表保留每一跳，不将链压缩成只指向最初任务。
9. `ai_tasks.idempotency_key` 仍负责同一用户请求的创建幂等；来源表唯一约束负责同一新 Task 内同一来源版本不重复。两者不可互相替代。
10. `input_snapshot` 保存本次重新生成实际使用的输入内容/配置快照；来源表保存可校验的关系 ID。快照不得替代外键，来源关系也不得替代执行输入快照。

普通技术重试沿用原 AI Task、原业务批次和原输入快照，仅新增 `ai_task_attempts`；不新增批次、不新增来源关系。用户主动重新生成则创建新批次、新 AI Task、新 Attempt 生命周期，并写入本表，原批次与原结果完整保留。

---

## 四、测试点创建和更新事务

### 创建测试点

建议事务：

```
BEGIN
    │
    ├── 创建 test_points
    │
    ├── 创建 test_point_histories V1
    │
    ├── 创建 test_point_version_statuses 初始状态行
    │
    ├── 创建 test_point_sources
    │
    └── 更新 test_points.current_history_id
COMMIT
```

如果任何一步失败，整个事务回滚。

### 修改测试点

```
BEGIN
    │
    ├── SELECT test_points FOR UPDATE
    │
    ├── 获取当前版本号
    │
    ├── 创建新的 test_point_histories
    │
    ├── 创建该版本的 test_point_version_statuses 状态行
    │
    ├── 创建新版本对应的来源关联
    │
    └── 更新 current_history_id
COMMIT
```

### AI 批次生成

用户主动重新生成的事务在创建新批次和新 Task 后，必须写入 `ai_task_regeneration_sources`；来源 Task、来源批次和每个被使用的来源历史版本均逐条落库。新批次、Task、`test_point_batch_tasks` 关联和来源关系原子提交。

批次生成过程中每次成功写入新的 `test_point_histories` 时，也必须在同一事务写入该版本的 `test_point_version_statuses` 初始状态行；不得先提交版本、再异步补建状态行。

```
BEGIN
    │
    ├── 创建 test_point_batches
    │
    ├── 创建多个 ai_tasks
    │
    └── 创建 test_point_batch_tasks
COMMIT
    │
    ▼
Outbox 调度
    │
    ▼
Celery Worker 执行
```

批次创建、Task 创建、关联记录和 Outbox 消息应尽量在一个事务中完成。

---

## 五、状态设计

### 业务批次状态

| 状态 | 含义 |
| --- | --- |
| `pending` | 已创建，等待调度 |
| `queued` | 已进入任务队列 |
| `running` | 至少一个任务正在执行 |
| `partially_completed` | 部分任务完成 |
| `completed` | 全部必要任务完成 |
| `failed` | 批次无法继续完成 |
| `canceled` | 批次已取消 |
| `obsolete` | 已失效的历史批次，仅供查看和追溯，不允许作为新任务来源 |

### `obsolete` 批次来源门禁（P0-03）

- `obsolete` 表示批次已失效但仍是有效的历史业务记录；它不是 deleted、archived、failed 或 canceled 的别名。
- `obsolete` 批次及其关联测试点、历史版本、Task 关联和审计信息必须保留，允许有权限的用户查看和追溯。
- 任何新建任务流程只要将测试点批次作为输入来源，都必须由后端业务服务检查批次状态；当状态为 `obsolete` 时拒绝创建任务。
- 拒绝时返回稳定业务错误码 `SOURCE_BATCH_OBSOLETE`，并返回批次标识和当前状态，便于前端提示。
- 不能只依赖前端隐藏或禁用入口；直接调用 API、Repository 或其他服务路径也必须执行相同校验。
- `obsolete` 为终态，不允许通过普通状态更新恢复为可用来源；需要新的生成流程时创建新批次，不复用 obsolete 批次。
- 历史查询、详情查看和审计追溯不受来源门禁影响。

### AI Task 状态

由 `ai_tasks` 统一维护。

### 批次关联任务状态

由 `test_point_batch_tasks` 维护。

三个层次不要混用：

*   批次状态代表业务整体进展。
*   AI Task 状态代表 AI 工作生命周期。
*   批次任务关联状态代表该 Task 在此业务批次中的执行情况。

---

## 六、组织隔离与数据完整性

所有关系必须满足：

*   测试点属于当前组织。
*   测试点属于指定项目。
*   历史版本属于正确的测试点。
*   来源分析属于相同组织和项目。
*   批次属于相同组织和项目。
*   AI Task 属于相同组织。

重点使用复合外键：

```
FOREIGN KEY (organization_id, project_id, test_point_id)
REFERENCES test_points(
    organization_id,
    project_id,
    id
);
```

避免只依赖服务层检查。

### 需要特别注意

如果要保证批次中的 AI Task 与批次所属项目完全一致，仅有 `organization_id` 还不够。

因为 AI Task 目前是通用执行实体，不直接绑定项目。

因此，如果业务上要求严格的项目级归属，建议在 `test_point_batch_tasks` 关联表中增加项目维度，并建立复合外键；或者由业务服务在创建关联时验证 Task 的业务上下文。

第一版建议使用专用业务关联表 + 服务层事务校验，避免让通用 AI Task 绑定某一种业务类型。

---

## 七、旧数据迁移映射

| 旧数据 | V2 目标表 | 迁移方式 |
| --- | --- | --- |
| 旧测试点记录 | `test_points` | 建立测试点主体 |
| 旧测试点内容 | `test_point_histories` | 建立初始历史版本 |
| 旧测试点分类 | `test_point_histories.category` | 映射 |
| 旧测试点优先级 | `test_point_histories.priority` | 映射 |
| 旧测试点来源分析 | `test_point_sources` | 根据真实来源建立关联 |
| 旧生成批次 | `test_point_batches` | 建立业务批次 |
| 旧批次 AI 执行记录 | `test_point_batch_tasks` | 通过 ID 映射建立关联 |

迁移规则：

1.  每条旧测试点记录至少建立一个历史版本。
2.  旧记录没有修改历史时，只建立能够确认的初始版本。
3.  无法确定来源的测试点不伪造来源关系。
4.  旧批次与 AI Task 无法可靠对应时，保留原始信息并标记待人工核对。
5.  旧 ID 必须通过迁移映射表保留对应关系。

---

## 八、迁移验收清单

### 测试点主体

- [ ] 一个项目可以创建多个测试点。
- [ ] 一个测试点具有稳定 ID。
- [ ] 当前版本指针必须指向自己的历史版本。
- [ ] 不同组织的数据不能互相引用。
- [ ] 用户主动重新生成创建新批次、新 Task，并逐条保存来源 Task、来源批次及来源历史版本。
- [ ] 来源关系拒绝跨组织、跨项目、跨批次版本错配和物理删除来源。
- [ ] 技术重试只新增 Attempt，不新增批次或重新生成来源关系。

### 历史版本

- [ ] 新建测试点时生成 V1。
- [ ] 修改测试点时创建新版本。
- [ ] 同一测试点的版本号不能重复。
- [ ] 历史版本不能被新内容覆盖。
- [ ] 并发修改不会生成相同版本号。

### 来源关联

- [ ] 一个历史版本可以关联多个需求分析。
- [ ] 一个需求分析可以被多个测试点引用。
- [ ] 来源必须属于同一组织和项目。
- [ ] 历史版本更新不会覆盖旧来源。
- [ ] 来源记录能够追溯到具体分析结果。

### 业务批次

- [ ] 一个项目可以有多个测试点批次。
- [ ] 一个批次可以关联多个 AI Task。
- [ ] 同一批次不能重复关联同一个 Task。
- [ ] 批次关联顺序不能重复。
- [ ] Task 技术重试不会创建重复批次关联。
- [ ] 批次状态可以根据关联任务汇总。

### 数据迁移

- [ ] 旧测试点主体和初始版本能够正确对应。
- [ ] 旧来源信息不丢失。
- [ ] 历史记录不伪造。
- [ ] 迁移后能够通过映射表追溯旧 ID。

---

## 九、本阶段交付结论

完成 `0004_test_point_domain` 后，系统具备：

*   测试点业务批次管理。
*   测试点稳定主体身份。
*   不可覆盖的测试点历史版本。
*   一个测试点关联多个需求分析来源。
*   一个批次关联多个 AI Task。
*   测试点生成过程的来源追溯。

本阶段不负责测试用例生成，也不负责测试点 AI Prompt 的管理。

下一阶段会在测试点历史版本基础上建立测试用例生成、版本管理、校验和审核体系。

#### User 历史操作者外键保留规则（AUTH-06）

test_point_batches.requested_by、test_points.created_by、test_points.updated_by、test_point_histories.created_by 均为历史操作者关联，统一采用 ON DELETE RESTRICT。User 逻辑删除后保留原 User UUID；相关历史记录达到各自合法清理条件并完成清理后，才可评估 User 最终物理删除。本规则不改变字段当前 NULL 属性，也不擅自统一字段命名。


---

## 十、测试点历史版本审核与多人确认记录（P1-03 / P1-04 / P1-05）

本节审核对象为 test_point_histories，不是测试用例版本。0005 中的 test_case_review_records、test_case_manual_reviews、test_case_reviewer_confirmations 继续专用于 test_case_versions，不得跨领域复用。

### 10.1 test_point_review_records：AI Reviewer 审核记录

每次 AI Reviewer 执行都追加一条新记录；同一测试点历史版本允许多次审核，不覆盖既有结论。

~~~sql
CREATE TABLE test_point_review_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    test_point_id UUID NOT NULL,
    test_point_history_id UUID NOT NULL,
    ai_task_id UUID,
    review_status VARCHAR(20) NOT NULL DEFAULT 'completed'
        CHECK (review_status IN ('completed', 'failed', 'canceled')),
    decision VARCHAR(30)
        CHECK (decision IN ('approved', 'needs_changes', 'rejected')),
    summary TEXT,
    findings JSONB NOT NULL DEFAULT '[]'::JSONB,
    model_metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    prompt_metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_test_point_review_records_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_test_point_review_records_scope
        UNIQUE (organization_id, project_id, test_point_id, id),
    CONSTRAINT fk_test_point_review_records_history
        FOREIGN KEY (organization_id, project_id, test_point_id, test_point_history_id)
        REFERENCES test_point_histories (organization_id, project_id, test_point_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_test_point_review_records_task
        FOREIGN KEY (organization_id, project_id, ai_task_id)
        REFERENCES ai_tasks (organization_id, project_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_test_point_review_records_decision
        CHECK (
            (review_status = 'completed' AND decision IS NOT NULL)
            OR (review_status <> 'completed' AND decision IS NULL)
        )
);
CREATE INDEX idx_test_point_review_records_history
    ON test_point_review_records
    (organization_id, project_id, test_point_id, test_point_history_id, created_at DESC);
CREATE INDEX idx_test_point_review_records_task
    ON test_point_review_records (organization_id, ai_task_id)
    WHERE ai_task_id IS NOT NULL;
~~~

### 10.2 test_point_manual_reviews：人工审核记录

每次人工审核追加一条新记录。审核人、结论、意见和时间均绑定具体历史版本。

~~~sql
CREATE TABLE test_point_manual_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    test_point_id UUID NOT NULL,
    test_point_history_id UUID NOT NULL,
    reviewer_user_id UUID NOT NULL,
    decision VARCHAR(30) NOT NULL
        CHECK (decision IN ('approved', 'needs_changes', 'rejected')),
    comment TEXT,
    details JSONB NOT NULL DEFAULT '{}'::JSONB,
    reviewed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_test_point_manual_reviews_org_id UNIQUE (organization_id, id),
    CONSTRAINT fk_test_point_manual_reviews_history
        FOREIGN KEY (organization_id, project_id, test_point_id, test_point_history_id)
        REFERENCES test_point_histories (organization_id, project_id, test_point_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_test_point_manual_reviews_reviewer
        FOREIGN KEY (reviewer_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_test_point_manual_reviews_membership
        FOREIGN KEY (organization_id, reviewer_user_id)
        REFERENCES memberships (organization_id, user_id)
        ON DELETE RESTRICT
);
CREATE INDEX idx_test_point_manual_reviews_history
    ON test_point_manual_reviews
    (organization_id, project_id, test_point_id, test_point_history_id, reviewed_at DESC);
CREATE INDEX idx_test_point_manual_reviews_reviewer
    ON test_point_manual_reviews (reviewer_user_id, reviewed_at DESC);
~~~

### 10.3 test_point_reviewer_confirmations：多人 Reviewer 确认记录

确认记录针对一条 AI Reviewer 审核记录。confirmation_round_id 标识一次确认轮次；同一轮中每个被指定 Reviewer 预先建立一条 pending 记录。确认轮次建立后，指定 Reviewer 集合固定；新增或替换 Reviewer 必须创建新轮次，不得改写旧轮次参与者或结论。

~~~sql
CREATE TABLE test_point_reviewer_confirmations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    test_point_id UUID NOT NULL,
    review_record_id UUID NOT NULL,
    confirmation_round_id UUID NOT NULL,
    reviewer_user_id UUID NOT NULL,
    confirmation_status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (confirmation_status IN ('pending', 'approved', 'rejected')),
    comment TEXT,
    confirmed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_test_point_reviewer_confirmations_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_test_point_reviewer_confirmations_reviewer_round
        UNIQUE (organization_id, review_record_id, confirmation_round_id, reviewer_user_id),
    CONSTRAINT fk_test_point_reviewer_confirmations_review
        FOREIGN KEY (organization_id, project_id, test_point_id, review_record_id)
        REFERENCES test_point_review_records (organization_id, project_id, test_point_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_test_point_reviewer_confirmations_reviewer
        FOREIGN KEY (reviewer_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_test_point_reviewer_confirmations_membership
        FOREIGN KEY (organization_id, reviewer_user_id)
        REFERENCES memberships (organization_id, user_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_test_point_reviewer_confirmations_time
        CHECK (
            (confirmation_status = 'pending' AND confirmed_at IS NULL)
            OR (confirmation_status <> 'pending' AND confirmed_at IS NOT NULL)
        )
);
CREATE INDEX idx_test_point_reviewer_confirmations_round
    ON test_point_reviewer_confirmations
    (organization_id, review_record_id, confirmation_round_id, confirmation_status);
CREATE INDEX idx_test_point_reviewer_confirmations_reviewer
    ON test_point_reviewer_confirmations (reviewer_user_id, created_at DESC);
~~~

### 10.4 审核历史与最终状态规则

1. AI Reviewer 每次执行均新增 test_point_review_records；人工每次审核均新增 test_point_manual_reviews。历史记录不可覆盖。
2. AI Reviewer 失败或取消时仍保留执行记录，但 decision 必须为空；只有 review_status=completed 且有明确 decision 的记录才构成有效审核结论。
3. 多人确认按 review_record_id + confirmation_round_id 聚合。该轮所有指定 Reviewer 均为 approved 时，本轮最终通过；任意一人为 rejected 时，本轮不通过；仍存在 pending 时，本轮待确认。
4. 空确认轮次不得被视为通过。确认轮次创建时必须在同一事务中写入完整指定 Reviewer 集合；提交后集合固定。
5. 每位 Reviewer 在同一轮只能有一条确认记录。需要重新确认时创建新轮次，不覆盖上一轮记录。
6. test_points.status 继续表示主体生命周期状态，不承载审核状态。每个 test_point_history 的审核结果从绑定该版本的审核/人工审核/确认记录计算；主体展示状态由当前历史版本状态投影，不得将旧版本通过状态套用到新版本。
7. 以上审核记录仅适用于测试点历史版本。测试用例版本审核继续使用 0005 的三张测试用例审核表。

### 10.5 迁移规则

旧库没有可证明的测试点 AI Reviewer、人工审核或多人确认历史时，三张新表保持空迁移；不得从测试用例审核表复制数据，也不得根据当前状态伪造历史审核记录。若旧库确有对应证据，必须先建立来源映射和版本归属证明，再逐条迁移并保留原始时间、审核人及结论。


---

## 十一、测试点历史版本 Python Validator 校验记录（P1-06）

### 11.1 设计目标

人工修改测试点并成功保存后，必须在同一数据库事务中创建新 test_point_histories 版本，并写入一条 test_point_validations 的 queued 记录。校验任务由异步 Worker 在事务提交后领取执行。

Validator 结果必须绑定触发时保存的具体历史版本。不得把旧版本的通过结果用于新版本；新版本创建后，在本版本校验通过前始终不能被视为校验通过。

### 11.2 DDL

```sql
CREATE TABLE test_point_validations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    test_point_id UUID NOT NULL,
    test_point_history_id UUID NOT NULL,
    validation_group_id UUID NOT NULL,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    retry_of_validation_id UUID,
    trigger_event_id UUID NOT NULL,
    trigger_type VARCHAR(30) NOT NULL
        CHECK (trigger_type IN ('manual_update', 'manual_retry', 'system_retry')),
    status VARCHAR(20) NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'passed', 'failed', 'canceled')),
    validator_name VARCHAR(100) NOT NULL DEFAULT 'python_validator',
    validator_version VARCHAR(100),
    input_hash VARCHAR(128) NOT NULL,
    input_snapshot JSONB NOT NULL DEFAULT '{}'::JSONB,
    result JSONB NOT NULL DEFAULT '{}'::JSONB,
    error_message TEXT,
    triggered_by UUID,
    queued_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_test_point_validations_org_id UNIQUE (organization_id, id),
    CONSTRAINT uq_test_point_validations_group_attempt UNIQUE
        (organization_id, project_id, test_point_id, test_point_history_id, validation_group_id, attempt_number),
    CONSTRAINT uq_test_point_validations_event UNIQUE (organization_id, trigger_event_id),
    CONSTRAINT uq_test_point_validations_retry_target UNIQUE
        (organization_id, project_id, test_point_id, test_point_history_id, validation_group_id, id),
    CONSTRAINT fk_test_point_validations_history
        FOREIGN KEY (organization_id, project_id, test_point_id, test_point_history_id)
        REFERENCES test_point_histories (organization_id, project_id, test_point_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_test_point_validations_retry
        FOREIGN KEY (organization_id, project_id, test_point_id, test_point_history_id, validation_group_id, retry_of_validation_id)
        REFERENCES test_point_validations (organization_id, project_id, test_point_id, test_point_history_id, validation_group_id, id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_test_point_validations_triggered_by
        FOREIGN KEY (triggered_by) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_test_point_validations_trigger_membership
        FOREIGN KEY (organization_id, triggered_by)
        REFERENCES memberships (organization_id, user_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_test_point_validations_attempt CHECK
        (attempt_number > 0 AND ((attempt_number = 1 AND retry_of_validation_id IS NULL AND trigger_type IN ('manual_update', 'manual_retry')) OR (attempt_number > 1 AND retry_of_validation_id IS NOT NULL AND trigger_type = 'system_retry'))),
    CONSTRAINT ck_test_point_validations_time CHECK
        ((status = 'queued' AND started_at IS NULL AND completed_at IS NULL)
         OR (status = 'running' AND started_at IS NOT NULL AND completed_at IS NULL)
         OR (status IN ('passed', 'failed') AND started_at IS NOT NULL AND completed_at IS NOT NULL)
         OR (status = 'canceled' AND completed_at IS NOT NULL)),
    CONSTRAINT ck_test_point_validations_result CHECK
        (status <> 'passed' OR error_message IS NULL)
);

CREATE INDEX idx_test_point_validations_history
    ON test_point_validations (organization_id, project_id, test_point_id, test_point_history_id, created_at DESC);
CREATE INDEX idx_test_point_validations_queue
    ON test_point_validations (queued_at, created_at) WHERE status = 'queued';
CREATE INDEX idx_test_point_validations_group
    ON test_point_validations (organization_id, validation_group_id, attempt_number DESC);
```

### 11.3 保存与自动触发事务

人工修改测试点的服务必须执行以下步骤：

1. 开启事务并对 test_points 对应主体行执行 SELECT ... FOR UPDATE。
2. 校验当前版本指针与请求中的 expected_current_history_id 一致；不一致时返回版本冲突，不得覆盖他人的修改。
3. 创建新的 test_point_histories，change_type='manual_updated'。
4. 更新 test_points.current_history_id 指向新版本。
5. 在同一事务内创建 test_point_version_statuses：validation_status='queued'、ai_review_status='not_started'、reviewer_confirmation_status='not_started'、manual_review_status='not_reviewed'。
6. 在同一事务内创建 test_point_validations：status='queued'、trigger_type='manual_update'、attempt_number=1、新建 validation_group_id、为本次保存生成稳定 trigger_event_id；input_hash 基于本次保存版本的规范化校验输入计算，input_snapshot 保存 Validator 实际使用的不可变输入快照。
7. 提交事务。只有提交成功后，Worker 才能领取该校验记录。

新版本保存、状态行创建与校验任务入队必须原子提交：版本创建失败不产生状态行或校验任务；状态行或入队记录创建失败则整个版本保存事务回滚。不得先提交版本，再依赖前端或进程内回调补发校验任务。

### 11.4 Worker、幂等与重试

1. Worker 通过 SELECT ... FOR UPDATE SKIP LOCKED 领取 queued 记录，并原子更新为 running，避免多个 Worker 重复执行同一条记录。
2. trigger_event_id 对同一保存事件提供幂等约束；重复投递不得创建第二条初始校验任务。
3. 每次执行尝试独立新增一条记录；重试沿用同一 validation_group_id，attempt_number 递增，retry_of_validation_id 指向上一次尝试。
4. 自动重试必须有明确的最大尝试次数和退避策略；超过上限后该轮最终失败。最大次数和退避参数由服务配置管理，不由用户请求任意指定。
5. 手动重新校验创建新的 validation_group_id 和新的 trigger_event_id，不修改旧轮次记录。
6. 每条尝试保存 Validator 版本、输入哈希、输入快照、结果或错误及执行时间，确保可复现和追溯。
7. 旧版本的校验任务可以完成并留存历史结果，但只能更新其绑定版本的校验记录；禁止将结果写到其他版本或覆盖新版本的状态。
8. passed 只代表本条尝试通过。某版本最新校验轮次按 attempt_number=1 的首条记录 created_at DESC、id DESC 确定；轮次内最新尝试按 attempt_number DESC 确定。只有该最新轮次的最新尝试最终状态为 passed，才视为版本校验通过；队列中、运行中或尚未成功的最新轮次不能被视为通过。

### 11.5 状态与下游门禁

- 新版本创建时校验状态为待执行，由 queued 记录表达。
- 有 queued 或 running 尝试时，该轮校验未完成。
- 只有最新校验轮次最终状态为 passed，该版本才可视为 Python Validator 校验通过。
- 最新校验轮次最终 failed 或 canceled 时，不通过。
- 新版本没有自己的校验记录时，不得继承上一版本校验状态。
- 下游审核/发布服务必须针对具体 test_point_history_id 检查该版本最新校验轮次；不得仅依赖前端状态或 test_points.status。

### 11.6 迁移规则

旧库没有可证明绑定到具体测试点历史版本的 Python Validator 执行记录时，新表空迁移。不得把 test_case_validations 的测试用例版本校验记录复制到测试点版本。若旧记录具备明确版本归属、输入和结果证据，才允许按映射逐条迁移；无法确认版本归属的记录进入迁移异常清单。


---

## 十二、测试点历史版本状态汇总（P1-07）

### 12.1 设计目标与职责边界

`test_point_version_statuses` 为每条 `test_point_histories` 提供一条一对一状态汇总记录。状态表是审核与质量校验明细记录的可重建投影，不替代 `test_point_review_records`、`test_point_manual_reviews`、`test_point_reviewer_confirmations` 或 `test_point_validations`。

- `test_points.status` 继续只表示主体生命周期：`active / archived / deleted`。
- `test_point_histories` 继续只保存不可覆盖的版本内容与版本元数据；不增加审核/校验状态字段。
- `test_point_version_statuses` 保存该历史版本当前的 Validator、AI Reviewer 结论、多人 Reviewer 确认、人工审核四个独立维度的状态投影。
- 主体列表和主体详情通过 `test_points.current_history_id` 关联当前版本状态；历史版本详情通过自身 `test_point_history_id` 关联状态。不得把状态复制到主体字段或用当前版本状态覆盖历史版本。
- 状态汇总不得包含发布状态或发布资格结论；P1-08 的版本级发布门禁另行定义，不在本节提前冻结发布定义。

### 12.2 DDL

```sql
CREATE TABLE test_point_version_statuses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    test_point_id UUID NOT NULL,
    test_point_history_id UUID NOT NULL,

    validation_status VARCHAR(20) NOT NULL DEFAULT 'not_started'
        CHECK (validation_status IN (
            'not_started',
            'queued',
            'running',
            'passed',
            'failed',
            'canceled'
        )),

    ai_review_status VARCHAR(20) NOT NULL DEFAULT 'not_started'
        CHECK (ai_review_status IN (
            'not_started',
            'approved',
            'needs_changes',
            'rejected',
            'failed',
            'canceled'
        )),

    reviewer_confirmation_status VARCHAR(20) NOT NULL DEFAULT 'not_started'
        CHECK (reviewer_confirmation_status IN (
            'not_started',
            'not_required',
            'pending',
            'approved',
            'rejected'
        )),

    manual_review_status VARCHAR(20) NOT NULL DEFAULT 'not_reviewed'
        CHECK (manual_review_status IN (
            'not_reviewed',
            'approved',
            'needs_changes',
            'rejected'
        )),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_test_point_version_statuses_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_test_point_version_statuses_history
        UNIQUE (organization_id, test_point_history_id),

    CONSTRAINT uq_test_point_version_statuses_scope
        UNIQUE (
            organization_id,
            project_id,
            test_point_id,
            test_point_history_id
        ),

    CONSTRAINT fk_test_point_version_statuses_history
        FOREIGN KEY (
            organization_id,
            project_id,
            test_point_id,
            test_point_history_id
        )
        REFERENCES test_point_histories (
            organization_id,
            project_id,
            test_point_id,
            id
        )
        ON DELETE RESTRICT
);

CREATE INDEX idx_test_point_version_statuses_point
    ON test_point_version_statuses (
        organization_id,
        project_id,
        test_point_id,
        updated_at DESC
    );

CREATE INDEX idx_test_point_version_statuses_validation
    ON test_point_version_statuses (
        organization_id,
        validation_status
    );

CREATE INDEX idx_test_point_version_statuses_ai_review
    ON test_point_version_statuses (
        organization_id,
        ai_review_status
    );

CREATE INDEX idx_test_point_version_statuses_reviewer_confirmation
    ON test_point_version_statuses (
        organization_id,
        reviewer_confirmation_status
    );

CREATE INDEX idx_test_point_version_statuses_manual_review
    ON test_point_version_statuses (
        organization_id,
        manual_review_status
    );
```

### 12.3 四个状态维度的计算规则

**Python Validator（`validation_status`）**

1. 按 11.4/11.5 的规则，定位该历史版本最新的 `validation_group_id`，再取该轮次最高 `attempt_number` 的尝试。
2. 没有任何校验轮次时为 `not_started`；最新尝试的状态直接映射为 `queued / running / passed / failed / canceled`。
3. 新版本人工修改创建时，状态记录与首条 `queued` 校验记录同事务创建，初始 `validation_status='queued'`。
4. 旧版本的校验记录完成或重试，只能更新该旧版本自己的状态行。

**AI Reviewer 结论（`ai_review_status`）**

1. 取该版本最新一条 `test_point_review_records`（按 `created_at DESC, id DESC`）。
2. 没有审核记录时为 `not_started`；最新记录 `review_status='failed'` 或 `'canceled'` 时分别映射为 `failed` 或 `canceled`。
3. 最新记录完成时，严格按其 `decision` 映射为 `approved / needs_changes / rejected`；多人确认不得改写 AI Reviewer 原始结论。

**多人 Reviewer 确认（`reviewer_confirmation_status`）**

1. 没有 AI Reviewer 记录时为 `not_started`；最新 AI Reviewer 记录失败或取消时为 `not_required`。
2. 最新 AI Reviewer 记录完成且没有确认轮次时为 `not_required`。若本次审核策略要求多人确认，必须在同一事务内写入完整 Reviewer 确认轮次；不得先提交审核结果，再异步补建确认轮次。
3. 若存在确认轮次，只聚合该审核记录最新的 `confirmation_round_id`：全部指定 Reviewer 为 `approved` 时为 `approved`；任意一人为 `rejected` 时为 `rejected`；仍有 `pending` 时为 `pending`。空确认集合不得通过。
4. 确认轮次以该轮记录 `MIN(created_at)` 作为轮次创建时间，按该时间倒序；时间相同时以 `confirmation_round_id` 稳定排序。新确认轮次成为最新事实后，只重算确认状态，不改写 AI Reviewer 的 decision。
5. 新审核记录成为最新事实后，重新计算 AI Reviewer 结论和确认状态；旧审核和旧轮次记录保留，不覆盖。

**人工审核（`manual_review_status`）**

1. 取该版本最新一条 `test_point_manual_reviews`（按 `reviewed_at DESC, id DESC`）。
2. 没有人工审核记录时为 `not_reviewed`；否则映射其 `decision`：`approved / needs_changes / rejected`。
3. 每次人工审核追加明细记录并更新该版本状态行；不得改写旧审核记录。

### 12.4 状态创建、更新与并发规则

1. 每次创建 `test_point_histories` 新版本时，必须在同一事务创建对应 `test_point_version_statuses` 行；版本内容、主体当前版本指针和状态行不得部分提交。
2. 初始版本默认状态为 `validation_status='not_started'`、`ai_review_status='not_started'`、`reviewer_confirmation_status='not_started'`、`manual_review_status='not_reviewed'`。若同一事务同时创建 Validator queued 记录（例如人工修改），状态行的 `validation_status` 必须初始化为 `queued`。
3. AI Reviewer、Reviewer 确认、人工审核或 Validator 每次写入/推进明细记录时，必须在同一事务锁定对应历史版本及状态行，按本节规则重算并更新状态行；不得只更新汇总状态而缺少明细事实。若 AI Reviewer 审核策略要求多人确认，审核记录、完整确认轮次参与者集合和状态投影必须在同一事务提交。
4. 对同一历史版本的状态重算必须串行化（锁定对应 `test_point_histories` 行或采用等效事务级并发控制），避免并发审核/校验完成时旧投影覆盖新投影。
5. 状态行只能由后端领域服务维护；客户端不得直接提交状态字段。提供定期或运维触发的重建任务，从四类明细记录重新计算投影，以修复历史投影漂移。
6. `test_point_version_statuses` 对历史版本最多一行；版本创建服务必须保证每个历史版本恰有一行。迁移和自动化测试必须检查缺失及重复状态行。
7. 查询主体当前状态时必须沿 `current_history_id` 读取对应状态行；禁止使用旧版本状态回填新版本或将状态汇总写回 `test_points.status`。

### 12.5 迁移规则

- 对每条成功迁移的 `test_point_histories` 建立一条 `test_point_version_statuses`。
- 旧数据没有可证明绑定到具体版本的 Validator、AI Reviewer 或人工审核证据时，分别初始化为 `not_started`、`not_started`、`not_started`、`not_reviewed`；不得根据旧主体状态推断版本审核/校验通过。
- 若旧库存在可证明绑定到具体版本的审核或校验记录，先完成版本归属与来源证据核验，再按 12.3 的规则生成状态投影；不可靠数据进入迁移异常清单。
- 该表不迁移或推断发布状态、发布时间或发布资格。

### 12.6 0004 迁移验收

- [ ] 每条历史版本恰有一条状态汇总记录；不存在重复或缺失。
- [ ] 状态行复合外键确保组织、项目、测试点和历史版本一致。
- [ ] 新建版本与状态行在同一事务提交；任一步失败整体回滚。
- [ ] 人工修改版本、首条 queued Validator 记录和 queued 状态投影原子提交。
- [ ] Validator 自动重试、手动重验只更新目标历史版本状态。
- [ ] AI Reviewer 原始 decision 与多人确认状态分开保存、分开重算；确认通过不得覆盖 needs_changes / rejected。
- [ ] 若审核策略要求多人确认，审核记录、完整确认轮次参与者集合和 pending 状态投影原子提交。
- [ ] AI Reviewer 多次审核、失败/取消及多人确认轮次按规则重算。
- [ ] 人工多次审核只更新该版本投影，旧明细记录完整保留。
- [ ] 创建 V2 后主体展示 V2 状态，V1 状态不变；查询 V1 仍返回 V1 的审核和校验状态。
- [ ] 旧记录无法证明版本归属时不伪造通过结论。
- [ ] 不将发布状态或发布资格混入本表。
- [ ] 并发写入同一历史版本的审核/校验明细时，状态投影更新串行化，无丢失更新或旧投影覆盖新投影。
- [ ] 状态投影重建任务重复执行具有幂等性；从明细重算结果与状态表当前值一致。
- [ ] 对跨组织、跨项目、跨测试点引用执行负向测试，复合外键拒绝非法关联。

---
## 十三、测试点历史版本发布门禁（P1-08）

### 13.1 设计边界
发布仍沿用项目既有发布定义和既有发布动作。本节只补充发布动作前的版本级资格校验，不重新定义发布对象、发布后的生命周期、发布渠道或发布结果。

- 发布资格由后端根据目标历史版本状态与所属项目审核策略即时派生，不作为第五个版本状态维度。
- 不在 `test_point_version_statuses`、`test_point_histories` 或 `test_points` 增加发布状态、发布时间或发布资格字段；不新增发布资格表或发布记录表。
- 发布拒绝原因及本次判断使用的策略/版本状态写入现有审计日志，不改变既有发布事实记录。

### 13.2 项目级审核策略
在既有 `projects` 表增加三个独立字段：`require_ai_review`、`require_reviewer_confirmation`、`require_manual_review`。TRUE 表示该环节必须通过，FALSE 表示该环节不作为发布阻断条件。

- 三个字段全部 NULL：项目尚未配置策略，发布一律拒绝（fail-closed）。
- 三个字段全部 TRUE/FALSE：策略已明确配置；不允许部分配置，由 `ck_projects_test_point_review_policy_complete` 保证。
- 三项策略相互独立。多人确认记录仍以 AI Reviewer 审核记录为父记录；若要求多人确认但不要求 AI Reviewer decision 通过，系统仍须产生对应审核记录及完整确认轮次作为确认载体，但 AI Reviewer decision 本身不作为发布条件。确认结果不得回写或覆盖 AI Reviewer 原始 decision。
- 策略变更仅影响变更后执行的发布判断，不回写历史审核事实或已发生的发布事实；变更须校验项目管理权限并记录现有审计日志。

### 13.3 版本级发布资格组合
对准备发布的 `test_point_history_id` 读取该版本唯一的 `test_point_version_statuses`：

1. **Python Validator 永远必需。** `validation_status` 必须为 `passed`；`not_started`、`queued`、`running`、`failed`、`canceled` 均阻断。
2. 当 `require_ai_review=TRUE` 时，`ai_review_status` 必须为 `approved`；`needs_changes`、`rejected`、`failed`、`canceled`、`not_started` 均阻断。
3. 当 `require_reviewer_confirmation=TRUE` 时，`reviewer_confirmation_status` 必须为 `approved`；`not_started`、`not_required`、`pending`、`rejected` 均阻断。只有最新确认轮次所有指定 Reviewer 均 approved 才能通过。
4. 当 `require_manual_review=TRUE` 时，`manual_review_status` 必须为 `approved`；`not_reviewed`、`needs_changes`、`rejected` 均阻断。
5. 某环节策略为 FALSE 时，只忽略该环节的通过条件，不得把原始状态改写为 approved。
6. 策略未配置、状态行缺失、版本/项目归属异常、必需环节未明确通过或读取异常，一律拒绝；不得将 NULL 或服务错误解释为通过。

```text
eligible =
    (validation_status == passed)
    AND policy_is_configured
    AND (NOT require_ai_review OR ai_review_status == approved)
    AND (NOT require_reviewer_confirmation OR reviewer_confirmation_status == approved)
    AND (NOT require_manual_review OR manual_review_status == approved)
```

### 13.4 后端事务与并发
- 发布接口不接受客户端提交的审核状态、资格结论或策略快照作为可信依据。
- 后端在同一事务校验操作者权限、目标版本归属、项目当前策略和目标版本状态行；必须使用请求指定的 `test_point_history_id`，不得隐式替换为当前版本。
- 锁顺序统一为项目主体、测试点主体、目标历史版本、状态行；项目策略更新与发布读取、版本审核/校验更新与发布读取必须串行化。
- 门禁通过后，既有发布动作在同一事务完成；若有事务外部副作用，副作用执行前再次门禁校验。
- 发布拒绝建议统一错误码 `TEST_POINT_VERSION_RELEASE_BLOCKED`，附机器可识别的阻断原因；策略未配置可附 `REVIEW_POLICY_NOT_CONFIGURED`。HTTP 状态码留待 API 契约定义。

### 13.5 与其他门禁的边界
- P0-05 的问题 `confirmed` 门禁仍属于测试点生成前置条件，不在本节改写为发布审核状态。
- AI Reviewer 原始 decision、多人确认和人工审核仍按 P1-07 分别记录；多人确认 approved 不得覆盖 AI Reviewer 的 `needs_changes` 或 `rejected`。
- 新历史版本不继承旧版本校验/审核结果；门禁只使用目标版本自身状态。
- 不允许通过修改旧版本状态或借用其他版本审核结果绕过门禁。

### 13.6 验收标准
- [ ] 三个策略字段全 NULL 时发布拒绝；部分 NULL 时数据库 CHECK 拒绝。
- [ ] 策略明确配置后，FALSE 环节被忽略但原始状态不改写。
- [ ] Validator 未 passed 时，不论审核策略如何配置均拒绝。
- [ ] 各审核环节被标记必需但状态未 approved 时拒绝；非必需时不参与资格判断。
- [ ] 多人确认必需但最新确认轮次未全员 approved、为空或 not_required 时拒绝。
- [ ] 多人确认必需时必须关联具体 AI Reviewer 审核记录，且不得覆盖原始 decision。
- [ ] 策略未配置、状态行缺失、跨组织/项目/测试点/版本引用或读取异常均 fail-closed。
- [ ] 指定历史版本发布只读取该版本状态，不借用当前指针或其他历史版本状态。
- [ ] 并发修改项目策略、审核状态、Validator 状态与发布操作时无竞态放行。
- [ ] 绕过前端直接调用发布接口仍不能绕过后端门禁。
- [ ] 不新增发布资格表，不把发布资格加入 P1-07 状态汇总，不改变既有发布定义和动作。

## MERGE-02 补充：测试点领域项目级归属

1. batches、points 使用 `UNIQUE(organization_id,project_id,id)`，各自复合引用 projects。
2. histories 精确引用 points；source_batch 必须同组织同项目；source_batch_id 与 source_ai_task_id 必须同时 NULL 或同时非 NULL。
3. **test_point_batch_tasks 增加 NOT NULL project_id**，增加 `UNIQUE(organization_id,project_id,batch_id,ai_task_id)`；分别通过 (org,project,batch) 引用批次、(org,project,ai_task) 引用 AI Task。父表提供对应候选键。history 的来源批次/Task 改用该项目级关联候选键。当前仅按 organization_id 的关联不能防止同组织跨项目串接。
4. test_point_review_records 的可空 ai_task_id 改用 `(organization_id,project_id,ai_task_id)` → ai_tasks(org,project,id)。
5. test_point_manual_reviews.reviewer_user_id、test_point_reviewer_confirmations.reviewer_user_id 通过 (organization_id,reviewer_user_id) 引用 memberships(org,user)；Membership 移除/暂停时保留行。test_point_validations.triggered_by 非 NULL 时同样属于当前组织 Membership。
6. test_point_sources、version_statuses、history/current pointer 保持精确组织/项目/主体/版本复合引用及 RESTRICT。
