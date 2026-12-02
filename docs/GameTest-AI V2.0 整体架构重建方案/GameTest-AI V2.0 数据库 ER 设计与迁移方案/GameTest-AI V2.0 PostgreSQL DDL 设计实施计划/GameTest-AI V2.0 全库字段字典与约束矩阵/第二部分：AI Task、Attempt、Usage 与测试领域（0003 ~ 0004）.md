# 第二部分：AI Task、Attempt、Usage 与测试点领域（0003～0004）
## 第二部分：AI Task、Attempt、Usage 与测试点领域（0003～0004）

**文档状态：字段级核对稿**  
**适用版本：V2.0**  
**涉及迁移：0003\_ai\_platform\_tasks、0004\_test\_point\_domain**  
**涉及数据表：17 张（0003 为 6 张，0004 为 11 张）**

---

# 一、设计目标

本部分定义 AI 平台和测试点领域的字段级结构，重点解决：

1.  AI Provider 与模型配置管理。
2.  AI Task 的统一调度和执行管理。
3.  技术重试与业务重新生成的区别。
4.  Attempt 执行历史和事件追踪。
5.  一次模型调用对应一条 Usage 记录。
6.  一个业务批次可以关联多个 AI Task。
7.  测试点主体与历史版本分离。
8.  一个测试点历史版本可以有多个需求分析来源。
9.  测试点批次与 AI Task 之间的明确关系。
10.  多租户条件下的平台级和组织级 Provider 隔离。

本部分继续沿用 UUID 主键、TIMESTAMPTZ 时间字段、组织级数据隔离和历史记录不可覆盖等统一规范。

# 二、核心业务关系

## 2.1 AI 执行层级

必须区分以下四个层级：

| 层级 | 实体 | 职责 |
| --- | --- | --- |
| 业务层 | 业务批次 | 表示一次业务操作或生成流程 |
| 任务层 | AI Task | 表示一个可独立调度的 AI 业务任务 |
| 执行层 | Attempt | 表示 AI Task 的一次执行尝试 |
| 调用层 | Usage | 表示一次真实模型 API 调用及其消耗 |

关系：

*   一个业务批次可以关联多个 AI Task。
*   一个 AI Task 可以有多个 Attempt。
*   一个 Attempt 可以产生多条 AI Usage。
*   一个 Attempt 可以产生多个事件。
*   技术重试创建新的 Attempt，不创建新的 AI Task。
*   用户主动重新生成属于新的业务执行，不能简单当成技术重试。

## 2.2 测试点层级

| 层级 | 实体 | 职责 |
| --- | --- | --- |
| 批次层 | test\_point\_batches | 表示测试点业务批次 |
| 主体层 | test\_points | 表示测试点稳定身份 |
| 版本层 | test\_point\_histories | 表示测试点不可覆盖的历史内容 |
| 来源层 | test\_point\_sources | 记录历史版本的需求分析来源 |
| 执行关联层 | test\_point\_batch\_tasks | 将批次与多个 AI Task 关联 |

一个测试点可以有多个历史版本。

一个历史版本可以关联多个需求分析来源。

一个测试点批次可以关联多个 AI Task。

# 三、0003：AI Platform 与 Task 领域

## 3.1 ai\_providers

**用途：** 管理 AI 模型服务提供商。

支持平台级默认 Provider 和组织级自定义 Provider。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NULL | NULL | NULL 表示平台级 |
| code | VARCHAR(80) | NOT NULL | 无 | Provider 唯一代码 |
| name | VARCHAR(150) | NOT NULL | 无 | Provider 显示名称 |
| provider\_type | VARCHAR(50) | NOT NULL | 无 | Provider 类型 |
| base\_url | TEXT | NULL | NULL | API 服务地址 |
| api\_key\_encrypted | TEXT | NULL | NULL | 加密后的 API Key |
| secret\_reference | VARCHAR(255) | NULL | NULL | 外部 Secret 引用 |
| is\_enabled | BOOLEAN | NOT NULL | TRUE | 是否启用 |
| config\_json | JSONB | NULL | NULL | Provider 扩展配置 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 更新时间 |
| deleted\_at | TIMESTAMPTZ | NULL | NULL | 软删除时间 |

**约束矩阵**

*   PK：`id`
*   FK：`organization_id → organizations.id`，允许 NULL。
*   UNIQUE：平台级与组织级 Provider 分别建立唯一性规则。
*   INDEX：`organization_id`、`provider_type`、`is_enabled`。
*   租户作用域：平台级或组织级。
*   敏感字段：`api_key_encrypted`、`secret_reference`。
*   迁移来源：旧 AI Provider 配置或代码中的服务配置，具体来源待核验。

**重要设计要求**

1.  平台级 Provider 可以供多个组织使用，但组织级配置不能被其他组织访问。
2.  组织级 Provider 只能由所属组织授权成员管理。
3.  API Key 不允许明文存储。
4.  外部 Secret 管理优先于直接存储密钥。
5.  禁用 Provider 不应删除已有 Task 和 Usage 历史。
6.  不允许普通用户读取解密后的 API Key。

**唯一约束建议**

*   平台级 Provider：`organization_id IS NULL` 时，`code` 唯一。
*   组织级 Provider：`(organization_id, code)` 唯一。

需要采用部分唯一索引或等效机制，不能依赖普通可空字段 UNIQUE 来实现平台级唯一性。

## 3.2 ai\_model\_configs

**用途：** 管理 Provider 下的具体模型配置。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NULL | NULL | NULL 表示平台级 |
| provider\_id | UUID | NOT NULL | 无 | 所属 Provider |
| model\_code | VARCHAR(150) | NOT NULL | 无 | 模型调用标识 |
| display\_name | VARCHAR(150) | NOT NULL | 无 | 模型展示名称 |
| model\_type | VARCHAR(50) | NOT NULL | 无 | 模型类别 |
| context\_window | INTEGER | NULL | NULL | 上下文窗口 |
| max\_output\_tokens | INTEGER | NULL | NULL | 最大输出 Token |
| input\_price\_per\_million | NUMERIC(18,8) | NULL | NULL | 每百万输入 Token 单价 |
| output\_price\_per\_million | NUMERIC(18,8) | NULL | NULL | 每百万输出 Token 单价 |
| currency | VARCHAR(10) | NOT NULL | 待确认 | 价格币种 |
| capabilities\_json | JSONB | NULL | NULL | 模型能力描述 |
| is\_enabled | BOOLEAN | NOT NULL | TRUE | 是否启用 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 更新时间 |

**约束矩阵**

