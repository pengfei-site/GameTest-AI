# 0003_ai_platform_tasks：AI 平台与任务调度 DDL 设计
## 0003\_ai\_platform\_tasks：AI 平台与任务调度 DDL 设计

**文档状态：** DDL 设计稿  
**迁移编号：** `0003_ai_platform_tasks`  
**目标数据库：** PostgreSQL 16+  
**目标表数量：** 6 张

---

## 一、设计目标

本次迁移建立统一 AI 调用与任务执行基础设施。

需要解决：

1.  如何统一接入不同 AI Provider。
2.  如何管理不同 Provider 下的模型配置。
3.  如何创建、调度和追踪 AI Task。
4.  如何区分业务任务与技术重试。
5.  如何记录任务执行过程和进度事件。
6.  如何统计每次模型调用的 Token、耗时和费用。
7.  如何支持失败重试、任务取消和异常恢复。
8.  如何避免任务重复执行和重复计费。

### 本批次 6 张表

| 序号 | 表名 | 用途 |
| --- | --- | --- |
| 1 | `ai_providers` | AI 服务商配置 |
| 2 | `ai_model_configs` | 模型配置 |
| 3 | `ai_tasks` | AI 任务主体 |
| 4 | `ai_task_attempts` | 每次实际执行尝试 |
| 5 | `ai_task_events` | 任务事件和进度记录 |
| 6 | `ai_usage_records` | AI 调用用量和费用记录 |

### 核心关系

```
organizations
    │
    └── requirement_analysis_jobs
           │
           └── ai_tasks（0..N，通过 requirement_analysis_job_id 关联）
                    │
                    ├── ai_task_attempts
                    │       │
                    │       └── ai_usage_records
                    │
                    └── ai_task_events

ai_providers
    │
    └── ai_model_configs
             │
             └── ai_tasks
                    │
                    └── ai_task_attempts
```

一个 AI Task 可以有多次 Attempt。

一个 Attempt 可以产生多次模型调用，因此可以对应多条 Usage Record。

一个 AI Task 可以产生多条 Event。

---

## 二、核心业务规则

### 1\. 业务批次与 AI Task：一对多

沿用已经确认的业务规则：

```
测试点生成批次
    ├── AI Task 1
    ├── AI Task 2
    └── AI Task 3

测试用例生成批次
    ├── AI Task 4
    ├── AI Task 5
    └── AI Task 6
```

业务批次与 AI Task 的关系由各业务领域的明确关联关系维护，不在 `ai_tasks` 中使用通用的 `resource_type + resource_id` 多态外键。需求分析 Job 通过 `ai_tasks.requirement_analysis_job_id` 专用外键建立 1:N 关系；测试点批次和测试用例批次仍使用各自的专用关联表。

后续通过：

*   `test_point_batch_tasks`
*   `test_case_generation_batch_tasks`

维护明确的业务关系。

### 2\. Requirement Analysis Job、AI Task 与 Attempt

需求分析执行链：

```
requirement_analysis_jobs（业务流程）
    ├── ai_tasks（AI 工作项 1）
    │       └── ai_task_attempts（技术尝试 1..N）
    ├── ai_tasks（AI 工作项 2，可选）
    │       └── ai_task_attempts（技术尝试 1..N）
    └── requirement_analyses（最终分析结果，最多一条）
```

- Job 管理完整需求分析业务生命周期。
- Task 管理可独立调度的 AI 工作项，通过 `requirement_analysis_job_id` 归属 Job。
- Attempt 管理 Task 的单次技术执行；技术重试只新增 Attempt。
- `requirement_analyses.job_id` 关联 Job 的最终分析结果，不直接绑定某一个 Task。
- Job 成功终态必须有最终分析结果；该跨表条件由业务服务在同一事务中保证。

### 3\. AI Task 与 Attempt

```
AI Task
    │
    ├── Attempt 1：failed
    │
    ├── Attempt 2：failed
    │
    └── Attempt 3：succeeded
```

规则：

*   用户发起一次 AI 工作，创建一个 AI Task。
*   技术性重试创建新的 Attempt。
*   不因普通重试创建新的业务批次。
*   不因普通重试创建新的 AI Task。
*   每个 Attempt 保存自己的执行结果和错误信息。

### 3\. Usage 统计

一次 Attempt 可能包含多个模型调用：

```
Attempt 1
    ├── 模型调用 1：需求分析
    ├── 模型调用 2：结果修正
    └── 模型调用 3：结构化校验后的补充生成
```

每次实际模型调用都应该单独产生一条 `ai_usage_records`。

不能只在 Task 结束时保存一个累计 Token 数，否则无法准确追踪不同模型调用的成本。

---

## 三、DDL 草案

### 1\. ai\_providers

AI 服务商配置表。

用于统一管理 OpenAI、DeepSeek 以及其他兼容接口的 Provider。

```
CREATE TABLE ai_providers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID,

    code VARCHAR(80) NOT NULL,
    name VARCHAR(150) NOT NULL,

    provider_type VARCHAR(50) NOT NULL,

    base_url TEXT,

    api_key_encrypted TEXT,
    api_key_encryption_key_id VARCHAR(100),

    auth_type VARCHAR(30) NOT NULL DEFAULT 'api_key'
        CHECK (auth_type IN (
            'api_key',
            'none',
            'custom'
        )),

    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN (
            'active',
            'disabled',
            'error'
        )),

    is_default BOOLEAN NOT NULL DEFAULT FALSE,

    extra_config JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_by UUID,
    updated_by UUID,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_ai_providers_id_org
        UNIQUE (id, organization_id),

    CONSTRAINT fk_ai_providers_organization
        FOREIGN KEY (organization_id)
        REFERENCES organizations(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_providers_created_by
        FOREIGN KEY (created_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_providers_updated_by
        FOREIGN KEY (updated_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_ai_providers_scope_code
        CHECK (length(trim(code)) > 0)
);
```

索引：

