# 0002_project_requirement：项目与需求领域 DDL 设计
## 0002\_project\_requirement：项目与需求领域 DDL 设计

**文档状态：** DDL 设计稿  
**迁移编号：** `0002_project_requirement`  
**目标数据库：** PostgreSQL 16+  
**目标表数量：** 6 张

---

## 一、设计范围

本次迁移创建以下 6 张表：

| 序号 | 表名 | 用途 |
| --- | --- | --- |
| 1 | `projects` | 项目基础信息 |
| 2 | `requirement_documents` | 需求文档主体 |
| 3 | `requirement_document_versions` | 需求文档不可覆盖的历史版本 |
| 4 | `requirement_analysis_jobs` | 一次完整需求分析业务流程 |
| 5 | `requirement_analyses` | AI 需求分析结果记录 |
| 6 | `requirement_question_resolutions` | 需求分析问题确认记录 |

### 核心关系

```
organizations
    │
    └── projects
           │
           └── requirement_documents
                    │
                    └── requirement_document_versions
                              │
                              └── requirement_analysis_jobs
                                        │
                                        ├── requirement_analyses（最终分析结果，0..1）
                                        │
                                        └── AI Task 通过 0003 的 ai_tasks.requirement_analysis_job_id 关联
```

其中：

*   一个组织可以有多个项目。
*   一个项目可以有多个需求文档。
*   一个需求文档可以有多个版本。
*   一个需求文档版本可以产生多次 AI 分析。
*   一次需求分析可以产生多个待确认问题。
*   每个问题可以保留多次确认或修改记录。

---

## 二、设计约定

1.  所有业务表必须包含 `organization_id`。
2.  所有业务关系使用复合外键，避免跨组织关联。
3.  文档主体和文档版本分离。
4.  已创建的文档版本不得覆盖修改。
5.  AI 分析必须绑定具体文档版本。
6.  问题确认记录必须绑定具体分析结果。
7.  用户操作必须检查其组织 Membership 和权限。
8.  文件内容与二进制文件分离，文件关联后续通过文件模块实现。

### 公共字段

业务表统一考虑：

*   `id UUID`
*   `organization_id UUID`
*   `created_at TIMESTAMPTZ`
*   `updated_at TIMESTAMPTZ`

历史记录表以追加为主，不允许普通业务操作覆盖历史内容。

---

## 三、完整 DDL 草案

### 1\. projects

项目基础信息。

```
CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,

    name VARCHAR(150) NOT NULL,
    code VARCHAR(80) NOT NULL,
    description TEXT,

    -- NULL 三元组表示项目尚未配置测试点发布审核策略；未配置时发布门禁 fail-closed。
    require_ai_review BOOLEAN,
    require_reviewer_confirmation BOOLEAN,
    require_manual_review BOOLEAN,

    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN (
            'active',
            'archived',
            'suspended'
        )),

    created_by UUID NOT NULL,
    updated_by UUID,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archived_at TIMESTAMPTZ,

    CONSTRAINT uq_projects_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT ck_projects_test_point_review_policy_complete
        CHECK (
            (require_ai_review IS NULL AND require_reviewer_confirmation IS NULL AND require_manual_review IS NULL)
            OR
            (require_ai_review IS NOT NULL AND require_reviewer_confirmation IS NOT NULL AND require_manual_review IS NOT NULL)
        ),

    CONSTRAINT uq_projects_org_code
        UNIQUE (organization_id, code),

    CONSTRAINT fk_projects_organization
        FOREIGN KEY (organization_id)
        REFERENCES organizations(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_projects_created_by
        FOREIGN KEY (created_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_projects_updated_by
        FOREIGN KEY (updated_by)
        REFERENCES users(id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_projects_org_status
    ON projects(organization_id, status);

CREATE INDEX idx_projects_org_created
    ON projects(organization_id, created_at DESC);
```

#### 字段说明

| 字段 | 说明 |
| --- | --- |
| `name` | 项目名称 |
| `code` | 项目唯一编码，同一组织内不可重复 |
| `description` | 项目描述 |
| `require_ai_review` | 发布时是否要求 AI Reviewer 原始结论 approved；与另外两个策略字段成组配置 |
| `require_reviewer_confirmation` | 发布时是否要求多人 Reviewer 确认全部通过 |
| `require_manual_review` | 发布时是否要求人工审核通过 |
| `status` | 项目状态 |
| `created_by` | 创建人 |
| `updated_by` | 最近修改人 |
| `archived_at` | 归档时间 |

#### 业务规则