*   PK：`id`
*   FK：`provider_id → ai_providers.id`
*   UNIQUE：`(provider_id, model_code)`，具体是否包含组织作用域需进一步核对。
*   INDEX：`organization_id`、`provider_id`、`model_type`、`is_enabled`。
*   租户作用域：平台级或组织级，必须与 Provider 作用域一致。
*   敏感字段：一般不直接保存 Secret。
*   迁移来源：旧模型配置和代码中的模型列表，待核验。

**重要设计要求**

1.  模型配置必须属于一个 Provider。
2.  模型不能脱离 Provider 独立配置。
3.  组织级模型配置必须属于同一组织的 Provider。
4.  价格必须保存为 NUMERIC，不使用浮点数。
5.  价格变化不得覆盖历史 Usage 中已经记录的费用。
6.  模型被禁用后，历史 Task 和 Usage 仍然可以查询。

**待确认事项**

是否允许组织覆盖平台模型的价格、上下文窗口和能力配置。

建议组织覆盖配置与平台默认模型区分清楚，避免同一个模型出现无法解释的配置来源。

## 3.3 ai\_tasks

**用途：** 保存统一 AI 任务主体。

它是 AI 执行链路的核心实体，业务批次与 AI Task 之间不直接绑定成一对一。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| requirement\_analysis\_job\_id | UUID | NULL | NULL | 需求分析 Task 所属 Job；Job 可关联多个 Task |
| project\_id | UUID | NULL | NULL | 所属项目 |
| task\_type | VARCHAR(80) | NOT NULL | 无 | AI 任务类型 |
| status | VARCHAR(30) | NOT NULL | 待确认 | 任务状态 |
| priority | SMALLINT | NOT NULL | 0 | 调度优先级 |
| provider\_id | UUID | NULL | NULL | 选定 Provider |
| model\_config\_id | UUID | NULL | NULL | 选定模型 |
| input\_snapshot | JSONB | NOT NULL | 无 | 输入快照 |
| input\_hash | VARCHAR(128) | NOT NULL | 无 | 输入摘要 |
| idempotency\_key | VARCHAR(255) | NULL | NULL | 幂等键 |
| requested\_by\_user\_id | UUID | NULL | NULL | 发起用户 |
| max\_attempts | SMALLINT | NOT NULL | 待确认 | 最大执行次数 |
| attempt\_count | SMALLINT | NOT NULL | 0 | 已创建 Attempt 数 |
| current\_attempt\_id | UUID | NULL | NULL | 当前 Attempt |
| started\_at | TIMESTAMPTZ | NULL | NULL | 开始时间 |
| completed\_at | TIMESTAMPTZ | NULL | NULL | 完成时间 |
| failed\_at | TIMESTAMPTZ | NULL | NULL | 失败时间 |
| error\_code | VARCHAR(100) | NULL | NULL | 最终错误代码 |
| error\_message | TEXT | NULL | NULL | 最终错误信息 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 更新时间 |

**约束矩阵**

*   PK：`id`
*   FK：`organization_id → organizations.id`
*   FK：`(organization_id, project_id) → projects(organization_id, id)`。
*   FK：`(organization_id, project_id, requirement_analysis_job_id) → requirement_analysis_jobs(organization_id, project_id, id)`，确保 Task 与 Job 属于同一组织、同一项目；一个 Job 可关联多个 Task，一个 Task 最多归属一个 Job。
*   CHECK：`task_type = 'requirement_analysis'` 时 `project_id` 和 `requirement_analysis_job_id` 必须非空；其他 Task 类型 `requirement_analysis_job_id` 必须为空。
*   FK：`provider_id → ai_providers.id`，待租户作用域复合关系核对。
*   FK：`model_config_id → ai_model_configs.id`。
*   FK：`requested_by_user_id → users.id`
*   FK：`current_attempt_id → ai_task_attempts.id`，后续迁移补充并确保 Attempt 属于该 Task。
*   UNIQUE：`(organization_id, project_id, id)`，供项目范围复合外键引用。
*   UNIQUE：`idempotency_key` 的唯一性需要按组织和任务场景确定。
*   INDEX：`(organization_id, status)`、`(organization_id, project_id)`、`(organization_id, project_id, requirement_analysis_job_id)`（Job 非空时）、`task_type`、`priority`、`created_at`。
*   租户作用域：组织级。
*   敏感字段：`input_snapshot`、`error_message` 可能包含业务敏感信息。
*   迁移来源：旧 AI 任务执行记录及业务执行代码，待核验。

**重要设计要求**

1.  一个 AI Task 表示一个逻辑 AI 执行任务。
2.  需求分析 Task 必须通过 `requirement_analysis_job_id` 关联独立 Job；一个 Job 可以有多个 Task，且 Task 的 `project_id` 必须与 Job 项目一致。
3.  非需求分析 Task 的 `requirement_analysis_job_id` 必须为空。
4.  技术重试不创建新 Task。
5.  Task 输入应保留可追溯快照。
6.  Task 创建时需要明确任务类型。
7.  任务状态与业务批次状态分开。
8.  幂等键不能跨组织造成冲突。
9.  当前 Attempt 必须属于当前 Task。
10. 不能仅通过前端传入的 Task ID 访问其他组织的任务。
4.  Task 创建时需要明确任务类型。
5.  任务状态与业务批次状态分开。
6.  幂等键不能跨组织造成冲突。
7.  当前 Attempt 必须属于当前 Task。
8.  不能仅通过前端传入的 Task ID 访问其他组织的任务。

**关于输入快照**

快照必须能够还原本次任务实际使用的输入参数。

不应将 API Key、密码、认证 Token 等敏感信息写入快照。

大体积文件和二进制内容应保存文件引用，而不是直接写入 JSONB。

## 3.4 ai\_task\_attempts

**用途：** 保存每次 AI Task 的执行尝试。

一个 Task 可以有多个 Attempt。

每次技术重试创建新的 Attempt。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| task\_id | UUID | NOT NULL | 无 | 所属 AI Task |
| attempt\_number | SMALLINT | NOT NULL | 无 | 尝试序号 |
| status | VARCHAR(30) | NOT NULL | 待确认 | Attempt 状态 |
| provider\_id | UUID | NULL | NULL | 本次实际 Provider |
| model\_config\_id | UUID | NULL | NULL | 本次实际模型 |
| started\_at | TIMESTAMPTZ | NULL | NULL | 开始时间 |
| completed\_at | TIMESTAMPTZ | NULL | NULL | 完成时间 |
| duration\_ms | BIGINT | NULL | NULL | 执行耗时 |
| error\_code | VARCHAR(100) | NULL | NULL | 错误代码 |
| error\_message | TEXT | NULL | NULL | 错误信息 |
| result\_json | JSONB | NULL | NULL | 执行结果 |
| result\_text | TEXT | NULL | NULL | 可读结果 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |

**约束矩阵**