```
CREATE UNIQUE INDEX uq_ai_providers_platform_code
    ON ai_providers(code)
    WHERE organization_id IS NULL;

CREATE UNIQUE INDEX uq_ai_providers_org_code
    ON ai_providers(organization_id, code)
    WHERE organization_id IS NOT NULL;

CREATE UNIQUE INDEX uq_ai_providers_platform_default
    ON ai_providers(is_default)
    WHERE organization_id IS NULL
      AND is_default = TRUE;

CREATE UNIQUE INDEX uq_ai_providers_org_default
    ON ai_providers(organization_id)
    WHERE organization_id IS NOT NULL
      AND is_default = TRUE;

CREATE INDEX idx_ai_providers_org_status
    ON ai_providers(organization_id, status);
```

#### 字段说明

| 字段 | 说明 |
| --- | --- |
| `organization_id` | NULL 表示平台级 Provider；非 NULL 表示组织级 Provider |
| `code` | Provider 唯一编码 |
| `provider_type` | 服务商类型，例如 openai、deepseek、compatible |
| `base_url` | API 地址 |
| `api_key_encrypted` | 加密后的 API Key |
| `api_key_encryption_key_id` | 用于密钥轮换的密钥标识 |
| `auth_type` | 认证方式 |
| `status` | Provider 状态 |
| `is_default` | 当前作用域下的默认 Provider |
| `extra_config` | Provider 特有配置 |

#### Provider 作用域

支持两种配置：

**平台级配置**

```
organization_id = NULL
```

平台统一提供模型服务。

**组织级配置**

```
organization_id = 某个组织 UUID
```

组织自行配置自己的 AI Provider。

组织级配置优先级建议高于平台默认配置，但具体使用哪一组配置必须在任务创建时确定，不能在执行过程中随意切换。

#### 安全要求

*   API Key 必须使用服务端加密密钥加密。
*   不允许明文保存 API Key。
*   不允许在 API 响应、日志或异常堆栈中输出密钥。
*   数据库加密密钥不应与业务数据库备份放在同一位置。
*   支持密钥轮换。
*   修改 API Key 时需要重新加密保存。

---

### 2\. ai\_model\_configs

AI 模型配置表。

同一个 Provider 可以配置多个模型。

```
CREATE TABLE ai_model_configs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID,
    provider_id UUID NOT NULL,

    model_code VARCHAR(150) NOT NULL,
    display_name VARCHAR(150) NOT NULL,

    model_family VARCHAR(80),

    context_window INTEGER,
    max_output_tokens INTEGER,

    temperature NUMERIC(4,3),
    top_p NUMERIC(4,3),

    input_price_per_million NUMERIC(18,8),
    output_price_per_million NUMERIC(18,8),

    price_currency VARCHAR(10) NOT NULL DEFAULT 'USD',

    supports_json_mode BOOLEAN NOT NULL DEFAULT FALSE,
    supports_streaming BOOLEAN NOT NULL DEFAULT TRUE,
    supports_vision BOOLEAN NOT NULL DEFAULT FALSE,

    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN (
            'active',
            'disabled',
            'deprecated'
        )),

    extra_config JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_ai_model_configs_id_org
        UNIQUE (id, organization_id),

    CONSTRAINT uq_ai_model_configs_org_provider_id
        UNIQUE (organization_id, provider_id, id),

    CONSTRAINT fk_ai_model_configs_provider
        FOREIGN KEY (provider_id)
        REFERENCES ai_providers(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_ai_model_context_window
        CHECK (context_window IS NULL OR context_window > 0),

    CONSTRAINT ck_ai_model_max_output
        CHECK (max_output_tokens IS NULL OR max_output_tokens > 0),

    CONSTRAINT ck_ai_model_temperature
        CHECK (
            temperature IS NULL
            OR temperature BETWEEN 0 AND 2
        ),

    CONSTRAINT ck_ai_model_top_p
        CHECK (
            top_p IS NULL
            OR top_p BETWEEN 0 AND 1
        ),

    CONSTRAINT ck_ai_model_input_price
        CHECK (
            input_price_per_million IS NULL
            OR input_price_per_million >= 0
        ),

    CONSTRAINT ck_ai_model_output_price
        CHECK (
            output_price_per_million IS NULL
            OR output_price_per_million >= 0
        )
);
```

索引：

```
CREATE UNIQUE INDEX uq_ai_model_configs_platform_code
    ON ai_model_configs(provider_id, model_code)
    WHERE organization_id IS NULL;

CREATE UNIQUE INDEX uq_ai_model_configs_org_code
    ON ai_model_configs(
        organization_id,
        provider_id,
        model_code
    )
    WHERE organization_id IS NOT NULL;

CREATE INDEX idx_ai_model_configs_provider
    ON ai_model_configs(provider_id, status);

CREATE INDEX idx_ai_model_configs_org_status
    ON ai_model_configs(organization_id, status);
```

#### 设计说明

一个 Provider 可以配置多个模型：

```
DeepSeek
    ├── deepseek-chat
    └── deepseek-reasoner

OpenAI
    ├── gpt-model-A
    └── gpt-model-B
```

模型价格使用：

```
NUMERIC(18,8)
```

避免使用 FLOAT 保存价格，减少浮点精度问题。

价格字段代表配置价格快照，不应作为永远不变的历史成本依据。

每次真实调用的费用应记录在 `ai_usage_records`。

#### 重要约束

这里通过：

```
FOREIGN KEY (provider_id, organization_id)
REFERENCES ai_providers(id, organization_id)
```

确保模型配置与 Provider 属于相同作用域。

平台级模型配置只能关联平台级 Provider。

组织级模型配置只能关联同一组织的 Provider。

---

### 3\. ai\_tasks

AI Task 主表。

负责记录一次完整 AI 工作的生命周期。