*   项目名称允许在不同组织中重复。
*   同一组织的项目编码不可重复。
*   项目归档不等于删除。
*   项目存在需求文档或测试数据时，不允许直接物理删除。
*   项目创建和更新时，必须验证操作者属于对应组织。
*   三个发布审核策略字段必须全部 NULL 或全部非 NULL；部分配置由 CHECK 拒绝。
*   未配置策略时测试点版本发布一律拒绝；策略变更须校验项目管理权限并写入现有审计日志。

---

### 2\. requirement\_documents

需求文档主体。

```
CREATE TABLE requirement_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,

    title VARCHAR(255) NOT NULL,
    description TEXT,

    document_type VARCHAR(30) NOT NULL DEFAULT 'requirement'
        CHECK (document_type IN (
            'requirement',
            'feature_specification',
            'technical_specification',
            'other'
        )),

    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN (
            'active',
            'archived'
        )),

    current_version_id UUID,
    current_analysis_id UUID,
    analysis_completion_sequence BIGINT NOT NULL DEFAULT 0,

    created_by UUID,
    updated_by UUID,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archived_at TIMESTAMPTZ,

    CONSTRAINT uq_requirement_documents_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_requirement_documents_org_project_id
        UNIQUE (organization_id, project_id, id),

    CONSTRAINT ck_requirement_documents_analysis_completion_sequence
        CHECK (analysis_completion_sequence >= 0),

    CONSTRAINT fk_requirement_documents_project
        FOREIGN KEY (organization_id, project_id)
        REFERENCES projects(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_documents_created_by
        FOREIGN KEY (created_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_documents_updated_by
        FOREIGN KEY (updated_by)
        REFERENCES users(id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_requirement_documents_project
    ON requirement_documents(organization_id, project_id);

CREATE INDEX idx_requirement_documents_status
    ON requirement_documents(organization_id, status);

CREATE INDEX idx_requirement_documents_current_analysis
    ON requirement_documents(
        organization_id,
        project_id,
        current_analysis_id
    )
    WHERE current_analysis_id IS NOT NULL;
```

#### 设计说明

需求文档主体只保存：

*   文档身份。
*   文档名称。
*   所属项目。
*   文档类型。
*   当前使用的版本。
*   当前状态。

文档内容、解析结果和历史版本放入 `requirement_document_versions`。

`current_version_id` 表示该文档当前选中的版本，不代表旧版本可以被覆盖。

---

### 3\. requirement\_document\_versions

需求文档版本表。

这是本阶段最重要的表之一。

```
CREATE TABLE requirement_document_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    document_id UUID NOT NULL,

    version_number INTEGER NOT NULL,

    source_file_id UUID,

    original_filename VARCHAR(500),
    file_type VARCHAR(50),
    file_hash VARCHAR(128),

    parsed_content TEXT,
    parsed_content_hash VARCHAR(128),

    page_count INTEGER,
    char_count INTEGER,

    change_summary TEXT,

    created_by UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_requirement_document_versions_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_requirement_document_versions_document_id
        UNIQUE (organization_id, document_id, id),

    CONSTRAINT uq_requirement_document_versions_number
        UNIQUE (organization_id, document_id, version_number),

    CONSTRAINT fk_requirement_document_versions_document
        FOREIGN KEY (organization_id, document_id)
        REFERENCES requirement_documents(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_document_versions_created_by
        FOREIGN KEY (created_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_requirement_document_version_positive
        CHECK (version_number > 0),

    CONSTRAINT ck_requirement_document_page_count
        CHECK (page_count IS NULL OR page_count >= 0),

    CONSTRAINT ck_requirement_document_char_count
        CHECK (char_count IS NULL OR char_count >= 0)
);

CREATE INDEX idx_requirement_document_versions_document
    ON requirement_document_versions(
        organization_id,
        document_id,
        version_number DESC
    );

CREATE INDEX idx_requirement_document_versions_hash
    ON requirement_document_versions(file_hash);
```

#### 版本规则

假设某需求文档经历三次更新：

| 版本 | 上传内容 | 处理结果 |
| --- | --- | --- |
| V1 | 初始需求文档 | 保留 |
| V2 | 修改需求规则 | 新建版本 |
| V3 | 补充异常场景 | 新建版本 |

数据库中必须同时保留 V1、V2、V3。

不允许直接用 V3 内容覆盖 V1。

#### 新版本上传与当前版本切换事务规则

每次用户成功上传并通过文件校验、格式校验及内容解析的新文档，均创建一条新的 `requirement_document_versions` 记录；不得覆盖任何既有版本。新版本自动成为该文档主体的当前版本，规则如下：