*   PK：`id`
*   FK：`task_id → ai_tasks.id`
*   UNIQUE：`(task_id, attempt_number)`
*   UNIQUE：`(organization_id, task_id, id)`，供 0007 Prompt Snapshot 复合外键引用
*   INDEX：`organization_id`、`task_id`、`status`、`created_at`
*   租户作用域：组织级。
*   敏感字段：`result_json`、`result_text`、`error_message`。
*   迁移来源：旧 AI 执行记录，若旧库没有尝试历史，不得补造 Attempt。

**重要设计要求**

1.  每次技术重试创建新的 Attempt。
2.  同一 Task 的 Attempt Number 必须递增且唯一。
3.  Attempt 必须引用所属 Task。
4.  一个 Attempt 可以有多次真实模型调用。
5.  一个 Attempt 的执行结果不得覆盖其他 Attempt 的历史结果。
6.  Attempt 的 Provider 和 Model 必须记录实际执行使用的配置。
7.  Prompt 版本及执行上下文只以 `ai_prompt_execution_snapshots` 为权威；Attempt 表不冗余保存 `prompt_version_id` 或 `prompt_snapshot_id`。一个 Prompt-managed Attempt 对应一条快照行，由快照的唯一 `attempt_id` 关联。

**待确认事项**

*   是否保留每次 Attempt 的完整模型原始响应。
*   是否只保存最终业务结果和错误信息。
*   大型响应是否转为对象存储引用。
*   Attempt 超时和取消状态的具体规则。

## 3.5 ai\_task\_events

**用途：** 保存 AI Task 执行事件，为任务时间线、状态追踪和 SSE 推送提供依据。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| task\_id | UUID | NOT NULL | 无 | 所属 Task |
| attempt\_id | UUID | NULL | NULL | 所属 Attempt |
| sequence\_number | BIGINT | NOT NULL | 无 | Task 内事件序号 |
| event\_type | VARCHAR(80) | NOT NULL | 无 | 事件类型 |
| event\_payload | JSONB | NULL | NULL | 事件数据 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 事件时间 |

**约束矩阵**

*   PK：`id`
*   FK：`task_id → ai_tasks.id`
*   FK：`attempt_id → ai_task_attempts.id`
*   UNIQUE：`(task_id, sequence_number)`
*   INDEX：`(task_id, sequence_number)`、`attempt_id`、`created_at`
*   租户作用域：组织级。
*   敏感字段：`event_payload`。
*   迁移来源：新事件追踪体系，旧库只有能够确认的执行事件才可迁移。

**重要设计要求**

1.  事件采用追加式写入。
2.  普通业务流程不得修改历史事件。
3.  每个 Task 的 sequence\_number 必须递增且唯一。
4.  同一个 Task 的事件必须有稳定顺序。
5.  SSE 客户端可使用最后接收的 sequence\_number 继续读取事件。
6.  事件数据不得包含 API Key、Token、密码等秘密。
7.  attempt\_id 非空时必须属于对应 task\_id。

**并发要求**

事件序号不能仅依靠应用层读取 MAX(sequence\_number) + 1。

需要采用事务锁、Task 内事件计数器或其他可靠并发分配方式。

## 3.6 ai\_usage\_records

**用途：** 记录真实模型调用的 Token 消耗、费用和执行情况。

一条 Usage 对应一次真实模型调用。

一个 Attempt 可以拥有多条 Usage。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| task\_id | UUID | NOT NULL | 无 | 所属 AI Task |
| attempt\_id | UUID | NOT NULL | 无 | 所属 Attempt |
| provider\_id | UUID | NULL | NULL | 实际 Provider |
| model\_config\_id | UUID | NULL | NULL | 实际模型配置 |
| model\_code\_snapshot | VARCHAR(150) | NOT NULL | 无 | 调用时模型代码快照 |
| input\_tokens | BIGINT | NOT NULL | 0 | 输入 Token |
| output\_tokens | BIGINT | NOT NULL | 0 | 输出 Token |
| total\_tokens | BIGINT | NOT NULL | 0 | 总 Token |
| cached\_input\_tokens | BIGINT | NULL | NULL | 缓存输入 Token |
| cost\_amount | NUMERIC(18,8) | NULL | NULL | 费用金额 |
| currency | VARCHAR(10) | NULL | NULL | 币种 |
| duration\_ms | BIGINT | NULL | NULL | 调用耗时 |
| request\_id | VARCHAR(255) | NULL | NULL | Provider 请求 ID |
| call\_status | VARCHAR(30) | NOT NULL | 无 | 调用结果状态 |
| error\_code | VARCHAR(100) | NULL | NULL | 错误代码 |
| usage\_metadata | JSONB | NULL | NULL | 额外计量信息 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 调用记录时间 |

**约束矩阵**

*   PK：`id`
*   FK：`task_id → ai_tasks.id`
*   FK：`attempt_id → ai_task_attempts.id`
*   FK：`provider_id → ai_providers.id`
*   FK：`model_config_id → ai_model_configs.id`
*   INDEX：`organization_id`、`task_id`、`attempt_id`、`created_at`、`model_code_snapshot`
*   租户作用域：组织级。
*   敏感字段：`usage_metadata` 需要防止保存请求秘密和业务正文。
*   迁移来源：旧 AI 使用量或模型调用记录；没有历史 Token 和费用的记录不得补造。

**重要设计要求**

1.  一次真实模型调用一条 Usage。
2.  一个 Attempt 可以有多条 Usage。
3.  不允许给 `attempt_id` 建立唯一约束。
4.  重试产生新的 Attempt，新的模型调用产生新的 Usage。
5.  Token 数量使用整数。
6.  费用使用 NUMERIC。
7.  费用必须保留币种。
8.  模型价格发生变化时，历史 Usage 的费用不能重新计算覆盖。
9.  模型配置被删除或禁用后，历史 Usage 仍然可追踪。

**待确认事项**

*   是否保存模型原始计费明细。
*   是否需要区分 Provider 返回 Token 与本地估算 Token。
*   是否需要保存每次调用的价格快照。
*   Provider 没有返回 Usage 时，是否允许通过本地估算记录估算值。

# 四、0004：测试点领域

## 4.1 test\_point\_batches

**用途：** 保存测试点生成业务批次。

业务批次代表用户发起的一次测试点业务操作，不等同于某个 AI Task。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| project\_id | UUID | NOT NULL | 无 | 所属项目 |
| name | VARCHAR(200) | NULL | NULL | 批次名称 |
| status | VARCHAR(30) | NOT NULL | pending | pending / queued / running / partially_completed / completed / failed / canceled / obsolete；obsolete 为仅可追溯的历史状态 |
| requested\_by\_user\_id | UUID | NULL | NULL | 发起用户 |
| total\_count | INTEGER | NOT NULL | 0 | 总数 |
| completed\_count | INTEGER | NOT NULL | 0 | 完成数 |
| failed\_count | INTEGER | NOT NULL | 0 | 失败数 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 更新时间 |
| completed\_at | TIMESTAMPTZ | NULL | NULL | 批次完成时间 |