```
CREATE TABLE ai_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    project_id UUID,
    requirement_analysis_job_id UUID,

    task_type VARCHAR(80) NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'queued',
            'running',
            'succeeded',
            'failed',
            'canceled'
        )),

    priority SMALLINT NOT NULL DEFAULT 5,

    idempotency_key VARCHAR(255) NOT NULL,

    requested_by UUID,

    model_config_id UUID,
    provider_id UUID,

    input_snapshot JSONB NOT NULL DEFAULT '{}'::JSONB,

    result_data JSONB,

    error_code VARCHAR(100),
    error_message TEXT,

    total_attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,

    progress INTEGER NOT NULL DEFAULT 0
        CHECK (progress BETWEEN 0 AND 100),

    queued_at TIMESTAMPTZ,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    failed_at TIMESTAMPTZ,

    cancel_requested_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_ai_tasks_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_ai_tasks_org_project_id
        UNIQUE (organization_id, project_id, id),

    CONSTRAINT uq_ai_tasks_idempotency
        UNIQUE (organization_id, idempotency_key),

    CONSTRAINT fk_ai_tasks_organization
        FOREIGN KEY (organization_id)
        REFERENCES organizations(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_tasks_project
        FOREIGN KEY (organization_id, project_id)
        REFERENCES projects(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_tasks_requirement_analysis_job
        FOREIGN KEY (organization_id, project_id, requirement_analysis_job_id)
        REFERENCES requirement_analysis_jobs(organization_id, project_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_ai_tasks_requirement_analysis_job
        CHECK (
            (task_type = 'requirement_analysis'
                AND project_id IS NOT NULL
                AND requirement_analysis_job_id IS NOT NULL)
            OR
            (task_type <> 'requirement_analysis'
                AND requirement_analysis_job_id IS NULL)
        ),

    CONSTRAINT fk_ai_tasks_requested_by
        FOREIGN KEY (requested_by)
        REFERENCES users(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_tasks_model_config
        FOREIGN KEY (model_config_id)
        REFERENCES ai_model_configs(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_tasks_provider
        FOREIGN KEY (provider_id)
        REFERENCES ai_providers(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_ai_tasks_attempt_count
        CHECK (
            total_attempts >= 0
            AND max_attempts > 0
        )
);
```

索引：

```
CREATE INDEX idx_ai_tasks_org_status
    ON ai_tasks(organization_id, status, created_at DESC);

CREATE INDEX idx_ai_tasks_org_project
    ON ai_tasks(organization_id, project_id)
    WHERE project_id IS NOT NULL;

CREATE INDEX idx_ai_tasks_requirement_analysis_job
    ON ai_tasks(organization_id, project_id, requirement_analysis_job_id)
    WHERE requirement_analysis_job_id IS NOT NULL;

CREATE INDEX idx_ai_tasks_org_type
    ON ai_tasks(organization_id, task_type, created_at DESC);

CREATE INDEX idx_ai_tasks_pending
    ON ai_tasks(priority DESC, created_at ASC)
    WHERE status IN ('pending', 'queued');

CREATE INDEX idx_ai_tasks_requested_by
    ON ai_tasks(organization_id, requested_by);

CREATE INDEX idx_ai_tasks_created_at
    ON ai_tasks(created_at DESC);
```

#### 字段说明

| 字段 | 说明 |
| --- | --- |
| `project_id` | 任务所属项目；需求分析 Task 必须与 Job 项目一致 | 
| `requirement_analysis_job_id` | 需求分析 Task 的业务 Job；一个 Job 可关联多个 Task | 
| `task_type` | AI 工作类型 |
| `status` | 任务状态 |
| `priority` | 调度优先级 |
| `idempotency_key` | 幂等标识 |
| `requested_by` | 发起人 |
| `model_config_id` | 任务选定的模型配置 |
| `provider_id` | 任务选定的 Provider |
| `input_snapshot` | 任务输入快照 |
| `result_data` | 最终结构化结果 |
| `total_attempts` | 已创建的 Attempt 数 |
| `max_attempts` | 最大执行尝试次数 |
| `progress` | 当前进度百分比 |
| `cancel_requested_at` | 取消请求时间 |

#### 需求分析 Job 归属

需求分析 Task 使用 `requirement_analysis_job_id` 外键关联 `requirement_analysis_jobs`：

- 一个 Job 可以关联多个 AI Task。
- 一个 AI Task 最多归属一个需求分析 Job，且 Task 的 `project_id` 必须与 Job 的 `project_id` 一致；数据库复合外键强制保证。
- 该字段为空的 Task 不属于需求分析 Job。
- 字段非空时，`task_type` 必须为 `requirement_analysis`。
- 外键同时校验 organization_id，禁止跨组织关联。
- 不使用 `resource_type + resource_id` 多态关联，也不在 Job 表保存单个 `ai_task_id`。

#### task\_type 建议

```
requirement_analysis
test_point_generation
test_point_review
test_case_generation
test_case_review
test_case_regeneration
```

第一版可以使用 VARCHAR 保存类型，后续新增任务类型不需要修改数据库 ENUM。

#### 幂等规则

`idempotency_key` 用于避免同一次用户请求重复创建 AI Task。

例如：

```
organization_id = org-A
idempotency_key = request-20261130-001
```

相同组织内重复提交相同幂等键时，应该返回已有 Task，而不是再创建一条。

注意：

*   对需求分析任务，`requirement_analysis_job_id` 必须指向所属业务 Job；一个 Job 可拥有多个任务阶段 Task。
*   幂等键应由业务请求端生成或由服务端可靠生成。
*   不应该直接使用 Task 类型作为幂等键。
*   用户主动重新生成内容属于新的业务请求，应使用新的幂等键。

#### 输入快照

`input_snapshot` 保存任务创建时的输入上下文。

例如：

```
{
  "document_version_id": "uuid",
  "analysis_id": "uuid",
  "generation_options": {
    "language": "zh-CN"
  }
}
```

这里仅展示结构示例。

对于有业务关联的数据，后续应通过业务关联表和专用外键建立真实关系，不能只依赖 JSON 中的 ID 保证数据完整性。

敏感信息、API Key、密码和访问令牌不得放入输入快照。

---

### 4\. ai\_task\_attempts

AI Task 执行尝试表。

一个 Task 可以有多个 Attempt。