1. 文件接收、格式校验和内容解析应在创建版本记录前完成。校验或解析失败时，不创建版本记录，也不改变 `current_version_id`。
2. 创建版本时，服务层开启数据库事务，并先对对应的 `requirement_documents` 主体行执行 `SELECT ... FOR UPDATE`；同时校验文档属于当前组织和项目且未归档。
3. 在持有文档行锁期间，计算该文档下下一个 `version_number`（当前最大版本号加一；尚无版本时从 1 开始），插入新的 `requirement_document_versions` 记录。
4. 在同一事务内，将 `requirement_documents.current_version_id` 更新为刚创建的版本 ID，并更新必要的操作者与更新时间字段；版本记录插入和当前指针更新必须一起提交或一起回滚。
5. 同一文档的并发上传通过文档主体行锁串行化。版本号按取得文档锁并成功提交的版本创建事务顺序递增；后一个成功提交的新版本成为当前版本。
6. 数据库事务提交失败时，不得留下半成品版本或提前切换当前指针；若对象存储文件已先行写入，应由文件服务执行补偿清理或登记为待清理孤立对象。
7. 任何普通更新接口不得接收或直接修改 `current_version_id`。不提供将历史版本设为当前版本的 API 或业务操作；历史版本仅允许读取、下载及追溯。
8. 新版本创建不得修改旧版本内容，也不得修改已经绑定旧版本的 `requirement_analyses.document_version_id`、分析结果或问题确认历史。

**事务边界：** 新版本记录写入与当前版本指针切换属于同一个数据库事务；文件对象的写入/补偿由文件服务负责，不能以对象存储成功代替数据库事务成功。

#### 内容快照原则

`parsed_content` 保存该版本实际解析得到的文本内容。

即使原始文件以后被删除或迁移，历史分析仍然能够读取当时的解析文本。

`file_hash` 用于验证原始文件完整性。

`parsed_content_hash` 用于验证解析文本快照完整性。

#### 当前版本关联

```
ALTER TABLE requirement_documents
ADD CONSTRAINT fk_requirement_documents_current_version
FOREIGN KEY (organization_id, current_version_id)
REFERENCES requirement_document_versions(organization_id, id)
ON DELETE RESTRICT;
```

该约束确保当前版本必须属于同一个组织。

还需要在服务层验证：

*   当前版本必须属于当前文档。
*   不能把同一组织另一个文档的版本设为当前版本。

由于普通外键无法同时验证上述两个关系，后续可以使用复合唯一键与三列复合外键强化约束，建议在正式 DDL 阶段采用：

```
ALTER TABLE requirement_document_versions
ADD CONSTRAINT uq_requirement_document_versions_document_id
UNIQUE (organization_id, document_id, id);

ALTER TABLE requirement_documents
DROP CONSTRAINT fk_requirement_documents_current_version;

ALTER TABLE requirement_documents
ADD CONSTRAINT fk_requirement_documents_current_version
FOREIGN KEY (organization_id, id, current_version_id)
REFERENCES requirement_document_versions(
    organization_id,
    document_id,
    id
)
ON DELETE RESTRICT;
```

这样可以在数据库层确保当前版本属于当前文档。

注意：正式创建时需要先创建版本表，再添加当前版本外键；如果采用 Alembic 分阶段创建，可在同一迁移中先建表、再添加约束。

---

---

### 4. requirement_analysis_jobs

一次完整需求分析业务流程的主体记录。它不代表某一次 AI 执行，也不与单个 AI Task 一对一。

```
CREATE TABLE requirement_analysis_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    document_id UUID NOT NULL,
    document_version_id UUID NOT NULL,

    status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'queued',
            'running',
            'succeeded',
            'failed',
            'canceled'
        )),

    trigger_source VARCHAR(30) NOT NULL DEFAULT 'user'
        CHECK (trigger_source IN ('user', 'system', 'legacy_import')),

    trigger_metadata JSONB NOT NULL DEFAULT '{}'::JSONB,

    requested_by UUID,

    error_code VARCHAR(100),
    error_message TEXT,

    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    failed_at TIMESTAMPTZ,
    canceled_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_requirement_analysis_jobs_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_requirement_analysis_jobs_org_project_id
        UNIQUE (organization_id, project_id, id),

    CONSTRAINT uq_requirement_analysis_jobs_analysis_source
        UNIQUE (
            organization_id,
            project_id,
            document_id,
            document_version_id,
            id
        ),

    CONSTRAINT fk_requirement_analysis_jobs_project_document
        FOREIGN KEY (organization_id, project_id, document_id)
        REFERENCES requirement_documents(
            organization_id,
            project_id,
            id
        )
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_analysis_jobs_document_version
        FOREIGN KEY (
            organization_id,
            document_id,
            document_version_id
        )
        REFERENCES requirement_document_versions(
            organization_id,
            document_id,
            id
        )
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_analysis_jobs_requested_by
        FOREIGN KEY (requested_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_requirement_analysis_jobs_user_trigger
        CHECK (
            trigger_source <> 'user'
            OR requested_by IS NOT NULL
        )
);

CREATE INDEX idx_requirement_analysis_jobs_document_status
    ON requirement_analysis_jobs(
        organization_id,
        document_id,
        status,
        created_at DESC
    );

CREATE INDEX idx_requirement_analysis_jobs_project_status
    ON requirement_analysis_jobs(
        organization_id,
        project_id,
        status,
        created_at DESC
    );
```