**约束矩阵**

*   PK：`id`
*   FK：`organization_id → organizations.id`
*   FK：`project_id → projects.id`
*   FK：`requested_by_user_id → users.id`
*   INDEX：`(organization_id, project_id)`、`status`、`created_at`
*   租户作用域：组织级。
*   敏感字段：无直接敏感凭据。
*   迁移来源：旧测试点生成批次数据，字段映射待核验。

**重要设计要求**

*   业务批次状态不能直接等于某个 AI Task 的状态。
*   一个批次可以有多个 AI Task。
*   计数属于冗余汇总数据，需要通过事务或可靠任务更新机制维护。
*   批次完成状态必须根据关联业务执行情况计算，而不是任意写入。
*   `obsolete` 必须保留为独立批次状态，不得映射为 archived、failed 或 canceled。
*   `obsolete` 批次允许历史查看和追溯，但禁止作为任何新建任务的输入来源；后端业务服务必须在任务创建时校验并拒绝，返回 `SOURCE_BATCH_OBSOLETE`。
*   `obsolete` 为终态，不得通过普通状态更新恢复为可用来源。

## 4.2 test\_points

**用途：** 保存测试点主体身份。

该表只代表测试点的稳定身份，内容变化应写入 test\_point\_histories。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| project\_id | UUID | NOT NULL | 无 | 所属项目 |
| current\_history\_id | UUID | NULL | NULL | 当前历史版本 |
| status | VARCHAR(30) | NOT NULL | 待确认 | 测试点状态 |
| created\_by\_user\_id | UUID | NULL | NULL | 创建用户 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 更新时间 |
| deleted\_at | TIMESTAMPTZ | NULL | NULL | 软删除时间 |

**约束矩阵**

*   PK：`id`
*   FK：`organization_id → organizations.id`
*   FK：`project_id → projects.id`，采用复合外键确保组织一致。
*   FK：`current_history_id → test_point_histories.id`，需要复合外键保证属于当前测试点。
*   FK：`created_by_user_id → users.id`
*   INDEX：`(organization_id, project_id)`、`status`、`created_at`
*   租户作用域：组织级。
*   敏感字段：测试点内容不直接存储在主体表中。
*   迁移来源：旧测试点主体记录及其历史记录，待核验。

**重要设计要求**

1.  测试点主体 ID 稳定。
2.  测试点内容由历史版本表保存。
3.  current\_history\_id 必须指向本测试点的某个历史版本。
4.  不允许指向其他测试点的历史版本。
5.  历史版本不能被覆盖。
6.  删除测试点不应直接删除所有来源和历史证据。

## 4.3 test\_point\_histories

**用途：** 保存测试点的每个历史版本。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| project\_id | UUID | NOT NULL | 无 | 所属项目 |
| test\_point\_id | UUID | NOT NULL | 无 | 所属测试点 |
| version\_number | INTEGER | NOT NULL | 无 | 版本号 |
| title | VARCHAR(255) | NOT NULL | 无 | 测试点标题 |
| description | TEXT | NULL | NULL | 测试点描述 |
| preconditions | TEXT | NULL | NULL | 前置条件 |
| expected\_result | TEXT | NULL | NULL | 预期结果 |
| priority | VARCHAR(30) | NULL | NULL | 优先级 |
| category | VARCHAR(100) | NULL | NULL | 分类 |
| content\_snapshot | JSONB | NULL | NULL | 扩展内容快照 |
| created\_by\_user\_id | UUID | NULL | NULL | 创建人 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |

**约束矩阵**

*   PK：`id`
*   FK：`test_point_id → test_points.id`，采用组织、项目、测试点复合外键。
*   UNIQUE：`(test_point_id, version_number)`
*   INDEX：`(organization_id, project_id)`、`test_point_id`、`created_at`
*   租户作用域：组织级。
*   敏感字段：测试点描述和快照可能包含内部业务信息。
*   迁移来源：旧测试点内容及可证明的历史版本。

**重要设计要求**

1.  每次修改测试点内容都创建新版本。
2.  不覆盖旧版本内容。
3.  版本号在同一个测试点范围内唯一。
4.  并发修改必须通过锁定 test\_points 主体记录分配版本号。
5.  `current_history_id` 更新与历史版本创建必须在同一事务内完成。
6.  如果旧库没有历史版本，只能迁移当前可确认版本。

**待确认事项**

*   测试点字段是否需要独立保存操作步骤。
*   是否需要增加测试数据、适用平台、环境要求等结构化字段。
*   `priority` 和 `category` 的最终枚举或字典管理方案。

## 4.4 test\_point\_sources

**用途：** 记录测试点历史版本与需求分析结果之间的来源关系。

这是多对多关系的专用关联表。

一个测试点历史版本可以关联多个需求分析来源。

一个需求分析结果也可以为多个测试点提供来源。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| project\_id | UUID | NOT NULL | 无 | 所属项目 |
| test\_point\_history\_id | UUID | NOT NULL | 无 | 测试点历史版本 |
| requirement\_analysis\_id | UUID | NOT NULL | 无 | 需求分析结果 |
| source\_type | VARCHAR(50) | NOT NULL | 待确认 | 来源关系类型 |
| source\_reference | VARCHAR(255) | NULL | NULL | 来源位置或标识 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |

**约束矩阵**

*   PK：`id`
*   FK：`test_point_history_id → test_point_histories.id`
*   FK：`requirement_analysis_id → requirement_analyses.id`
*   UNIQUE：`(test_point_history_id, requirement_analysis_id, source_type)`
*   INDEX：`requirement_analysis_id`、`test_point_history_id`、`(organization_id, project_id)`
*   租户作用域：组织级。
*   敏感字段：来源引用可能包含内部需求信息。
*   迁移来源：旧库测试点与需求分析的来源关系，具体映射待核验。

**重要设计要求**

1.  来源关系必须绑定测试点历史版本，而不是只绑定测试点主体。
2.  同一个历史版本允许多个来源。
3.  不同历史版本可以有不同来源。
4.  来源关系必须属于同一组织和项目。
5.  如果来源被移除，应保留是否需要历史记录的审计策略。

**复合外键要求**

建议确保：

*   `test_point_history_id` 与 organization\_id、project\_id 匹配。
*   `requirement_analysis_id` 与 organization\_id、project\_id 匹配。

因此需要在两个目标表建立对应的复合唯一键，供来源表引用。

## 4.5 test\_point\_batch\_tasks

