# GameTest-AI V2.0 操作审计、AI 使用量与系统配置字段级设计

**文档类型：** 数据库设计规范  
**适用版本：** GameTest-AI V2.0  
**设计阶段：** 架构重建阶段  
**设计原则：** 可追溯、可核算、分层配置、安全隔离、便于扩展

---

## 一、设计目标

本设计覆盖三个基础支撑领域：

1.  **操作审计**：记录用户、系统及 AI 工作流的重要操作，支持问题追踪、安全审查和责任定位。
2.  **AI 使用量管理**：记录每次模型调用的 Token、费用、耗时及调用结果，为成本分析和未来 SaaS 计费提供数据基础。
3.  **系统配置管理**：统一平台、组织和个人三级配置，支持独立部署与 SaaS 两种模式。

本领域不重复创建前面已经设计过的 AI 任务、Provider 和模型配置表，而是对它们进行关联和补充。

## 二、目标数据表总览

| 数据表 | 所属领域 | 主要职责 |
| --- | --- | --- |
| `audit_logs` | 操作审计 | 记录关键业务操作和安全事件 |
| `ai_usage_records` | AI 使用量 | 记录每次模型调用的实际用量与成本 |
| `organization_settings` | 组织配置 | 保存组织级业务配置 |
| `user_preferences` | 个人偏好 | 保存用户界面和个人使用偏好 |
| `system_settings` | 平台配置 | 保存平台级非敏感配置 |
| `ai_providers` | AI 平台 | 复用前序设计，管理模型服务商 |
| `ai_model_configs` | AI 平台 | 复用前序设计，管理模型参数和能力配置 |

其中，前五张为本次重点补充的表，后两张属于前序 AI 平台设计，不重复创建。

---

## 三、操作审计领域

### 3.1 audit\_logs

**用途：**

记录系统中值得追溯的操作，包括用户主动操作、管理员操作、AI 工作流状态变化和系统安全事件。

建议采用追加式记录：普通业务接口不得修改或删除已经写入的审计记录。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | 是 | 主键 |
| `organization_id` | UUID | 否 | 所属组织，平台级事件可为空 |
| `actor_type` | VARCHAR(30) | 是 | user / system / ai / api\_key |
| `actor_user_id` | UUID | 否 | 操作用户 |
| `actor_name_snapshot` | VARCHAR(255) | 否 | 操作者名称快照 |
| `action` | VARCHAR(120) | 是 | 操作编码 |
| `resource_type` | VARCHAR(80) | 是 | 资源类型 |
| `resource_id` | UUID | 否 | 资源 ID |
| `resource_name_snapshot` | VARCHAR(255) | 否 | 资源名称快照 |
| `result` | VARCHAR(30) | 是 | success / failure / denied |
| `description` | TEXT | 否 | 操作说明 |
| `before_data` | JSONB | 否 | 变更前的必要数据摘要 |
| `after_data` | JSONB | 否 | 变更后的必要数据摘要 |
| `request_id` | VARCHAR(100) | 否 | 请求追踪 ID |
| `ip_address` | INET | 否 | 请求来源 IP |
| `user_agent` | TEXT | 否 | 客户端信息 |
| `metadata` | JSONB | 否 | 补充上下文 |
| `created_at` | TIMESTAMPTZ | 是 | 事件发生时间 |

**建议索引：**

*   `(organization_id, created_at DESC)`
*   `(actor_user_id, created_at DESC)`
*   `(resource_type, resource_id, created_at DESC)`
*   `(action, created_at DESC)`
*   `request_id`

**审计事件编码示例：**