#### 字段与关系说明

| 字段 | 说明 |
| --- | --- |
| `organization_id` | 组织归属，所有关联必须处于同一组织 |
| `project_id` | 需求分析所属项目 |
| `document_id` | 需求文档主体 |
| `document_version_id` | 本次分析固定使用的需求文档版本 |
| `status` | Job 业务流程状态，不等同于 AI Task 或 Attempt 状态 |
| `trigger_source` | 触发来源：用户主动请求或系统触发 |
| `trigger_metadata` | 触发上下文快照，不保存密钥或认证信息 |
| `requested_by` | 用户主动触发时的用户 ID；系统触发可为空 |
| `completed_at` | 业务流程成功结束时间 |
| `error_code / error_message` | Job 级最终失败信息 |

#### 业务规则

1. 一个 Job 固定绑定一个项目、一份需求文档主体和一个具体文档版本。
2. 一个 Job 可以关联一个或多个 AI Task；关系通过 0003 中 `ai_tasks.requirement_analysis_job_id` 外键表达。
3. 一个 AI Task 最多归属一个 Requirement Analysis Job；需求分析 Task 不得只依赖 JSON 输入快照或自由文本建立业务归属。
4. 一个 Job 最多产生一条最终 `requirement_analyses` 结果记录；中间阶段输出保存在对应 Task / Attempt 执行结果中，不伪装成多条最终分析记录。
5. 新发起一次完整需求分析必须创建新 Job；同一业务流程内的技术重试沿用原 Job 和 Task，仅新增 Attempt。
6. Job、Task、Attempt 使用各自独立状态字段和状态机。
7. Job 成功完成必须同时满足：所需 AI Task 已达到成功终态，最终分析结果已持久化，且结果绑定本 Job。
8. Job 创建、首个 AI Task 创建及两者关联必须在同一业务事务内完成；不得产生已进入执行态但没有 Task 的 Job。
9. Job 的文档版本在创建后不可变；文档后续上传新版本不得改变该 Job 的输入版本。
10. Job 的当前有效分析切换遵循阶段 0 P0-02：仅成功完成后参与当前有效分析切换，按完成顺序原子更新。

#### Job 状态流转

| 当前状态 | 允许的下一状态 | 触发条件 |
| --- | --- | --- |
| pending | queued / canceled / failed | Job 已建立并创建首个 Task 后进入调度；也可在开始前取消或因初始化错误失败 |
| queued | running / canceled / failed | Worker 开始执行；或取消、调度失败 |
| running | succeeded / failed / canceled | 所需 Task 全部成功且最终分析结果已持久化；必要 Task 耗尽重试失败；或用户取消流程 |
| succeeded / failed / canceled | 无 | 终态，不允许重新打开 |

补充规则：

1. Job 处于 running 时，某个 Task 的 Attempt 失败但仍有可用重试次数，Job 保持 running；Task 重新排队并创建新的 Attempt。
2. Job 只有在所有必需 Task 达到 succeeded，且唯一最终 `requirement_analyses` 结果已在同一业务完成事务中持久化后，才可转为 succeeded。
3. 任一必需 Task 达到 failed 终态，或最终分析结果无法持久化时，Job 转为 failed。
4. 用户取消 Job 时，所有未终结 Task 应进入取消流程；已完成的 Attempt 和事件记录保留。
5. `completed_at` 仅在 succeeded 时写入，`failed_at` 仅在 failed 时写入，`canceled_at` 仅在 canceled 时写入。
6. Job 进入终态后不允许复用；用户主动重新分析必须创建新 Job。

#### 当前有效分析切换规则（P0-02）