**用途：** 关联测试点业务批次与 AI Task。

一个批次可以关联多个 AI Task。

一个 AI Task 是否允许被多个业务批次复用，需要进一步确认；当前建议采用一条关联记录对应一个业务执行归属。

| 字段 | PostgreSQL 类型 | NULL | 默认值 | 约束与说明 |
| --- | --- | --- | --- | --- |
| id | UUID | NOT NULL | UUID 生成 | PK |
| organization\_id | UUID | NOT NULL | 无 | 所属组织 |
| project\_id | UUID | NOT NULL | 无 | 所属项目 |
| batch\_id | UUID | NOT NULL | 无 | 测试点批次 |
| task\_id | UUID | NOT NULL | 无 | AI Task |
| relation\_type | VARCHAR(50) | NOT NULL | 待确认 | 任务用途 |
| status | VARCHAR(30) | NOT NULL | 待确认 | 关联业务状态 |
| created\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | NOT NULL | CURRENT\_TIMESTAMP | 更新时间 |

**约束矩阵**

*   PK：`id`
*   FK：`batch_id → test_point_batches.id`
*   FK：`task_id → ai_tasks.id`
*   UNIQUE：建议 `(batch_id, task_id)`
*   INDEX：`task_id`、`batch_id`、`(organization_id, project_id)`
*   租户作用域：组织级。
*   敏感字段：无直接敏感凭据。
*   迁移来源：旧测试点生成批次与执行记录之间的关系，待核验。

**重要设计要求**

1.  业务批次与 AI Task 使用专用关联表。
2.  不允许将 Task ID 直接当作 Batch ID。
3.  关联状态和 Task 状态分开维护。
4.  一个批次可以关联多个 Task。
5.  技术重试只增加 Attempt，不新增该关联记录。

# 五、跨表外键矩阵

| 来源表 | 字段 | 目标表 | 关系 | 关键要求 |
| --- | --- | --- | --- | --- |
| ai\_providers | organization\_id | organizations | 多对一，可空 | NULL 表示平台级 |
| ai\_model\_configs | provider\_id | ai\_providers | 多对一 | Provider 归属 |
| ai\_tasks | organization\_id | organizations | 多对一 | 任务组织 |
| ai\_tasks | project\_id | projects | 多对一，可空 | 项目归属 |
| ai\_tasks | provider\_id | ai\_providers | 多对一，可空 | 实际默认 Provider |
| ai\_tasks | model\_config\_id | ai\_model\_configs | 多对一，可空 | 模型配置 |
| ai\_tasks | requested\_by\_user\_id | users | 多对一，可空 | 发起人 |
| ai\_tasks | current\_attempt\_id | ai\_task\_attempts | 多对一，可空 | 当前执行 |
| ai\_task\_attempts | task\_id | ai\_tasks | 多对一 | 所属 Task |
| ai\_prompt\_execution\_snapshots | attempt\_id | ai\_task\_attempts | 一对一（Attempt 侧可选） | 每个 Prompt-managed Attempt 一条独立快照行；快照通过唯一 attempt_id 归属 Attempt |
| ai\_prompt\_execution\_snapshots | source\_snapshot\_id | ai\_prompt\_execution\_snapshots | 多对一，可空 | 重试快照直接指向同 Task 首次 Attempt 的根快照 |
| ai\_task\_events | task\_id | ai\_tasks | 多对一 | 事件所属 Task |
| ai\_task\_events | attempt\_id | ai\_task\_attempts | 多对一，可空 | 事件所属 Attempt |
| ai\_usage\_records | task\_id | ai\_tasks | 多对一 | 调用所属 Task |
| ai\_usage\_records | attempt\_id | ai\_task\_attempts | 多对一 | 调用所属 Attempt |
| ai\_usage\_records | provider\_id | ai\_providers | 多对一，可空 | 实际 Provider |
| ai\_usage\_records | model\_config\_id | ai\_model\_configs | 多对一，可空 | 实际模型 |
| test\_point\_batches | project\_id | projects | 多对一 | 项目归属 |
| test\_points | project\_id | projects | 多对一 | 项目归属 |
| test\_points | current\_history\_id | test\_point\_histories | 多对一，可空 | 当前版本 |
| test\_point\_histories | test\_point\_id | test\_points | 多对一 | 所属测试点 |
| test\_point\_sources | test\_point\_history\_id | test\_point\_histories | 多对一 | 具体历史版本 |
| test\_point\_sources | requirement\_analysis\_id | requirement\_analyses | 多对一 | 需求分析来源 |
| test\_point\_batch\_tasks | batch\_id | test\_point\_batches | 多对一 | 业务批次 |
| test\_point\_batch\_tasks | task\_id | ai\_tasks | 多对一 | AI Task |

# 六、复合外键与租户隔离

本领域有大量跨表关联，不能只依赖单列 ID 外键。

建议建立以下唯一键或候选键：

*   `ai_providers(organization_id, id)`
*   `ai_model_configs(organization_id, provider_id, id)`
*   `ai_tasks(organization_id, project_id, id)`
*   `ai_task_attempts(organization_id, task_id, id)`
*   `test_point_batches(organization_id, project_id, id)`
*   `test_points(organization_id, project_id, id)`
*   `test_point_histories(organization_id, project_id, test_point_id, id)`
*   `requirement_analyses(organization_id, project_id, id)`

需要特别注意平台级 Provider：

`organization_id IS NULL` 时，普通复合外键无法直接表达所有平台级和组织级访问规则。

应根据平台级与组织级 Provider 的引用方式选择：

*   部分唯一索引；
*   独立的 Provider 作用域字段；
*   服务层权限校验；
*   必要时使用独立的共享模型关系设计。

不能为了方便而让组织级 Task 任意引用其他组织的私有 Provider。

# 七、循环外键与迁移依赖

本领域至少存在以下循环依赖：

1.  `ai_tasks.current_attempt_id → ai_task_attempts.id`
2.  `ai_task_attempts.task_id → ai_tasks.id`
3.  `test_points.current_history_id → test_point_histories.id`
4.  `test_point_histories.test_point_id → test_points.id`

建议迁移过程：

1.  先创建不包含循环 FK 的主体表。
2.  创建对应历史表或 Attempt 表。
3.  再补充 current\_attempt\_id 和 current\_history\_id 的复合 FK。
4.  创建数据后验证引用关系。
5.  最后执行完整性检查。

不要通过取消外键来规避循环依赖。

# 八、状态字段职责边界

不同层级状态必须独立。