| action | 说明 |
| --- | --- |
| `auth.login` | 用户登录 |
| `auth.login_failed` | 登录失败 |
| `auth.password_changed` | 修改密码 |
| `organization.member_invited` | 邀请组织成员 |
| `organization.member_removed` | 移除组织成员 |
| `project.created` | 创建项目 |
| `requirement.updated` | 修改需求 |
| `test_point.approved` | 测试点审核通过 |
| `test_case.updated` | 修改测试用例 |
| `test_case.reviewed` | 人工审核测试用例 |
| `ai.task.created` | 创建 AI 任务 |
| `ai.task.canceled` | 取消 AI 任务 |
| `file.deleted` | 删除文件 |

**重要约束：**

1.  审计日志采用追加式写入。
2.  普通用户不能直接修改、删除审计记录。
3.  操作者和资源名称保留必要快照，避免用户改名或资源删除后无法理解历史记录。
4.  `before_data`、`after_data` 只保存必要变更摘要，不应直接复制整条业务记录。
5.  不允许记录密码、明文 API Key、Access Token、Refresh Token 等秘密。
6.  审计记录需要遵守组织隔离和数据保留策略。
7.  高安全要求的 SaaS 环境可以进一步增加日志归档、哈希校验和外部不可变存储。

需要注意：审计日志本身不能仅依赖前端上报。关键操作应由后端服务统一生成审计事件。

---

## 四、AI 使用量管理领域

### 4.1 ai\_usage\_records

**用途：**

记录每次真实模型调用的 Token 消耗、成本、响应时间和结果。

这里的核心设计原则是：

**一条记录对应一次模型调用，而不是一个业务批次或一个 AI 任务。**

例如，一次需求分析任务可能调用模型三次；如果只记录任务总用量，就无法准确追踪每次调用的成本和失败情况。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | 是 | 主键 |
| `organization_id` | UUID | 否 | 所属组织 |
| `ai_task_id` | UUID | 否 | 关联 AI 任务 |
| `ai_task_attempt_id` | UUID | 否 | 关联具体执行尝试 |
| `provider_id` | UUID | 否 | 模型服务商 |
| `model_config_id` | UUID | 否 | 模型配置 |
| `provider_name_snapshot` | VARCHAR(100) | 是 | 服务商名称快照 |
| `model_name_snapshot` | VARCHAR(150) | 是 | 模型名称快照 |
| `request_id` | VARCHAR(150) | 否 | 服务商请求 ID |
| `call_type` | VARCHAR(60) | 是 | 调用场景 |
| `status` | VARCHAR(30) | 是 | success / failure / timeout |
| `prompt_tokens` | BIGINT | 否 | 输入 Token |
| `completion_tokens` | BIGINT | 否 | 输出 Token |
| `total_tokens` | BIGINT | 否 | 总 Token |
| `cached_tokens` | BIGINT | 否 | 缓存 Token |
| `reasoning_tokens` | BIGINT | 否 | 推理 Token |
| `input_cost` | NUMERIC(20, 10) | 否 | 输入成本 |
| `output_cost` | NUMERIC(20, 10) | 否 | 输出成本 |
| `total_cost` | NUMERIC(20, 10) | 否 | 总成本 |
| `currency` | VARCHAR(10) | 否 | 成本币种 |
| `pricing_version` | VARCHAR(80) | 否 | 计价规则版本 |
| `cost_source` | VARCHAR(30) | 否 | estimated / provider\_reported |
| `duration_ms` | BIGINT | 否 | 调用耗时 |
| `started_at` | TIMESTAMPTZ | 否 | 调用开始时间 |
| `completed_at` | TIMESTAMPTZ | 否 | 调用结束时间 |
| `error_code` | VARCHAR(100) | 否 | 错误编码 |
| `error_message` | TEXT | 否 | 脱敏后的错误信息 |
| `metadata` | JSONB | 否 | 其他调用信息 |
| `created_at` | TIMESTAMPTZ | 是 | 记录创建时间 |

**为什么需要成本快照？**

模型服务商的价格可能变化。不能在统计历史费用时，直接拿当前模型价格重新计算过去的调用成本。

因此需要保留：