- `requirement_documents.current_analysis_id` 是该需求文档主体当前有效分析的唯一指针；它与 `current_version_id` 分离，分别表示当前文档版本和当前有效分析。
- `requirement_documents.analysis_completion_sequence` 是文档级单调递增计数器；每个成功完成的分析在该文档范围内取得一个新的序号。
- `requirement_analyses.completion_sequence` 记录该分析的成功完成顺序；同一组织、同一文档下不得重复。
- 新分析只有在 Job 的全部必需 Task 成功、最终分析结果已持久化后，才可进入成功完成事务并参与当前指针切换。
- 成功完成事务必须先对对应 `requirement_documents` 行执行 `SELECT ... FOR UPDATE`，再递增文档计数器、写入分析的 `completion_sequence` 与 `completed_at`、将 Job 和 Analysis 标记为 succeeded，并更新 `current_analysis_id`；上述操作在同一数据库事务中提交。
- 并发分析通过文档行锁串行化；成功完成事务取得更大序号，最后完成提交的成功分析成为当前有效分析。序号是权威顺序，不能用创建时间、启动时间或模型请求开始时间替代。
- 失败、取消、尚未完成或最终结果未能持久化的 Job 不得递增序号，也不得改变当前有效分析指针；原当前有效分析继续保留。
- 上传新需求文档版本只更新 `current_version_id`，不清空或覆盖 `current_analysis_id`；旧有效分析持续生效，直到同一文档主体下有新的分析成功完成。
- 当前指针的复合外键确保所指分析属于同一组织、项目和文档主体；业务服务必须额外确保目标分析状态为 succeeded。
- 历史分析及其完成序号不可因后续分析完成而覆盖或删除。

#### 删除与历史规则

- Job、Task、Attempt 和分析结果均为历史业务记录，采用 RESTRICT / 逻辑归档策略，不允许级联删除执行历史。
- 失败、取消或部分执行的 Job 保留其已创建 Task、Attempt 和事件记录。
- 不因 Job 失败而删除已经持久化的历史分析结果；结果是否成为当前有效分析由 P0-02 规则独立决定。

### 5\. requirement\_analyses

AI 需求分析记录。

一次分析对应一个明确的文档版本。

```
CREATE TABLE requirement_analyses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    document_id UUID NOT NULL,
    document_version_id UUID NOT NULL,
    job_id UUID,
    is_legacy_import BOOLEAN NOT NULL DEFAULT FALSE,

    analysis_number INTEGER NOT NULL DEFAULT 1,

    status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'queued',
            'running',
            'succeeded',
            'failed',
            'canceled'
        )),

    analysis_result JSONB,
    analysis_summary TEXT,

    model_name VARCHAR(150),
    prompt_version_id UUID,
    error_message TEXT,

    created_by UUID,

    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    completion_sequence BIGINT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_requirement_analyses_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_requirement_analyses_org_project_id
        UNIQUE (organization_id, project_id, id),

    CONSTRAINT uq_requirement_analyses_org_project_document_id
        UNIQUE (organization_id, project_id, document_id, id),

    CONSTRAINT uq_requirement_analyses_document_completion_sequence
        UNIQUE (organization_id, document_id, completion_sequence),

    CONSTRAINT uq_requirement_analyses_number
        UNIQUE (
            organization_id,
            document_version_id,
            analysis_number
        ),

    CONSTRAINT uq_requirement_analyses_job
        UNIQUE (organization_id, job_id),

    CONSTRAINT fk_requirement_analyses_job
        FOREIGN KEY (
            organization_id,
            project_id,
            document_id,
            document_version_id,
            job_id
        )
        REFERENCES requirement_analysis_jobs(
            organization_id,
            project_id,
            document_id,
            document_version_id,
            id
        )
        ON DELETE RESTRICT,

    CONSTRAINT ck_requirement_analyses_job_required
        CHECK (job_id IS NOT NULL OR is_legacy_import = TRUE),

    CONSTRAINT fk_requirement_analyses_project
        FOREIGN KEY (organization_id, project_id)
        REFERENCES projects(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_analyses_document
        FOREIGN KEY (organization_id, document_id)
        REFERENCES requirement_documents(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_analyses_document_version
        FOREIGN KEY (
            organization_id,
            document_id,
            document_version_id
        )
        REFERENCES requirement_document_versions(
            organization_id,
            document_id,
            id
        )
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_analyses_created_by
        FOREIGN KEY (created_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_requirement_analyses_number
        CHECK (analysis_number > 0),

    CONSTRAINT ck_requirement_analyses_completion_sequence
        CHECK (
            completion_sequence IS NULL
            OR (status = 'succeeded' AND completion_sequence > 0)
        ),

    CONSTRAINT ck_requirement_analyses_succeeded_sequence
        CHECK (
            is_legacy_import = TRUE
            OR status <> 'succeeded'
            OR completion_sequence IS NOT NULL
        )
);

CREATE INDEX idx_requirement_analyses_document
    ON requirement_analyses(
        organization_id,
        document_id,
        created_at DESC
    );

CREATE INDEX idx_requirement_analyses_version
    ON requirement_analyses(
        organization_id,
        document_version_id
    );

CREATE INDEX idx_requirement_analyses_status
    ON requirement_analyses(organization_id, status);

CREATE INDEX idx_requirement_analyses_document_completion
    ON requirement_analyses(
        organization_id,
        document_id,
        completion_sequence DESC
    )
    WHERE completion_sequence IS NOT NULL;

ALTER TABLE requirement_documents
ADD CONSTRAINT fk_requirement_documents_current_analysis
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
ON DELETE RESTRICT;
```