| 实体 | 状态代表什么 | 不应代表什么 |
| --- | --- | --- |
| AI Task | 逻辑 AI 任务整体状态 | 某次 Attempt 的状态 |
| Attempt | 某次技术执行状态 | 整个业务批次状态 |
| Usage | 一次模型调用结果 | AI Task 的整体状态 |
| Task Event | 执行过程中发生的事件 | 当前状态的唯一来源 |
| Test Point Batch | 测试点业务批次状态 | 单个 AI Task 状态 |
| Test Point | 测试点主体生命周期状态 | 测试点内容版本 |
| Test Point History | 某次测试点内容快照 | 测试点主体当前状态 |
| Batch Task Relation | 业务批次与 Task 的处理状态 | Task 的执行状态 |

状态枚举需要在 DDL 冻结前统一确定。

建议先形成状态转换表，再设计 CHECK 约束或受控状态字典。

# 九、索引基线

| 表 | 建议索引 |
| --- | --- |
| ai\_providers | organization\_id、provider\_type、is\_enabled；按作用域分别建立唯一索引 |
| ai\_model\_configs | provider\_id、model\_type、is\_enabled、(provider\_id, model\_code) |
| ai\_tasks | organization\_id + status、project\_id、task\_type、priority、created\_at |
| ai\_task\_attempts | task\_id + attempt\_number、organization\_id、status |
| ai\_task\_events | task\_id + sequence\_number、attempt\_id、created\_at |
| ai\_usage\_records | task\_id、attempt\_id、organization\_id、created\_at、model\_code\_snapshot |
| test\_point\_batches | organization\_id + project\_id、status、created\_at |
| test\_points | organization\_id + project\_id、status、created\_at |
| test\_point\_histories | test\_point\_id + version\_number、organization\_id + project\_id、created\_at |
| test\_point\_sources | test\_point\_history\_id、requirement\_analysis\_id、organization\_id + project\_id |
| test\_point\_batch\_tasks | batch\_id、task\_id、organization\_id + project\_id |

对于任务队列，建议重点评估：

*   `(status, priority, created_at)`；
*   组织范围内的待执行任务；
*   Attempt 的任务归属和执行时间；
*   事件表的顺序读取。

具体索引需要结合实际调度 SQL 和 EXPLAIN ANALYZE 核验。

# 十、并发与事务一致性要求

## 10.1 Attempt Number 分配

创建新 Attempt 时，必须避免并发请求得到相同 attempt\_number。

建议在事务中锁定 AI Task 记录，分配下一个序号并更新 attempt\_count。

## 10.2 Task 当前 Attempt

创建 Attempt 和更新 current\_attempt\_id 应在同一个事务中完成。

不能出现 current\_attempt\_id 指向不存在 Attempt 的情况。

## 10.3 测试点版本号

创建新测试点历史版本时：

1.  锁定 test\_points 主体记录。
2.  读取当前版本号。
3.  分配下一个版本号。
4.  插入 test\_point\_histories。
5.  更新 current\_history\_id。
6.  提交事务。

## 10.4 业务批次计数

批次的 total\_count、completed\_count、failed\_count 属于冗余汇总字段。

需要确保：

*   计数更新具有幂等性；
*   重复事件不会重复计数；
*   Task 重试不会被误算成新的业务批次；
*   失败和完成状态不会重复累计。

# 十一、迁移来源与数据转换要求

旧 SQLite 数据迁移必须区分：

*   业务批次；
*   AI Task；
*   技术执行记录；
*   模型调用记录；
*   测试点主体；
*   测试点历史版本；
*   需求分析来源。

旧库如果只有一次 AI 执行记录，不能凭空创建多条 Attempt。

旧库如果没有真实 Token 数据，不能将估算值伪装成 Provider 返回的 Usage。

旧库如果没有完整历史版本，不能把当前测试点内容伪装成多次历史修改。

迁移必须建立：

1.  旧记录 ID 到新 UUID 的映射。
2.  旧任务和业务批次的关联映射。
3.  测试点与需求分析来源映射。
4.  旧 AI 执行记录与新 Attempt 的映射。
5.  Token 和费用数据的来源可信度标记。

# 十二、当前核对状态

| 项目 | 状态 |
| --- | --- |
| AI Task 与 Attempt 分层 | 已确认设计基线 |
| 一个 Task 多个 Attempt | 已确认设计基线 |
| 一个 Attempt 多条 Usage | 已确认设计基线 |
| 一次模型调用一条 Usage | 已确认设计基线 |
| 业务批次与 AI Task 一对多 | 已确认 |
| 技术重试不创建新 Task | 已确认 |
| 测试点主体与历史版本分离 | 已确认设计基线 |
| 一个历史版本多个需求分析来源 | 已确认 |
| 测试点批次与 AI Task 专用关联表 | 已确认设计基线 |
| 平台级和组织级 Provider 唯一性 | 待核对 |
| AI Task 幂等键作用域 | 待确认 |
| Attempt 最大次数默认值 | 待确认 |
| AI Task 状态枚举 | 待冻结 |
| Usage 估算值标记 | 待确认 |
| Prompt Snapshot 关联方式 | 需与 0007 联合核对 |
| 测试点内容完整字段 | 待确认 |
| 测试点优先级和分类字典 | 待确认 |
| 复合外键和循环 FK | 待最终校验 |
| 旧库字段映射 | 待实际 Schema 盘点 |
| 最终 DDL | 尚未冻结 |

# 十三、进入下一部分前的验收标准

- [ ] 确认平台级与组织级 Provider 的可见性和唯一性。
- [ ] 确认模型配置是否允许组织覆盖平台默认配置。
- [ ] 确认 AI Task 幂等键的唯一性范围。
- [ ] 确认 AI Task、Attempt、Usage 的最终状态枚举。
- [ ] 确认 Attempt 最大重试次数及取消机制。
- [ ] 确认模型原始响应的存储策略。
- [ ] 确认 Usage 是否保存价格快照。
- [ ] 确认 Prompt Snapshot 与 Attempt 的关联和重试复用规则。
- [ ] 确认测试点结构化字段。
- [ ] 确认测试点历史版本并发分配策略。
- [ ] 确认测试点来源是否需要保留删除历史。
- [ ] 确认业务批次计数更新机制。
- [ ] 完成平台级 Provider 与组织级 Task 的复合关系核对。

# 十四、下一部分

下一部分进入：

**第三部分：测试用例领域字段字典与约束矩阵（0005）。**

涉及 9 张表：

1.  test\_case\_generation\_batches
2.  test\_case\_batch\_points
3.  test\_case\_generation\_batch\_tasks
4.  test\_case\_candidates
5.  test\_case\_versions
6.  test\_case\_validations
7.  test\_case\_review\_records
8.  test\_case\_manual\_reviews
9.  test\_case\_review\_confirmations

重点核对：