*   调用时使用的模型名称。
*   调用时采用的计价规则版本。
*   输入和输出 Token 数。
*   调用时的成本计算结果。
*   成本是估算值还是服务商实际账单数据。

**成本字段建议：**

使用 `NUMERIC`，不要使用浮点类型 `FLOAT` 或 `REAL`，避免金额计算精度问题。

### 4.2 与 AI 任务表的关联

关联关系：

```
ai_tasks
   │
   └── ai_task_attempts
             │
             └── ai_usage_records
                       │
                       ├── provider_id
                       └── model_config_id
```

设计说明：

*   一个 AI Task 可以有多次执行 Attempt。
*   一次 Attempt 可以产生多条模型调用记录。
*   一条模型调用记录只对应一次实际调用。
*   失败调用也应记录，不能只统计成功调用。
*   任务重试不能覆盖上一次调用的 Token 和费用。

例如：

| AI Task | Attempt | 调用 | 结果 |
| --- | --- | --- | --- |
| 需求分析 A | 1 | 模型调用 1 | 成功 |
| 需求分析 A | 1 | 模型调用 2 | 失败 |
| 需求分析 A | 2 | 模型调用 3 | 成功 |

最终可以准确统计该任务产生的三次调用，而不是只保留最后一次执行结果。

### 4.3 AI 使用量统计维度

建议支持以下统计：

| 统计维度 | 用途 |
| --- | --- |
| 按组织 | 统计每个客户的 AI 使用量 |
| 按项目 | 分析项目级 AI 消耗 |
| 按用户 | 统计个人使用情况 |
| 按模型 | 对比不同模型的使用成本 |
| 按 Provider | 对比不同服务商的调用情况 |
| 按业务场景 | 统计需求分析、测试点生成、用例生成等成本 |
| 按时间 | 日、周、月统计 |

第一版可以直接基于 `ai_usage_records` 聚合查询。

未来数据量增长后，再增加按日、组织、模型聚合的统计表或物化视图。

---

## 五、系统配置领域

### 5.1 配置层级

V2.0 采用三级配置：

```
平台默认配置
      │
      ▼
组织级配置
      │
      ▼
用户个人偏好
```

但这不是所有配置都可以逐级覆盖。

| 配置类别 | 平台 | 组织 | 用户 |
| --- | --- | --- | --- |
| 系统默认语言 | 默认值 | 可覆盖 | 可覆盖 |
| 界面主题 | 默认值 | 可设置默认值 | 可覆盖 |
| 默认 AI 模型 | 默认值 | 可覆盖 | 可选择（受组织策略限制） |
| AI Provider | 平台管理 | 组织可配置 | 不可管理 |
| AI 调用权限 | 平台限制 | 组织配置 | 不可自行提升 |
| 数据保留策略 | 平台限制 | 可在允许范围内配置 | 不可覆盖 |
| 安全策略 | 平台强制 | 可加强 | 不可覆盖 |
| 计费策略 | 平台管理 | 按套餐或协议生效 | 不可覆盖 |

**关键原则：用户偏好不能覆盖组织权限、安全策略和计费策略。**

### 5.2 system\_settings

**用途：**

保存平台级非敏感配置，例如平台默认模型、默认语言、功能开关和全局限制。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | 是 | 主键 |
| `setting_key` | VARCHAR(150) | 是 | 配置键 |
| `setting_value` | JSONB | 是 | 配置值 |
| `value_type` | VARCHAR(30) | 是 | string / number / boolean / json |
| `description` | TEXT | 否 | 配置说明 |
| `is_public` | BOOLEAN | 是 | 是否允许前端读取 |
| `is_sensitive` | BOOLEAN | 是 | 是否属于敏感配置 |
| `updated_by` | UUID | 否 | 最后修改人 |
| `created_at` | TIMESTAMPTZ | 是 | 创建时间 |
| `updated_at` | TIMESTAMPTZ | 是 | 更新时间 |

约束：