#### 关键设计

一次分析必须绑定：

*   所属组织。
*   所属项目。
*   需求文档。
*   需求文档具体版本。

例如：

```
需求文档 A
    ├── V1
    │    ├── 分析 A1
    │    └── 分析 A2
    │
    └── V2
         └── 分析 A3
```

V2 分析不能覆盖 V1 分析结果。

#### AI 字段说明

*   `analysis_result`：结构化分析结果。
*   `analysis_summary`：分析摘要。
*   `model_name`：本次使用的模型名称快照。
*   `prompt_version_id`：使用的 Prompt 版本。
*   `job_id`：关联本次需求分析业务 Job；正常新建分析必须填写。
*   `is_legacy_import`：仅用于迁移无法可靠关联旧 Job 的历史分析；新建分析必须为 FALSE。

AI 执行任务通过 `ai_tasks.requirement_analysis_job_id` 关联 Job，因此一个 Job 可以有多个 Task，而分析结果不再直接绑定某一个 Task。

`prompt_version_id` 暂不建立外键，因为 Prompt 版本表在后续迁移阶段创建；后续迁移完成后再补充外键。

`model_name` 仅用于记录当时实际使用的模型信息，不替代 AI Usage 详细调用记录。

---

### 6\. requirement\_question\_resolutions

需求分析问题确认记录。

一份需求分析可能发现多个需要人工确认的问题。

例如：

```
需求分析 A1
    ├── 问题 Q1
    │    ├── 待确认
    │    └── 已确认
    │
    ├── 问题 Q2
    │    ├── 待确认
    │    └── 已确认
    │
    └── 问题 Q3
         └── 待确认
```

为了保留确认历史，建议将每次确认操作都作为独立记录。

```
CREATE TABLE requirement_question_resolutions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID NOT NULL,
    requirement_analysis_id UUID NOT NULL,

    question_key VARCHAR(120) NOT NULL,

    question_content TEXT NOT NULL,
    question_category VARCHAR(50),

    resolution_status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (resolution_status IN (
            'pending',
            'confirmed',
            'rejected',
            'deferred',
            'needs_more_information'
        )),

    resolution_content TEXT,
    resolution_note TEXT,

    resolved_by UUID,
    resolved_at TIMESTAMPTZ,

    revision_number INTEGER NOT NULL DEFAULT 1,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_requirement_question_resolutions_project
        FOREIGN KEY (organization_id, project_id)
        REFERENCES projects(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_question_resolutions_analysis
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
        ON DELETE RESTRICT,

    CONSTRAINT fk_requirement_question_resolutions_user
        FOREIGN KEY (resolved_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT uq_requirement_question_resolution_revision
        UNIQUE (
            organization_id,
            requirement_analysis_id,
            question_key,
            revision_number
        ),

    CONSTRAINT ck_requirement_question_key_not_empty
        CHECK (length(trim(question_key)) > 0),

    CONSTRAINT ck_requirement_question_revision
        CHECK (revision_number > 0)
);

CREATE INDEX idx_requirement_question_resolutions_analysis
    ON requirement_question_resolutions(
        organization_id,
        project_id,
        requirement_analysis_id
    );

CREATE INDEX idx_requirement_question_resolutions_latest
    ON requirement_question_resolutions(
        organization_id,
        requirement_analysis_id,
        question_key,
        revision_number DESC
    );

CREATE INDEX idx_requirement_question_resolutions_status
    ON requirement_question_resolutions(
        organization_id,
        requirement_analysis_id,
        resolution_status
    );
```

#### 历史记录规则

每次确认或修改结论都创建一条新记录，不覆盖旧记录。

例如：

| 问题 | 版本 | 状态 | 处理人 |
| --- | --- | --- | --- |
| Q1 | 1 | pending | 系统 |
| Q1 | 2 | needs\_more\_information | 测试负责人 |
| Q1 | 3 | confirmed | 产品负责人 |

这样可以还原完整的确认过程。

#### 待确认问题稳定标识与状态门禁（P0-05）