*   批次选点与测试点历史版本快照；
*   候选用例主体与不可覆盖版本；
*   current\_version\_id 的同候选复合外键；
*   Python 校验、AI Reviewer 和人工审核的版本绑定；
*   审核记录的追加式历史；
*   业务批次、AI Task、Attempt 和用例候选之间的关系；
*   旧库 8 张测试用例表到新结构的迁移映射。

**本阶段结论：** 0003～0004 的业务关系和字段级结构已经形成第一轮核对基线。AI 执行链路的四层模型和测试点多来源关系保持明确，但 Provider 作用域、Prompt 快照、状态枚举及部分字段仍需联合核验，尚未达到 DDL 冻结条件。

---

## 4.6 测试点版本审核记录字段（P1-03 / P1-04 / P1-05）

以下三张表属于 0004 测试点领域，全部绑定 test_point_histories；不与 0005 的测试用例审核表复用。

### test_point_review_records（AI Reviewer）

- 主键：id；组织/项目/测试点/历史版本作用域字段：organization_id、project_id、test_point_id、test_point_history_id。
- ai_task_id：关联触发本次审核的 AI Task，可为空；复合外键为 (organization_id, ai_task_id)。
- review_status：completed / failed / canceled。
- decision：approved / needs_changes / rejected；仅 completed 时必填，失败或取消时必须为空。
- summary：审核摘要；findings：结构化发现 JSONB。
- model_metadata、prompt_metadata：执行时模型和 Prompt 元数据快照。
- started_at、completed_at、created_at：执行和记录时间。
- 每次审核新增一行；不设置限制同一历史版本审核次数的唯一约束。
- 复合外键 (organization_id, project_id, test_point_id, test_point_history_id) 指向 test_point_histories 同一版本。

### test_point_manual_reviews（人工审核）

- 主键：id；organization_id、project_id、test_point_id、test_point_history_id 精确绑定审核版本。
- reviewer_user_id：执行审核的用户，外键指向 users.id。
- decision：approved / needs_changes / rejected。
- comment：审核意见；details：补充结构化信息 JSONB。
- reviewed_at、created_at：审核时间和记录创建时间。
- 每次人工审核新增一行，不覆盖既有记录；不设置限制同一版本审核次数的唯一约束。

### test_point_reviewer_confirmations（多人 Reviewer 确认）

- 主键：id；review_record_id 指向一条 test_point_review_records。
- confirmation_round_id：UUID，标识一次独立确认轮次。
- reviewer_user_id：本轮被指定的 Reviewer。
- confirmation_status：pending / approved / rejected；confirmed_at 在 pending 时为空，终态时必填。
- comment：Reviewer 意见；created_at：记录创建时间。
- 唯一约束 (organization_id, review_record_id, confirmation_round_id, reviewer_user_id)，确保同一 Reviewer 在同一轮只有一条记录。
- 一轮创建时须在同一事务中写入完整 Reviewer 集合；集合提交后固定。增删 Reviewer 必须新建轮次。

### 确认结果聚合

- 全部指定 Reviewer 均 approved：本轮 approved。
- 任意一人 rejected：本轮 rejected。
- 尚有 pending：本轮 pending。
- 空 Reviewer 集合不得视为通过。
- 历史轮次和每位 Reviewer 的结论均保留，不覆盖。


---

## 4.7 测试点历史版本 Python Validator 校验记录（P1-06）

test_point_validations 属于 0004 测试点领域，绑定具体 test_point_histories，不复用 0005 的 test_case_validations。

- id：校验执行尝试主键。
- organization_id、project_id、test_point_id、test_point_history_id：校验目标版本作用域；复合外键指向同一测试点历史版本。
- validation_group_id：一次校验请求及其自动重试链的分组 ID。
- attempt_number：该校验轮次内的执行尝试序号，从 1 递增。
- retry_of_validation_id：重试时指向同一 validation_group_id 的上一条尝试记录；首次执行为空。
- trigger_event_id：保存或重新校验事件的幂等键，组织内唯一。
- trigger_type：manual_update / manual_retry / system_retry。人工保存和手动重校验创建新轮次；系统重试追加同一轮次的下一次尝试。
- status：queued / running / passed / failed / canceled。
- validator_name、validator_version：执行器标识及版本。
- input_hash：本次校验输入的规范化哈希；input_snapshot 保存不可变输入快照，保证可复现。
- result：结构化校验结果 JSONB；error_message：本次尝试错误。
- triggered_by：触发用户；queued_at、started_at、completed_at、created_at：队列、执行及记录时间。
- 每次执行尝试独立新增一行；不覆盖失败尝试。重试通过 validation_group_id 聚合，attempt_number 递增，retry_of_validation_id 串联。
- 同一保存事件通过 UNIQUE (organization_id, trigger_event_id) 幂等；版本保存与 queued 记录必须同一事务提交。
- Worker 通过 SELECT FOR UPDATE SKIP LOCKED 领取 queued 记录；结果只写回记录绑定的历史版本。
- 最新校验轮次按 attempt_number=1 的首条记录 created_at DESC、id DESC 确定；轮次内最新尝试按 attempt_number DESC 确定。只有最新轮次最新尝试最终状态为 passed，才算校验通过；queued、running、failed、canceled 或无校验记录均不能视为通过。
- 自动重试次数上限与退避策略由服务配置管理；手动重新校验创建新 validation_group_id，不修改旧轮次。
- 无法证明历史校验记录属于具体测试点历史版本时，旧库执行空迁移；不得从 test_case_validations 复制数据。


---

## 4.8 测试点历史版本状态汇总（P1-07）

`test_point_version_statuses` 属于 0004 测试点领域，与 `test_point_histories` 一对一；不在历史版本表或主体表上存放状态字段。

- id：状态汇总记录主键。
- organization_id、project_id、test_point_id、test_point_history_id：版本作用域；复合外键绑定同一测试点历史版本。
- `UNIQUE (organization_id, test_point_history_id)`：同一组织内一个历史版本最多一条状态汇总；版本创建事务必须保证恰有一条。
- validation_status：`not_started / queued / running / passed / failed / canceled`，由该版本最新 Validator 轮次及尝试投影。
- ai_review_status：`not_started / approved / needs_changes / rejected / failed / canceled`，只反映最新 AI Reviewer 记录的执行结果与原始 decision。
- reviewer_confirmation_status：`not_started / not_required / pending / approved / rejected`，独立反映最新 AI Reviewer 记录的最新多人确认轮次；completed 审核无确认轮次表示 not_required；若策略要求确认，完整轮次必须与审核记录同事务创建；不得用确认结果覆盖 AI Reviewer 原始 decision。
- manual_review_status：`not_reviewed / approved / needs_changes / rejected`，由该版本最新人工审核记录投影。
- created_at、updated_at：状态行创建与最近一次投影更新时间。
- 状态表是明细事实的可重建投影；审核/校验明细表仍为事实来源。领域服务在写入明细的同一事务中锁定版本并重算状态；客户端不得直接修改状态。
- 新版本与状态行必须同事务创建；新版本不继承旧版本状态。主体当前展示状态通过 `current_history_id` 关联当前版本状态。
- 旧数据缺少可证明绑定具体版本的审核/校验证据时，分别初始化为 `validation_status='not_started'`、`ai_review_status='not_started'`、`reviewer_confirmation_status='not_started'`、`manual_review_status='not_reviewed'`，不得推断通过。