*   `setting_key` 唯一。
*   敏感配置不得通过普通设置接口返回。
*   不建议在此表保存明文密码、API Key 或数据库连接密码。
*   部署环境专属配置优先使用环境变量或 Secret 管理系统。

### 5.3 organization\_settings

**用途：**

保存组织级配置。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | 是 | 主键 |
| `organization_id` | UUID | 是 | 所属组织 |
| `setting_key` | VARCHAR(150) | 是 | 配置键 |
| `setting_value` | JSONB | 是 | 配置值 |
| `value_type` | VARCHAR(30) | 是 | 值类型 |
| `description` | TEXT | 否 | 配置说明 |
| `updated_by` | UUID | 否 | 修改人 |
| `created_at` | TIMESTAMPTZ | 是 | 创建时间 |
| `updated_at` | TIMESTAMPTZ | 是 | 更新时间 |

唯一约束：

`(organization_id, setting_key)`

建议首批配置：

| setting\_key | 示例用途 |
| --- | --- |
| `ai.default_model` | 组织默认模型 |
| `ai.allowed_models` | 允许使用的模型 |
| `ai.daily_token_limit` | 每日 Token 限额 |
| `ai.enabled` | 是否启用 AI 功能 |
| `storage.default_backend` | 默认文件存储后端 |
| `storage.max_file_size` | 文件大小限制 |
| `security.session_timeout` | 会话超时时间 |
| `data.retention_days` | 数据保留天数 |

组织设置只保存配置，不承担 AI Provider 凭证的明文存储职责。

### 5.4 user\_preferences

**用途：**

保存用户个人偏好，避免将个人界面设置混入组织配置。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `user_id` | UUID | 是 | 用户 ID，主键 |
| `theme` | VARCHAR(20) | 是 | system / light / dark |
| `language` | VARCHAR(20) | 是 | 界面语言 |
| `timezone` | VARCHAR(80) | 是 | 用户时区 |
| `sidebar_collapsed` | BOOLEAN | 是 | 侧边栏是否收起 |
| `table_preferences` | JSONB | 否 | 表格显示偏好 |
| `notification_preferences` | JSONB | 否 | 通知偏好 |
| `other_preferences` | JSONB | 否 | 其他个人设置 |
| `created_at` | TIMESTAMPTZ | 是 | 创建时间 |
| `updated_at` | TIMESTAMPTZ | 是 | 更新时间 |

主题字段建议固定支持：

*   `system`：跟随操作系统。
*   `light`：浅色模式。
*   `dark`：深色模式。

这与 V2.0 的全局 Light / Dark 双主题设计保持一致。

个人偏好不应保存组织级安全规则、模型调用权限等配置。

---

## 六、AI Provider 与模型配置补充规范

本节不新增重复表，而是补充前序 `ai_providers` 和 `ai_model_configs` 的设计要求。

### 6.1 ai\_providers

建议管理：

*   Provider 名称。
*   Provider 类型。
*   API Base URL。
*   凭证引用或加密凭证。
*   启用状态。
*   所属组织。
*   连接状态和最近检查时间。

建议增加：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `organization_id` | UUID | 组织级 Provider；平台级配置可为空 |
| `provider_type` | VARCHAR(50) | openai\_compatible / deepseek / custom |
| `api_base_url` | TEXT | 接口地址 |
| `credential_reference` | VARCHAR(255) | 外部密钥引用 |
| `credential_ciphertext` | BYTEA / TEXT | 加密后的凭证，可选 |
| `is_enabled` | BOOLEAN | 是否启用 |
| `last_checked_at` | TIMESTAMPTZ | 最近检查时间 |

**凭证安全要求：**

1.  API Key 不得明文保存。
2.  优先使用外部 Secret Manager。
3.  无外部密钥服务时，可使用应用层加密后保存密文。
4.  加密密钥不能与密文放在同一数据库中。
5.  前端只能获得脱敏状态，例如 `configured: true`，不能获取完整密钥。
6.  更新密钥时采用重新录入，不提供明文回显。