- `open_questions` 是需求分析结果中的问题集合。最终分析结果持久化时，后端必须为每个问题生成服务端 UUID 字符串作为 `question_key`；不得依赖问题文本、数组下标或模型自行生成的 ID 作为长期主键。
- 同一个 `question_key` 在同一 `requirement_analysis_id` 内保持稳定，所有确认/修改操作沿用该 key 并递增 `revision_number`；重新分析会创建新的 Analysis 和新的 question_key，旧确认记录仍绑定旧 Analysis，不能用于新分析的门禁。
- 后端必须把生成的 `question_key` 同时写入 `analysis_result.open_questions[]` 和对应的初始问题记录；初始记录为 `revision_number=1`、`resolution_status='pending'`。分析结果和问题记录必须在同一事务中持久化，键集合或数量不一致时不得将 Job/Analysis 标记为 succeeded。
- 每次用户确认、拒绝、延期或要求补充信息，都追加一条新 revision，不覆盖旧记录。最新状态按同一分析、同一 question_key 的最大 revision_number 读取。
- **只有 `confirmed` 是已解决状态。** `pending`、`rejected`、`deferred`、`needs_more_information` 全部属于未解决状态，任意一个问题的最新状态不是 `confirmed`，都必须阻断测试点生成。`rejected` 表示用户明确拒绝该问题所述内容，但不等同于确认问题已解决。
- 只有当前有效 Analysis 的问题记录参与测试点生成门禁；旧 Analysis 的确认记录只用于历史追溯，不能继承到新 Analysis。
- 门禁判断必须以每个 `question_key` 的最大 `revision_number` 对应记录为准；不得因历史上曾出现 `confirmed` 就忽略后续的 `rejected`、`deferred` 或 `needs_more_information`。
- `open_questions` 与问题记录的 question_key 集合必须完全一致；缺少记录、额外记录、重复 key 或没有有效最新 revision 均按数据完整性错误 fail-closed，不得放行。

如果需要查询某个问题的最新状态：

```
SELECT DISTINCT ON (question_key)
    *
FROM requirement_question_resolutions
WHERE organization_id = :organization_id
  AND requirement_analysis_id = :requirement_analysis_id
ORDER BY question_key, revision_number DESC;
```

---

## 四、组织隔离与权限规则

本批次的所有业务表均需要通过 `organization_id` 隔离。

推荐使用以下关系约束：

```
projects
    UNIQUE (organization_id, id)

requirement_documents
    FOREIGN KEY (organization_id, project_id)
    REFERENCES projects(organization_id, id)

requirement_document_versions
    FOREIGN KEY (organization_id, document_id)
    REFERENCES requirement_documents(organization_id, id)

requirement_analyses
    FOREIGN KEY (organization_id, document_id, document_version_id)
    REFERENCES requirement_document_versions(organization_id, document_id, id)
```

服务层必须检查：

1.  当前用户是否拥有该组织的有效 Membership。
2.  当前用户是否具备对应操作权限。
3.  项目是否属于当前组织。
4.  文档是否属于该项目。
5.  文档版本是否属于该文档。
6.  分析是否绑定正确的文档版本。
7.  问题确认是否属于当前分析。

不能只根据前端传来的 `organization_id` 判断数据归属。

---

## 五、历史数据与不可变性

以下数据应视为历史快照：

| 数据 | 是否允许覆盖 |
| --- | --- |
| 需求文档版本内容 | 不允许 |
| 文档解析内容快照 | 不允许 |
| 历史 AI 分析结果 | 不允许 |
| 历史问题确认记录 | 不允许 |

如需修正：

*   文档内容变化：创建新文档版本。
*   AI 分析重新执行：创建新的分析记录。
*   问题确认结论变化：创建新的确认记录。

生产环境可以通过数据库触发器或严格的应用服务权限进一步保护历史记录。第一版至少应做到应用层禁止更新历史内容，并使用审计日志记录修改行为。

---

## 六、迁移顺序

`0002_project_requirement` 的建议执行顺序：

1.  创建 `projects`。
2.  创建 `requirement_documents`，先定义 `current_version_id`、`current_analysis_id` 和 `analysis_completion_sequence` 字段，暂不添加两个当前指针外键。
3.  创建 `requirement_document_versions`。
4.  创建 `requirement_analysis_jobs`。
5.  创建 `requirement_analyses`，添加 Job 复合外键、文档完成序号唯一约束及成功状态约束。
6.  创建 `requirement_question_resolutions`。
7.  在版本表和分析表均创建后，添加文档当前版本及当前有效分析的复合外键。
8.  创建所有索引。
9.  创建必要的历史不可变性保护机制。

依赖说明：

*   `organizations`、`users` 来自 `0001_identity_organization`。
*   `ai_tasks.requirement_analysis_job_id` 依赖 0002 创建的 Job；由 0003 创建 AI Task 时建立外键。
*   `prompt_version_id` 依赖后续 Prompt 模块。
*   `source_file_id` 依赖后续文件模块。

后续迁移完成时，再补充跨模块外键。

---

## 七、旧数据库迁移映射