```
CREATE TABLE ai_task_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    task_id UUID NOT NULL,

    attempt_number INTEGER NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'queued',
            'running',
            'succeeded',
            'failed',
            'canceled'
        )),

    worker_id VARCHAR(150),

    provider_id UUID,
    model_config_id UUID,

    model_name_snapshot VARCHAR(150),
    provider_name_snapshot VARCHAR(150),

    request_snapshot JSONB,
    response_snapshot JSONB,

    error_code VARCHAR(100),
    error_message TEXT,

    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_ai_task_attempts_task_number
        UNIQUE (organization_id, task_id, attempt_number),

    CONSTRAINT uq_ai_task_attempts_org_id
        UNIQUE (organization_id, id),

    CONSTRAINT uq_ai_task_attempts_org_task_id
        UNIQUE (organization_id, task_id, id),

    CONSTRAINT fk_ai_task_attempts_task
        FOREIGN KEY (organization_id, task_id)
        REFERENCES ai_tasks(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_attempts_provider
        FOREIGN KEY (provider_id)
        REFERENCES ai_providers(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_attempts_model
        FOREIGN KEY (model_config_id)
        REFERENCES ai_model_configs(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_ai_task_attempt_number
        CHECK (attempt_number > 0)
);
```

索引：

```
CREATE INDEX idx_ai_task_attempts_task
    ON ai_task_attempts(
        organization_id,
        task_id,
        attempt_number DESC
    );

CREATE INDEX idx_ai_task_attempts_status
    ON ai_task_attempts(status, created_at DESC);

CREATE INDEX idx_ai_task_attempts_worker
    ON ai_task_attempts(worker_id)
    WHERE status = 'running';
```

#### 为什么需要 Attempt？

不能只在 `ai_tasks` 中保存一个错误信息。

例如：

| Task | Attempt | 状态 | 错误 |
| --- | --- | --- | --- |
| T001 | 1 | failed | 请求超时 |
| T001 | 2 | failed | 模型服务异常 |
| T001 | 3 | succeeded | 成功 |

如果只保存 Task 当前状态，就会丢失前两次失败原因。

#### Attempt 快照规则

对使用 Prompt 管理体系的 AI Task，每个新 Attempt 必须在 Attempt 创建事务中关联且仅关联一条 Prompt Execution Snapshot。快照通过 `attempt_id` 唯一归属该 Attempt；Prompt Snapshot 表是 Prompt 版本和执行上下文的唯一权威来源，`ai_task_attempts` 不再冗余保存 `prompt_version_id` 或 `prompt_snapshot_id`。

技术重试创建新的 Snapshot 行，但必须从同一 Task 的首次 Attempt 根快照复制 `template_id`、`prompt_version_id`、脱敏变量值、渲染 Prompt 哈希、规范化输入哈希、模型配置快照、有效执行参数及脱敏元数据。重试快照的 `source_snapshot_id` 始终指向首次 Attempt 的根快照，不形成逐次重试链；所有这些上下文字段必须与根快照一致。每次 Attempt 自己的请求/响应快照、执行状态、错误和 Usage 仍独立保存。

每次 Attempt 应保留：

*   实际使用的 Provider。
*   实际使用的模型。
*   请求参数快照。
*   可安全保存的响应快照。
*   开始和完成时间。
*   执行 Worker 标识。
*   错误码和错误信息。

请求与响应快照必须进行脱敏处理。

对于包含大量文本的模型请求，建议限制快照大小或保存经过脱敏、裁剪的内容，避免数据库无限增长。

---

#### Task / Attempt 状态流转

**AI Task 状态**

| 当前状态 | 允许的下一状态 | 触发条件 |
| --- | --- | --- |
| pending | queued / canceled / failed | 任务已创建并等待调度，或初始化失败、取消 |
| queued | running / canceled / failed | Worker 开始执行，或取消、调度失败 |
| running | succeeded / queued / failed / canceled | Attempt 成功；Attempt 失败但仍可重试；重试耗尽；或取消 |
| succeeded / failed / canceled | 无 | Task 终态，不允许重新打开 |

**Attempt 状态**

| 当前状态 | 允许的下一状态 | 触发条件 |
| --- | --- | --- |
| pending | queued / running / canceled | Attempt 已创建并等待执行 |
| queued | running / canceled | Worker 开始执行或取消 |
| running | succeeded / failed / canceled | 单次技术执行完成、失败或取消 |
| succeeded / failed / canceled | 无 | Attempt 终态，不允许复用或重新打开 |

**重试规则**

1. 一次技术执行失败，若 Task 尚有剩余尝试次数，当前 Attempt 以 failed 结束，Task 回到 queued，创建新的 Attempt，Attempt 序号递增。
2. 技术重试不得创建新的 AI Task 或 Requirement Analysis Job。
3. Attempt 达到终态后不可修改为其他状态；重试必须追加新 Attempt。
4. Task 的 `attempt_count` / `total_attempts` 只能按实际创建的 Attempt 递增，不得预先计数。
5. Task 达到最大尝试次数仍未成功时转为 failed；其所属 Job 是否失败由 Job 的必需 Task 完成规则决定。
6. Job 在 Task 技术重试期间保持 running；Attempt 的失败状态不能直接覆盖 Job 的业务状态。

### 5\. ai\_task\_events

AI Task 事件表。

用于记录任务进度和状态变化。

```
CREATE TABLE ai_task_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,
    task_id UUID NOT NULL,
    attempt_id UUID,

    sequence_number BIGINT NOT NULL,

    event_type VARCHAR(80) NOT NULL,

    event_payload JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_ai_task_events_sequence
        UNIQUE (organization_id, task_id, sequence_number),

    CONSTRAINT fk_ai_task_events_task
        FOREIGN KEY (organization_id, task_id)
        REFERENCES ai_tasks(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_task_events_attempt
        FOREIGN KEY (organization_id, task_id, attempt_id)
        REFERENCES ai_task_attempts(organization_id, task_id, id)
        ON DELETE RESTRICT
);
```

索引：

```
CREATE INDEX idx_ai_task_events_task_sequence
    ON ai_task_events(
        organization_id,
        task_id,
        sequence_number
    );

CREATE INDEX idx_ai_task_events_attempt
    ON ai_task_events(attempt_id)
    WHERE attempt_id IS NOT NULL;

CREATE INDEX idx_ai_task_events_created
    ON ai_task_events(created_at DESC);
```

#### 事件类型建议

```
task_created
task_queued
task_started
attempt_created
attempt_started
progress_updated
model_call_started
model_call_completed
attempt_failed
attempt_succeeded
retry_scheduled
cancel_requested
task_canceled
task_succeeded
task_failed
```

#### 事件示例

```
{
  "event_type": "progress_updated",
  "event_payload": {
    "progress": 45,
    "stage": "generating",
    "message": "正在生成测试点"
  }
}
```