### 6.2 ai\_model\_configs

建议管理：

*   Provider 关联。
*   模型名称。
*   模型上下文长度。
*   最大输出 Token。
*   支持的能力。
*   默认参数。
*   输入和输出计价规则。
*   是否启用。

模型计价配置需要保留版本或生效时间，避免价格更新影响历史用量统计。

建议模型能力使用 JSONB 保存，例如：

```
{
  "supports_vision": true,
  "supports_json_mode": true,
  "supports_function_calling": false,
  "supports_reasoning": true
}
```

模型配置中的能力声明应由平台管理员或组织管理员维护，并通过实际调用验证，不能仅凭模型名称推断。

---

## 七、配置读取与覆盖规则

建议后端提供统一配置解析服务，不允许各业务模块自行拼接配置。

推荐读取逻辑：

1.  加载平台默认配置。
2.  加载当前组织配置。
3.  加载当前用户个人偏好。
4.  根据配置类别判断是否允许覆盖。
5.  执行权限和安全策略校验。
6.  返回最终有效配置。

例如主题配置：

```
平台默认：system
组织默认：light
用户偏好：dark

最终主题：dark
```

例如 AI 模型权限：

```
平台允许：Model A、Model B
组织允许：Model A
用户选择：Model B

最终结果：拒绝使用 Model B
```

用户个人选择不能突破组织授权范围。

---

## 八、数据安全与组织隔离

本领域需要遵守以下规则：

1.  `audit_logs` 必须具备组织级隔离；平台级事件由平台管理权限访问。
2.  `ai_usage_records` 必须具备组织级隔离，避免 SaaS 客户之间互相查看 Token 和费用。
3.  `organization_settings` 必须使用 `organization_id` 作为数据隔离边界。
4.  `user_preferences` 通过 `user_id` 关联用户。
5.  `system_settings` 仅由平台管理权限访问。
6.  Provider 凭证不得通过普通业务查询接口返回。
7.  所有涉及用户、组织、任务和模型的关联应检查组织一致性。
8.  审计日志中的 IP、User-Agent 和错误信息应遵循数据最小化原则。
9.  对敏感字段执行日志脱敏，禁止把完整 Prompt、密钥或用户敏感内容直接写入审计日志。

对于审计日志和 AI 用量记录，建议增加数据保留和归档策略。保留期限应结合独立部署客户要求和 SaaS 平台政策确定，不在数据库设计阶段写死统一期限。

---

## 九、索引与数据量增长策略

| 数据表 | 重点索引 | 后续优化方向 |
| --- | --- | --- |
| `audit_logs` | organization\_id + created\_at | 按时间分区、归档 |
| `ai_usage_records` | organization\_id + created\_at | 按时间分区、统计汇总 |
| `organization_settings` | organization\_id + setting\_key | 通常无需额外复杂优化 |
| `user_preferences` | user\_id | 单用户配置读取 |
| `system_settings` | setting\_key | 平台配置缓存 |

第一版使用 PostgreSQL 普通索引即可。

当审计日志和 AI 用量记录持续增长后，再考虑按月分区和历史数据归档，不必一开始引入复杂的数据仓库。

---

## 十、与旧数据库的迁移关系

根据此前读取的 `database/init_db.py`，当前初始化 SQL 中没有独立的 `audit_logs`、`ai_usage_records`、`organization_settings`、`user_preferences` 和 `system_settings` 表。

因此，这五张表属于 V2.0 新增领域。

但需要区分：

**初始化 SQL 中没有专门的数据表，不等于旧系统完全没有相关数据。**

正式迁移前仍需检查旧代码中的：

*   AI Token 使用量记录。
*   模型调用日志。
*   Provider 配置文件。
*   Prompt 和模型参数配置。
*   用户主题和界面偏好。
*   业务操作日志。
*   环境变量和本地配置文件。