---
## 4.8 测试点版本发布门禁与项目审核策略（P1-08）

发布资格由后端即时派生，不新增业务表。项目 `projects` 保存 `require_ai_review`、`require_reviewer_confirmation`、`require_manual_review` 三个独立策略字段。三个字段必须全 NULL（未配置）或全非 NULL（已配置）；未配置时发布拒绝，部分配置由项目表 CHECK 拒绝。策略 FALSE 表示对应审核不参与资格判断，不改变原始状态或审核记录。

- Validator 永远必需，`validation_status='passed'`。
- AI Reviewer、多人确认、人工审核分别按项目策略决定是否必需；必需时对应状态必须为 `approved`。
- 多人确认仍通过 `test_point_review_records` 关联具体 AI Reviewer 审核记录；即使 AI Reviewer decision 不作为门禁条件，若多人确认必需，也必须建立审核记录和完整确认轮次作为确认载体。
- 所有资格判断绑定同一 `test_point_history_id`；策略未配置、状态行缺失、必需环节未通过或版本归属不匹配均拒绝。
- 发布资格不落入 `test_point_version_statuses`，不新增发布资格表；既有发布动作与业务定义保持不变。后端同事务锁定项目策略和目标版本状态并执行发布，审计写入现有审计日志。
- P0-05 的问题 `confirmed` 门禁仍是测试点生成前置条件，不在此处改变为发布状态。


## 测试点历史版本来源 AI Task 字段补充

| 字段 | 类型 | 必填 | 说明 / 约束 |
|---|---|---:|---|
| `source_batch_id` | UUID | 否 | 产生该历史版本的测试点业务批次 |
| `source_ai_task_id` | UUID | 否 | 实际产生该历史版本的 AI Task；V2 新建 AI 生成版本必须填写，与 source_batch_id 共同通过 test_point_batch_tasks 外键校验；人工编辑或无法证明来源的 legacy 版本可为空 |

约束：`source_ai_task_id` 非空时 `source_batch_id` 必须非空；二者共同关联 `test_point_batch_tasks(organization_id, project_id, batch_id, ai_task_id)`。主动重新生成来源表进一步要求来源历史版本上的 `source_ai_task_id` 与来源行中的 `source_ai_task_id` 完全一致。

## 用户主动重新生成来源追溯表（0004）

### `ai_task_regeneration_sources`

| 字段 | 类型 | 必填 | 说明 / 约束 |
|---|---|---:|---|
| `id` | UUID | 是 | 主键 |
| `organization_id` | UUID | 是 | 组织作用域 |
| `project_id` | UUID | 是 | 项目作用域；新旧批次及 Task 必须属于同一项目 |
| `new_batch_id` | UUID | 是 | 本次主动重新生成创建的新批次 |
| `new_ai_task_id` | UUID | 是 | 本次主动重新生成创建的新 Task |
| `source_batch_id` | UUID | 是 | 直接来源批次 |
| `source_ai_task_id` | UUID | 是 | 直接来源 Task |
| `source_test_point_history_id` | UUID | 是 | 本次实际使用的来源测试点历史版本 |
| `created_at` | TIMESTAMPTZ | 是 | 来源关系创建时间 |

唯一约束：`UNIQUE (organization_id, new_ai_task_id, source_test_point_history_id)`。所有新旧批次、Task、批次-Task 关联及来源历史版本均由复合外键校验组织、项目和实际归属；来源关系禁止级联删除。一个新 Task 可以有多条来源行。新 Task 至少一条来源行及来源链无环由服务层在事务中校验。

技术重试不创建该表记录；用户主动重新生成必须创建新批次、新 Task，并在同一事务中创建来源行。


### MERGE-01 补充：Attempt 不冗余保存 Prompt 指针

Prompt 版本及执行上下文的唯一权威来源为 `ai_prompt_execution_snapshots`。因此 `ai_task_attempts` 不增加 `prompt_snapshot_id`，也不重复保存 `prompt_version_id`；通过 Snapshot 的唯一 `attempt_id` 反向查询该 Attempt 的快照。每个 Prompt-managed Attempt 在创建事务中必须有且仅有一条快照记录；历史记录缺乏可验证 Prompt 证据时允许无快照，不得伪造。


## MERGE-02 字段字典同步：0004 test_point_batch_tasks 项目归属

`test_point_batch_tasks` 增加 `project_id UUID NOT NULL`。该字段必须与关联的 test_point_batches 和 ai_tasks 项目一致。复合唯一键为 `UNIQUE (organization_id, project_id, batch_id, ai_task_id)`；批次 FK 使用 `(organization_id,project_id,batch_id)`，Task FK 使用 `(organization_id,project_id,ai_task_id)`。test_point_histories 的来源批次/Task FK 同步使用四列关系键。索引按 `(organization_id,project_id,batch_id,...)` 和 `(organization_id,project_id,ai_task_id)` 建立。source_batch_id/source_ai_task_id 必须成对 NULL 或成对非 NULL。


## MERGE-02 字段字典同步：AI Task / Attempt / Event / Usage

- `ai_task_events` 的 Attempt FK 统一为 `(organization_id,task_id,attempt_id)` → `ai_task_attempts(organization_id,task_id,id))。attempt_id 可 NULL，表示 Task 级事件。
- `ai_usage_records` 的 Attempt FK 必须使用相同三列复合引用，保证 task_id 与 attempt_id 属于同一 Task；attempt_id 不得 UNIQUE。
- Provider/Model 允许平台 NULL 或同组织作用域；单列 ID FK 保证存在，数据库触发器 NULL-safe 校验作用域与 Model.provider_id。
- Usage Provider/Model 必须与所属 Attempt 实际调用配置一致。
- `test_point_batch_tasks` 已增加 project_id，见本部分 MERGE-02 同步条目；所有来源关系必须包含 project_id。


## MERGE-02 候选键补充：0003 Model 配置

`ai_model_configs` 增加候选键 `UNIQUE (organization_id, provider_id, id)`，供组织作用域下 Provider/Model/Usage 的复合关系引用。平台级 NULL 作用域仍使用单列 ID FK + NULL-safe 触发器，不以该候选键替代平台作用域校验。