#### 设计规则

*   事件记录采用追加模式。
*   不允许普通业务操作修改历史事件。
*   同一个 Task 的事件使用递增 `sequence_number`。
*   前端可以通过 SSE 获取新事件。
*   SSE 断线重连时，可以根据最后接收的序号继续查询事件。

这里不建议直接将 SSE 作为唯一的进度存储方式。

PostgreSQL 中的事件记录才是持久化依据。

---

### 6\. ai\_usage\_records

AI 调用用量记录表。

用于统计 Token、模型费用、请求耗时和模型调用情况。

```
CREATE TABLE ai_usage_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    organization_id UUID NOT NULL,

    task_id UUID NOT NULL,
    attempt_id UUID NOT NULL,

    provider_id UUID,
    model_config_id UUID,

    provider_name_snapshot VARCHAR(150),
    model_name_snapshot VARCHAR(150),

    call_type VARCHAR(50) NOT NULL DEFAULT 'generation',

    input_tokens BIGINT NOT NULL DEFAULT 0,
    output_tokens BIGINT NOT NULL DEFAULT 0,
    total_tokens BIGINT NOT NULL DEFAULT 0,

    cached_input_tokens BIGINT NOT NULL DEFAULT 0,
    reasoning_tokens BIGINT NOT NULL DEFAULT 0,

    input_cost NUMERIC(18,8),
    output_cost NUMERIC(18,8),
    total_cost NUMERIC(18,8),

    currency VARCHAR(10) NOT NULL DEFAULT 'USD',

    latency_ms BIGINT,

    request_id VARCHAR(255),

    usage_source VARCHAR(30) NOT NULL DEFAULT 'provider'
        CHECK (usage_source IN (
            'provider',
            'estimated',
            'manual'
        )),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_ai_usage_task
        FOREIGN KEY (organization_id, task_id)
        REFERENCES ai_tasks(organization_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_usage_attempt
        FOREIGN KEY (organization_id, task_id, attempt_id)
        REFERENCES ai_task_attempts(organization_id, task_id, id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_usage_provider
        FOREIGN KEY (provider_id)
        REFERENCES ai_providers(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_ai_usage_model
        FOREIGN KEY (model_config_id)
        REFERENCES ai_model_configs(id)
        ON DELETE RESTRICT,

    CONSTRAINT ck_ai_usage_tokens
        CHECK (
            input_tokens >= 0
            AND output_tokens >= 0
            AND total_tokens >= 0
            AND cached_input_tokens >= 0
            AND reasoning_tokens >= 0
        ),

    CONSTRAINT ck_ai_usage_cost
        CHECK (
            (input_cost IS NULL OR input_cost >= 0)
            AND (output_cost IS NULL OR output_cost >= 0)
            AND (total_cost IS NULL OR total_cost >= 0)
        ),

    CONSTRAINT ck_ai_usage_latency
        CHECK (latency_ms IS NULL OR latency_ms >= 0)
);
```

索引：

```
CREATE INDEX idx_ai_usage_org_created
    ON ai_usage_records(organization_id, created_at DESC);

CREATE INDEX idx_ai_usage_task
    ON ai_usage_records(organization_id, task_id);

CREATE INDEX idx_ai_usage_attempt
    ON ai_usage_records(organization_id, attempt_id);

CREATE INDEX idx_ai_usage_model
    ON ai_usage_records(model_config_id, created_at DESC);

CREATE INDEX idx_ai_usage_provider
    ON ai_usage_records(provider_id, created_at DESC);
```

#### 字段说明

| 字段 | 说明 |
| --- | --- |
| `input_tokens` | 输入 Token |
| `output_tokens` | 输出 Token |
| `total_tokens` | 总 Token |
| `cached_input_tokens` | 缓存输入 Token |
| `reasoning_tokens` | 推理 Token |
| `input_cost` | 输入费用 |
| `output_cost` | 输出费用 |
| `total_cost` | 本次调用费用 |
| `currency` | 费用币种 |
| `latency_ms` | 调用耗时 |
| `request_id` | Provider 返回的请求标识 |
| `usage_source` | 用量数据来源 |

#### 费用计算原则

例如：

```
输入 Token：10000
输出 Token：2000

输入单价：$0.50 / 1M Token
输出单价：$2.00 / 1M Token
```

费用：

```
输入费用 = 10000 / 1000000 × 0.50
输出费用 = 2000 / 1000000 × 2.00

总费用 = 输入费用 + 输出费用
```

实际成本以 Provider 返回的用量信息和当时适用的价格为准。

如果 Provider 没有返回 Token 数量，可以使用 `usage_source = 'estimated'` 标记估算数据，不能伪装成 Provider 实际返回值。

#### 数据统计原则

*   每次模型调用一条记录。
*   一次 Attempt 可以有多条 Usage。
*   一次 Task 可以有多个 Attempt。
*   Task 的累计费用通过关联 Usage 汇总。
*   不要只在 Task 主表保存累计费用作为唯一依据。

---

## 四、跨组织关系约束补充

本批次中所有组织级任务必须包含 `organization_id`。

例如：

```
ai_tasks
    ├── organization_id
    └── id

ai_task_attempts
    ├── organization_id
    └── task_id
```

通过：

```
FOREIGN KEY (organization_id, task_id)
REFERENCES ai_tasks(organization_id, id)
```

防止 Attempt 指向其他组织的 Task。

同样，Usage 必须通过组织 ID 与 Task 和 Attempt 建立关系。

### 需要进一步加强的关系

当前 DDL 中：

*   Attempt 的 `provider_id`、`model_config_id` 使用单列外键。
*   Usage 的 Provider、Model 使用单列外键。

正式实施时应进一步将这些关系改为复合外键，确保：

1.  Attempt 所属模型与 Task 选定的模型一致。
2.  Attempt 所属 Provider 与模型所属 Provider 一致。
3.  Usage 所属模型与 Attempt 实际使用的模型一致。
4.  Usage 的组织归属与 Task、Attempt 一致。

由于平台级配置的 `organization_id` 允许 NULL，复合外键设计需要使用明确的作用域建模，不能简单依赖普通 NULL 比较。