| 旧数据 | V2 目标表 | 迁移方式 |
| --- | --- | --- |
| 旧项目记录 | `projects` | 映射项目 ID |
| 旧需求文档记录 | `requirement_documents` | 建立文档主体 |
| 旧文档文件信息 | `requirement_document_versions` | 生成初始版本 |
| 旧解析内容 | `requirement_document_versions.parsed_content` | 保留原始解析文本 |
| 旧文档 Hash | `requirement_document_versions.file_hash` | 映射并核验 |
| 旧需求分析 Job | `requirement_analysis_jobs` | 保留 Job 主体、文档版本、状态和时间；不映射为 AI Task |
| 旧 AI 分析记录 | `requirement_analyses` | 绑定对应文档版本 |
| 旧问题确认数据 | `requirement_question_resolutions` | 按实际历史记录迁移 |

注意：

*   旧 `requirement_analysis_jobs` 记录直接迁移为独立 Job；旧库没有可证明的 AI Task、Attempt、Event 和 Usage 明细，不得补造。
*   旧 Job 状态显式映射：`pending → pending`、`running → running`、`completed → succeeded`、`failed → failed`；未知值保留原始值并进入人工核对。
*   旧 Job 没有可靠触发用户字段，迁移时设置 `trigger_source = 'legacy_import'`、`requested_by = NULL`，不得伪造用户或误标为 system 触发。
*   旧 `completed_at` 仅在原状态为 completed 时映射到新 `completed_at`。原状态为 failed 且旧完成时间语义无法证明时，将原值保存在迁移元数据中，`failed_at` 留空并记录异常。
*   旧 Job 的 `document_id` 必须通过旧文档版本映射同时解析出新 `document_id` 和 `document_version_id`；无法唯一解析时停止该记录迁移并报告异常。
*   旧分析结果仅在来源文档版本和 Job 执行时间等证据能够唯一确认时关联 `job_id`；无法证明的历史分析保留 `job_id = NULL` 并标记 `is_legacy_import = TRUE`，同时记录迁移说明。
*   旧数据没有的用户 ID 不得伪造。
*   无法确定来源版本的 AI 分析不得随意绑定到最新版本。
*   如果旧系统没有问题确认历史，只能迁移能够确认的最终状态，不得补造历史过程。
*   旧文件不存在时，不得将其标记为有效可用文件。

---

## 八、迁移验收清单

### 项目

- [ ] 不同组织允许使用相同项目编码。
- [ ] 同一组织不允许项目编码重复。
- [ ] 不允许关联其他组织的项目。

### 需求文档

- [ ] 同一项目允许创建多个需求文档。
- [ ] 一个文档可以拥有多个历史版本。
- [ ] 同一文档版本号不能重复。
- [ ] 当前版本必须属于该文档。
- [ ] 不允许跨组织关联文档。

### AI 分析

- [ ] 一个 Job 可以关联一个或多个 AI Task。
- [ ] 一个 AI Task 最多归属一个 Job，技术重试仅新增 Attempt。
- [ ] 一个 Job 最多关联一条最终分析结果。
- [ ] 新建分析必须绑定 Job；仅无法证明来源的旧历史分析允许 legacy 未关联。
- [ ] 一个文档版本允许多次分析。
- [ ] 每次分析绑定准确的文档版本。
- [ ] 分析结果不能覆盖其他分析记录。
- [ ] 文档更新不会改变旧分析所引用的版本。

### 问题确认

- [ ] 一次分析允许多个问题。
- [ ] 同一问题允许多次确认修订。
- [ ] 历史确认记录保留。
- [ ] 无法跨组织确认其他分析的问题。

### 数据完整性

- [ ] 所有组织级外键均有复合约束。
- [ ] 所有索引创建成功。
- [ ] 文档、分析和确认历史可完整追溯。
- [ ] 外部模块关联字段在对应迁移完成后补充外键。

---

## 九、本阶段交付结论

完成 `0002_project_requirement` 后，系统具备：

*   多组织项目管理基础。
*   需求文档管理。
*   不可覆盖的文档版本体系。
*   基于指定文档版本的 AI 分析记录。
*   需求问题确认及历史追踪。

本阶段不实现 AI 分析执行流程，也不实现文档上传接口、文件解析 Worker 或前端页面。

这些能力分别由后续 AI 工作流、文件存储和前端阶段负责。

#### User 历史操作者外键保留规则（AUTH-06）

projects.created_by / updated_by、requirement_documents.created_by / updated_by、requirement_document_versions.created_by、requirement_analyses.created_by、requirement_question_resolutions.resolved_by 均为历史操作者关联，统一采用 ON DELETE RESTRICT。用户逻辑删除后保留原 User UUID；User 最终物理删除必须等待这些历史记录达到各自合法清理条件并完成清理。不得通过 SET NULL 破坏历史操作者关联。本规则不改变各字段当前 NULL 属性；projects.created_by 的 NOT NULL 与字段字典一致性须在正式字段字典同步时核对。