### 迁移处理建议

| 数据类型 | 迁移策略 |
| --- | --- |
| 旧 AI 调用记录 | 能找到真实调用数据则迁移，缺失用量不得补造 |
| 旧 Provider 配置 | 提取服务商和模型信息，API Key 重新配置 |
| 旧 Prompt 配置 | 迁移至 Prompt 模板与版本管理体系 |
| 旧用户偏好 | 有明确字段则迁移，无数据使用默认值 |
| 旧系统配置 | 分类迁移，敏感信息重新配置 |
| 旧操作日志 | 有可靠来源则迁移，否则记录迁移时间和历史数据缺口 |

特别注意：不能为了让新表看起来完整，而人为补造旧系统不存在的 Token、成本、操作者和操作时间。

---

## 十一、第一版实施优先级

| 优先级 | 内容 | 第一版要求 |
| --- | --- | --- |
| P0 | `audit_logs` | 登录、权限变更、关键业务操作必须可追溯 |
| P0 | `ai_usage_records` | 记录每次模型调用的 Token、耗时和调用状态 |
| P0 | `ai_providers` | 支持安全保存 Provider 配置 |
| P0 | `ai_model_configs` | 支持模型参数与启用状态 |
| P0 | `user_preferences` | 支持 system / light / dark |
| P1 | `organization_settings` | 支持组织默认模型、功能开关等 |
| P1 | `system_settings` | 支持平台级默认配置 |
| P2 | 用量统计汇总 | 支持组织、用户、模型、场景统计 |
| P2 | 审计日志归档 | 支持长期数据管理 |
| P2 | SaaS 用量与计费对接 | 为未来套餐和计费预留数据基础 |

第一版不需要实现复杂的计费系统，但必须从第一天开始记录真实 AI 用量，否则后续很难补齐历史成本数据。

---

## 十二、需要冻结的设计决策

正式进入数据库 DDL 之前，以下规则需要明确：

1.  **AI 成本口径**：第一版记录服务商返回的实际费用（如果提供），否则按当时价格规则估算，并明确标记成本来源。
2.  **审计范围**：第一版是否记录所有 CRUD，还是只记录关键业务操作和安全事件。建议先覆盖关键操作，不记录无价值的高频读取。
3.  **审计保留期限**：独立部署客户是否允许自行配置保留期限。
4.  **Provider 凭证存储**：第一版使用应用层加密，还是直接接入外部 Secret Manager。建议先支持加密存储，并预留外部密钥引用。
5.  **AI 用量归属**：是否需要同时记录用户、项目和组织三个维度。建议记录组织和用户，并通过任务关联项目。
6.  **组织默认模型**：用户是否可以在组织允许的模型范围内选择个人默认模型。建议允许，但不能超出组织白名单。

---

## 十三、最终设计结论

本领域的设计重点不是简单增加五张配置和日志表，而是建立三项长期能力：

*   **可追溯性**：关键操作有完整审计链路，问题可以定位到用户、资源和请求。
*   **可核算性**：AI 每次模型调用独立记录，支持精确统计、成本估算和未来 SaaS 计费。
*   **可配置性**：平台、组织、用户三级配置分离，兼容独立部署和 SaaS。

至此，V2.0 的核心数据库设计领域已经覆盖：

1.  身份认证与组织权限。
2.  项目与需求管理。
3.  AI 任务与执行记录。
4.  测试点管理。
5.  测试用例与审核。
6.  文件存储与关联。
7.  Prompt 模板与版本管理。
8.  操作审计、AI 使用量与系统配置。

**下一阶段建议：不再继续零散增加表设计，而是做一次全库整合与一致性审查。** 将所有领域合并成一份完整 ER 模型，统一表名、主外键、组织隔离、状态字段、时间字段和索引规范，并核对旧系统实际 16 张业务表的迁移映射，形成 V2.0 数据库设计基线。