建议在正式 DDL 阶段增加明确的 Provider Scope 字段或单独的配置解析层，避免平台配置和组织配置混用。

---

## 五、AI Task 生命周期

### 正常执行

```
pending
   │
   ▼
queued
   │
   ▼
running
   │
   ▼
succeeded
```

### 执行失败与重试

```
pending
   │
   ▼
queued
   │
   ▼
running
   │
   ▼
failed
   │
   ├── 尚有重试次数
   │       │
   │       ▼
   │     queued
   │       │
   │       ▼
   │     新建 Attempt
   │
   └── 已达到最大次数
           │
           ▼
        最终失败
```

需要区分：

*   Attempt 失败：某一次执行失败。
*   Task 失败：整个任务已经无法继续执行。

如果还有重试机会，Task 可以继续处于 `queued` 状态。

### 取消流程

```
running
   │
   ▼
收到取消请求
   │
   ▼
cancel_requested_at 写入时间
   │
   ▼
Worker 检查取消信号
   │
   ▼
canceled
```

取消不能只在前端隐藏任务。

Worker 必须实际检查取消状态。

对于已经发送给外部 Provider 的模型请求，无法保证立即终止，应允许记录请求结束结果，并在业务层正确处理取消状态。

---

## 六、Celery Worker 执行建议

第一版推荐：

```
React
  │
  ▼
FastAPI
  │
  ├── 创建 AI Task
  │
  ├── 写入数据库
  │
  └── 投递 Celery 消息
          │
          ▼
       Redis
          │
          ▼
      Celery Worker
          │
          ├── 创建 Attempt
          ├── 调用 AI Provider
          ├── 保存 Usage
          ├── 写入 Event
          ├── 更新 Task 状态
          └── 保存最终结果
```

### 关键可靠性要求

不能只依赖：

```
写入 PostgreSQL
    ↓
投递 Redis
```

因为数据库提交成功后，Redis 投递可能失败。

建议后续增加 Transactional Outbox 机制：

1.  创建 Task 时，同一数据库事务写入待投递消息。
2.  独立调度进程读取待投递消息。
3.  成功投递到 Celery 后标记已发送。
4.  失败时继续重试。
5.  Worker 通过 Task ID 和幂等机制防止重复执行。

Outbox 表暂不计入本次 6 张核心业务表，可以作为基础设施扩展表纳入正式 DDL 版本。

### Worker 恢复

还需要设计：

*   Worker 心跳或任务租约。
*   长时间无心跳的 Attempt 检测。
*   超时任务恢复。
*   任务最大执行时间。
*   重试间隔与退避策略。
*   重复消息处理。
*   Worker 崩溃后的任务重新调度。

Redis 消息不应作为唯一的任务状态依据。

---

## 七、与前后模块的关系

### 关联需求分析

`ai_tasks.requirement_analysis_job_id` 通过复合外键关联 `requirement_analysis_jobs(organization_id, id)`，实现一个 Job 关联多个 AI Task。

`requirement_analyses.job_id` 在 0002 中已关联 Job 的最终分析结果；不再使用 `requirement_analyses.ai_task_id`，避免将多阶段 Job 错误绑定到单个 Task。

### 关联 Prompt

后续 Prompt 模块提供：

*   `ai_prompt_templates`
*   `ai_prompt_versions`
*   `ai_prompt_variables`
*   `ai_prompt_execution_snapshots`

AI Task 与 Prompt Snapshot 的具体关系将在 Prompt 领域中明确。

普通技术重试沿用原有 Prompt 版本、规范化输入和有效执行参数；每个新 Attempt 在同一事务中创建一条独立 Prompt Execution Snapshot 行，复制首次 Attempt 的不可变执行上下文，并通过 `source_snapshot_id` 指向首次 Attempt 的根快照。多个 Attempt 不共享同一快照行。

### 关联测试点生成

通过：

`test_point_batch_tasks`

将一个测试点生成批次关联多个 AI Task。

### 关联测试用例生成

通过：

`test_case_generation_batch_tasks`

将一个测试用例生成批次关联多个 AI Task。

---

## 八、迁移执行顺序

建议 Alembic 执行顺序：

1.  创建 `ai_providers`。
2.  创建 `ai_model_configs`。
3.  创建 `ai_tasks`。
4.  创建 `ai_task_attempts`。
5.  创建 `ai_task_events`。
6.  创建 `ai_usage_records`。
7.  创建索引、唯一约束和检查约束。
8.  补充与 `requirement_analyses` 的关联外键。
9.  写入平台级基础 Provider 和权限受控的初始化配置（如需要）。

由于 Prompt 模块尚未创建，Prompt 关联外键留到后续迁移。

---

## 九、迁移验收清单

### Provider

- [ ] 支持平台级 Provider。
- [ ] 支持组织级 Provider。
- [ ] 同一作用域 Provider 编码唯一。
- [ ] 同一作用域最多一个默认 Provider。
- [ ] API Key 不以明文存储。
- [ ] 禁用 Provider 后不能创建新执行任务。

### Model Config

- [ ] 一个 Provider 可以拥有多个模型。
- [ ] 模型编码在同一 Provider 作用域下唯一。
- [ ] 模型价格支持精确小数。
- [ ] 模型配置不能跨作用域关联 Provider。
- [ ] 禁用模型不能被新任务选用。

### AI Task

- [ ] 支持全部任务状态。
- [ ] 同一组织的幂等键唯一。
- [ ] 不同组织可以使用相同幂等键。
- [ ] 一个业务批次可以关联多个 AI Task。
- [ ] Task 输入快照创建后可追溯。
- [ ] Task 取消状态可以持久化。

### Attempt

- [ ] 一个 Task 可以创建多个 Attempt。
- [ ] 同一个 Task 的 Attempt 编号不能重复。
- [ ] 普通重试不创建新的 Task。
- [ ] 每次 Attempt 保存实际模型和 Provider。
- [ ] 失败记录不被后续成功记录覆盖。

### Event

- [ ] 一个 Task 可以有多个事件。
- [ ] 同一 Task 的事件序号唯一。
- [ ] 事件记录可以按序查询。
- [ ] SSE 断线后可以继续读取历史事件。

### Usage

- [ ] 每次模型调用单独记录。
- [ ] Usage 必须关联正确的 Attempt。
- [ ] 支持多个模型调用。
- [ ] Token 统计不丢失。
- [ ] 支持多币种费用记录。
- [ ] 估算 Token 与实际 Token 有明确区分。

### 可靠性

- [ ] 数据库写入成功但 Redis 投递失败时可以恢复。
- [ ] Worker 崩溃后任务可以检测和恢复。
- [ ] 重复消息不会导致重复业务结果。
- [ ] 任务超时有明确处理机制。
- [ ] AI API Key 不会进入普通日志。

---

## 十、本阶段交付结论

完成 `0003_ai_platform_tasks` 后，GameTest-AI V2.0 具备统一 AI 基础设施：

*   多 Provider 管理。
*   多模型配置。
*   组织级 AI 配置。
*   统一 AI Task 生命周期。
*   多 Attempt 技术重试。
*   持久化任务事件。
*   SSE 进度追踪基础。
*   Token 与费用统计。
*   Worker 执行与恢复基础。

本阶段不实现具体业务 Prompt，也不实现测试点和测试用例的 AI 生成逻辑。

它只负责提供统一、可追踪、可恢复的 AI 执行能力。

#### User 历史操作者外键保留规则（AUTH-06）

ai_providers.created_by、ai_providers.updated_by、ai_tasks.requested_by 均为历史操作者关联，统一采用 ON DELETE RESTRICT。User 逻辑删除后保留原 User UUID；只有相关历史记录达到各自合法清理条件并完成清理后，才可评估 User 最终物理删除。本规则不改变字段当前 NULL 属性，也不在本次擅自重命名 requested_by / created_by / updated_by。


## 用户主动重新生成的来源关系（与 0004 协同）

`ai_tasks` 主表继续只表达 AI Task 生命周期及需求分析 Job 专用归属，不添加单值来源字段：测试点重新生成可能引用多个来源 Task、批次和历史版本，不能用单个 `source_task_id` 或 JSON 多态 ID 表达完整关系。

测试点主动重新生成来源由 0004 的 `ai_task_regeneration_sources` 逐条持久化，记录新 Task、新批次、来源 Task、来源批次及来源测试点历史版本。该关系表放在测试点领域，避免 0003 AI 平台迁移反向依赖 0004 测试点领域；0004 在依赖 0003 的 Task 与 Attempt 表后建立关系。

技术重试规则不变：同一 Task 新增 Attempt，不新增业务批次或来源关系。用户主动重新生成创建新业务批次和新 Task，并通过 0004 来源关系表建立来源链。


### MERGE-01 补充：Attempt 与 Prompt Snapshot 关联约束（设计决策）

- 权威关联方向为 `ai_prompt_execution_snapshots.attempt_id → ai_task_attempts.id`；不在 `ai_task_attempts` 增加 `prompt_snapshot_id` 或重复的 `prompt_version_id`。
- 为支持 0007 的复合外键，`ai_task_attempts` 增加候选键 `UNIQUE (organization_id, task_id, id)`。该键不改变 Attempt 编号唯一性，也不改变一个 Task 多个 Attempt 的基数。
- 每个 Prompt-managed Attempt 必须恰有一条 Snapshot；`UNIQUE (attempt_id)` 保证最多一条，Attempt 与快照的创建必须由服务在同一事务中保证至少一条。历史迁移记录若缺乏 Prompt 证据，不补造 Snapshot。
- 每个 Attempt 仍可有多条 Usage；Snapshot 的一对一归属不得扩展为 Usage 唯一约束。

## MERGE-02 可执行触发器规范：Provider / Model 作用域一致性

**优先级说明：** 本节及后续 MERGE-02 规则统一替代第四章“建议将 Provider/Model 关系进一步改为复合外键”的早期建议。由于 Provider/Model 的 organization_id 可为 NULL 表示平台资源，最终采用单列 ID FK + NULL-safe 作用域触发器；Task/Attempt/Usage 与 Task 的组织/项目/Attempt 关系仍必须使用可表达的复合 FK。

以下触发器为平台 NULL 与组织作用域共存时的数据库强制约束。它们与上方单列 ID 外键配套：单列 FK 保证引用目标存在，触发器负责 NULL-safe 作用域比较。不得保留会错误拒绝平台配置的 `(provider_id,organization_id)` / `(model_config_id,organization_id)` 普通复合 FK 作为唯一约束。

```sql
CREATE OR REPLACE FUNCTION enforce_ai_model_provider_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_provider_org UUID;
BEGIN
    SELECT organization_id INTO v_provider_org
      FROM ai_providers
     WHERE id = NEW.provider_id
     FOR SHARE;

    IF NOT FOUND OR v_provider_org IS DISTINCT FROM NEW.organization_id THEN
        RAISE EXCEPTION 'AI model and provider scope mismatch'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_ai_model_provider_scope
BEFORE INSERT OR UPDATE OF organization_id, provider_id
ON ai_model_configs
FOR EACH ROW EXECUTE FUNCTION enforce_ai_model_provider_scope();


CREATE OR REPLACE FUNCTION enforce_ai_task_ai_config_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_provider_org UUID;
    v_model_org UUID;
    v_model_provider UUID;
BEGIN
    IF NEW.provider_id IS NOT NULL THEN
        SELECT organization_id INTO v_provider_org
          FROM ai_providers WHERE id = NEW.provider_id FOR SHARE;
        IF NOT FOUND OR (v_provider_org IS NOT NULL AND v_provider_org <> NEW.organization_id) THEN
            RAISE EXCEPTION 'AI Task Provider is outside task organization'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF NEW.model_config_id IS NOT NULL THEN
        SELECT organization_id, provider_id
          INTO v_model_org, v_model_provider
          FROM ai_model_configs WHERE id = NEW.model_config_id FOR SHARE;
        IF NOT FOUND OR (v_model_org IS NOT NULL AND v_model_org <> NEW.organization_id) THEN
            RAISE EXCEPTION 'AI Task Model is outside task organization'
                USING ERRCODE = '23514';
        END IF;
        IF NEW.provider_id IS NOT NULL AND NEW.provider_id <> v_model_provider THEN
            RAISE EXCEPTION 'AI Task Provider does not own selected Model'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_ai_task_ai_config_scope
BEFORE INSERT OR UPDATE OF organization_id, provider_id, model_config_id
ON ai_tasks
FOR EACH ROW EXECUTE FUNCTION enforce_ai_task_ai_config_scope();


CREATE OR REPLACE FUNCTION enforce_ai_attempt_ai_config_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_task_provider UUID;
    v_task_model UUID;
    v_provider_org UUID;
    v_model_org UUID;
    v_model_provider UUID;
BEGIN
    SELECT provider_id, model_config_id
      INTO v_task_provider, v_task_model
      FROM ai_tasks
     WHERE organization_id = NEW.organization_id
       AND id = NEW.task_id
     FOR SHARE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'AI Attempt parent Task does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF NEW.provider_id IS NOT NULL THEN
        SELECT organization_id INTO v_provider_org
          FROM ai_providers WHERE id = NEW.provider_id FOR SHARE;
        IF NOT FOUND OR (v_provider_org IS NOT NULL AND v_provider_org <> NEW.organization_id) THEN
            RAISE EXCEPTION 'AI Attempt Provider is outside task organization'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF NEW.model_config_id IS NOT NULL THEN
        SELECT organization_id, provider_id
          INTO v_model_org, v_model_provider
          FROM ai_model_configs WHERE id = NEW.model_config_id FOR SHARE;
        IF NOT FOUND OR (v_model_org IS NOT NULL AND v_model_org <> NEW.organization_id) THEN
            RAISE EXCEPTION 'AI Attempt Model is outside task organization'
                USING ERRCODE = '23514';
        END IF;
        IF NEW.provider_id IS DISTINCT FROM v_model_provider THEN
            RAISE EXCEPTION 'AI Attempt Provider does not own selected Model'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF v_task_provider IS NOT NULL AND NEW.provider_id IS DISTINCT FROM v_task_provider THEN
        RAISE EXCEPTION 'AI Attempt Provider differs from Task pinned Provider'
            USING ERRCODE = '23514';
    END IF;
    IF v_task_model IS NOT NULL AND NEW.model_config_id IS DISTINCT FROM v_task_model THEN
        RAISE EXCEPTION 'AI Attempt Model differs from Task pinned Model'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_ai_attempt_ai_config_scope
BEFORE INSERT OR UPDATE OF organization_id, task_id, provider_id, model_config_id
ON ai_task_attempts
FOR EACH ROW EXECUTE FUNCTION enforce_ai_attempt_ai_config_scope();
```

**并发与可变性补充：** Provider/Model 的 organization_id 与 Model.provider_id 在被 Task/Attempt/Usage 引用后不得通过普通 UPDATE 改变作用域或 Provider 归属；相关配置需要迁移时采用新记录，不原位改变历史引用。Usage 的 provider_id/model_config_id 必须与所属 Attempt 实际值一致，使用 BEFORE INSERT 触发器或等价约束触发器验证。

## MERGE-02 补充：AI 执行链租户约束

- Provider/Model 的 organization_id：NULL 表示平台级；非 NULL 表示组织级。Model 必须与 Provider 的 organization_id NULL-safe 相等，且 provider_id 必须指向该 Provider。
- 对 Provider/Model 的可空作用域引用采用单列 ID FK 保证存在，再由数据库触发器用 `IS NOT DISTINCT FROM` 比较作用域；禁止依赖默认 MATCH SIMPLE 复合 FK。组织 Task 可使用平台配置或同组织配置；Task 创建时固定配置。
- ai_tasks 的 project/job 复合 FK 保留。Task 的 Provider/Model 引用改为单列 FK + 作用域/Provider 一致性触发器；Attempt 的实际 Provider/Model 也采用同样方式，并验证与 Task 已固定配置一致。
- 保留 ai_task_attempts 候选键 `UNIQUE(organization_id,task_id,id)`。
- ai_task_events 新增 `(organization_id,task_id,attempt_id)` → ai_task_attempts 同三列复合 FK；attempt_id NULL 表示 Task 级事件。
- ai_usage_records 将 Attempt 关系改为 `(organization_id,task_id,attempt_id)` 复合 FK，禁止 Task A 的 Usage 指向 Task B 的 Attempt。attempt_id 不得 UNIQUE。Usage 的 Provider/Model 必须与该 Attempt 实际调用一致。
- 执行历史引用统一 RESTRICT。可选 Attempt 引用须用 CHECK 保证整组可空，不允许部分列组合。


### MERGE-02 SQL 约束补充：Usage 与 Attempt 实际调用配置一致

```sql
CREATE OR REPLACE FUNCTION enforce_ai_usage_attempt_context()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_provider UUID;
    v_model UUID;
BEGIN
    SELECT provider_id, model_config_id
      INTO v_provider, v_model
      FROM ai_task_attempts
     WHERE organization_id = NEW.organization_id
       AND task_id = NEW.task_id
       AND id = NEW.attempt_id
     FOR SHARE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Usage Attempt does not belong to the referenced Task'
            USING ERRCODE = '23503';
    END IF;

    IF NEW.provider_id IS DISTINCT FROM v_provider
       OR NEW.model_config_id IS DISTINCT FROM v_model THEN
        RAISE EXCEPTION 'Usage Provider/Model differs from its Attempt'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_ai_usage_attempt_context
BEFORE INSERT OR UPDATE OF organization_id, task_id, attempt_id, provider_id, model_config_id
ON ai_usage_records
FOR EACH ROW EXECUTE FUNCTION enforce_ai_usage_attempt_context();
```

此触发器与 (organization_id,task_id,attempt_id) 复合 FK 共同工作；复合 FK 防止 Task/Attempt 串接，触发器保证 Provider/Model 与该 Attempt 实际调用一致。


### MERGE-02 并发保护：Provider / Model 作用域不可原位迁移

Provider.organization_id 在存在 Model、Task 或 Attempt 引用时不得原位变更；Model.organization_id/provider_id 在存在 Task、Attempt 或 Usage 引用时不得原位变更。通过 BEFORE UPDATE 触发器拒绝这些更新；迁移作用域时创建新配置并显式迁移后续任务，不改写历史引用。子表插入触发器对父配置使用 FOR SHARE 锁，避免与作用域更新并发穿透。