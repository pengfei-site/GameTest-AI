# 0008\_audit\_system\_config：操作审计、AI 使用量与系统配置字段级数据库设计

**文档状态：** DDL 设计稿  
**前置迁移****：** `0001_identity_organization、0003_ai_plaform_tasks`  
**关联迁移****：** `0007_ai_prompt_domain`   
**迁移编号：** `0008_audit_system_config`   
**目标数据库：** PostgreSQL 16+  
**目标表数量：** 4 张

---

## 一、设计目标

本阶段负责建立统一的操作审计、组织配置、用户偏好和平台配置机制。

需要解决以下问题：

1.  无法完整追溯用户对关键业务数据执行了什么操作。
2.  AI 使用量分散在任务执行过程中，缺少统一的统计口径。
3.  不同组织可能需要不同的业务配置。
4.  用户需要独立设置主题、语言等个人偏好。
5.  平台需要统一管理全局功能开关、默认配置和系统参数。
6.  SaaS 与客户独立部署需要使用同一套配置结构。
7.  配置修改需要有明确的优先级、权限边界和审计记录。

### 1.1 核心设计原则

*   审计记录采用追加式设计。
*   AI 使用量按真实模型调用记录。
*   平台、组织、用户配置分层管理。
*   用户偏好不能覆盖安全、权限和计费配置。
*   Secret 不允许明文存储。
*   配置变更必须具备审计能力。
*   历史 AI 使用量不得因为模型配置变化而改变。
*   审计数据与业务数据分离，避免业务表承担审计职责。

## 二、领域表清单

本阶段新增 4 张表。

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 1 | `audit_logs` | 全局操作审计记录 |
| 2 | `organization_settings` | 组织级配置 |
| 3 | `user_preferences` | 用户个人偏好 |
| 4 | `system_settings` | 平台级系统配置 |

### 2.1 复用前置领域表

以下表已经在前置迁移中设计，本阶段不重复创建：

| 表名 | 所属迁移 | 本阶段用途 |
| --- | --- | --- |
| `ai_usage_records` | 0003 | AI 使用量与费用统计 |
| `ai_providers` | 0003 | Provider 配置引用 |
| `ai_model_configs` | 0003 | 模型配置引用 |
| `users` | 0001 | 操作人和用户偏好关联 |
| `organizations` | 0001 | 组织配置关联 |
| `memberships` | 0001 | 组织成员权限判断 |
| `ai_tasks` | 0003 | AI 使用记录关联 |
| `ai_task_attempts` | 0003 | AI 使用记录关联 |

## 三、公共字段规范

### 3.1 UUID

所有新表使用 UUID 主键。

### 3.2 时间

统一使用 `TIMESTAMPTZ`。

### 3.3 JSON 配置

结构化配置使用 PostgreSQL `JSONB`。

约定：

*   JSONB 只保存结构化配置。
*   不允许将整个业务数据库对象直接序列化保存。
*   配置结构需要版本管理。
*   重要字段需要应用层 Schema 校验。
*   不允许通过 JSON 配置绕过权限控制。

### 3.4 Secret

API Key、密码、访问令牌等敏感凭据不允许直接存入普通配置 JSON。

推荐采用：

*   外部 Secret Manager。
*   环境变量或部署密钥注入。
*   加密后的密文引用。

数据库只保存 Secret 引用或经过加密保护的凭据数据。

## 四、表结构设计

### 4.1 audit\_logs

**用途：记录系统中的关键操作行为。**

审计日志用于回答：

*   谁执行了操作？
*   在哪个组织中执行？
*   执行了什么操作？
*   操作了哪个业务对象？
*   操作发生在什么时候？
*   操作是否成功？
*   操作来源是什么？

#### 字段设计

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 审计记录 ID |
| `organization_id` | UUID NULL | FK | 所属组织；平台级操作可以为 NULL |
| `actor_user_id` | UUID NULL | FK | 操作用户 |
| `actor_type` | VARCHAR(30) | NOT NULL | user / system / worker / api |
| `action` | VARCHAR(120) | NOT NULL | 操作标识 |
| `resource_type` | VARCHAR(80) | NOT NULL | 资源类型 |
| `resource_id` | VARCHAR(128) | NULL | 资源 ID |
| `request_id` | VARCHAR(128) | NULL | 请求追踪 ID |
| `task_id` | UUID | NULL | 关联 AI Task |
| `ip_address` | INET | NULL | 操作 IP |
| `user_agent` | TEXT | NULL | 客户端信息 |
| `result` | VARCHAR(20) | NOT NULL | success / failure |
| `error_code` | VARCHAR(100) | NULL | 错误代码 |
| `metadata` | JSONB | NOT NULL | 审计上下文 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 操作时间 |

#### action 命名规范

建议使用统一的资源与动作命名方式：

| action | 说明 |
| --- | --- |
| `user.login` | 用户登录 |
| `user.logout` | 用户退出 |
| `organization.create` | 创建组织 |
| `organization.update` | 修改组织 |
| `member.invite` | 邀请成员 |
| `member.role.update` | 修改成员角色 |
| `project.create` | 创建项目 |
| `requirement.update` | 修改需求 |
| `test_point.create` | 创建测试点 |
| `test_point.update` | 修改测试点 |
| `test_case.generate` | 生成测试用例 |
| `test_case.review` | 审核测试用例 |
| `prompt.publish` | 发布 Prompt |
| `prompt.rollback` | 回滚 Prompt |
| `settings.update` | 修改系统配置 |

Action 使用字符串标识，不建议依赖数据库 ENUM，以便未来扩展。

#### metadata 示例

```
{
  "changed_fields": [
    "name",
    "description"
  ],
  "source": "web",
  "operation_version": "v2"
}
```

metadata 不应无差别保存完整请求体、密码、API Key 或完整 Prompt 输入。

#### 约束与索引

*   PK：`id`
*   FK：`organization_id → organizations.id`
*   FK：`actor_user_id → users.id`，ON DELETE RESTRICT
*   FK：`(organization_id, task_id) → ai_tasks(organization_id, id)`，ON DELETE RESTRICT；并以 CHECK 要求 task_id 非 NULL 时 organization_id 非 NULL
*   INDEX：`(organization_id, created_at DESC)`
*   INDEX：`(actor_user_id, created_at DESC)`
*   INDEX：`(resource_type, resource_id, created_at DESC)`
*   INDEX：`(action, created_at DESC)`
*   INDEX：`(request_id)`

对于高写入量场景，后续可以根据时间范围使用 PostgreSQL 分区表。

#### 业务规则

1.  审计日志采用追加式设计。
2.  普通业务用户不允许修改或删除审计记录。
3.  系统管理员也不应通过普通业务接口修改审计记录。
4.  关键操作失败也需要记录。
5.  系统任务需要记录 `actor_type=system` 或 `worker`。
6.  API 操作需要保留请求追踪 ID。
7.  审计记录不得保存密码、Token、API Key 等敏感明文。
8.  业务资源删除后，审计日志仍需保留。
9.  `resource_type + resource_id` 属于多态资源引用，不依赖普通外键验证资源存在性，需要由业务服务生成可靠的资源标识。
10.  用户注销或删除后，历史审计记录不能因外键级联而丢失。

`actor_user_id` 必须采用 `ON DELETE RESTRICT`。审计记录保留操作者 User UUID；User 逻辑删除时仅通过受控隐私流程脱敏个人信息，不得清空 actor_user_id。

### 4.2 organization\_settings

**用途：保存组织级配置。**

不同组织可以拥有不同的业务偏好、功能开关和组织级参数。

#### 字段设计

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 配置 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `setting_key` | VARCHAR(160) | NOT NULL | 配置键 |
| `setting_value` | JSONB | NOT NULL | 配置值 |
| `value_type` | VARCHAR(30) | NOT NULL | 配置类型 |
| `description` | TEXT | NULL | 配置说明 |
| `is_sensitive` | BOOLEAN | NOT NULL | 是否敏感 |
| `updated_by` | UUID | NULL | 修改人 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

#### 配置示例

| setting\_key | value\_type | 示例 |
| --- | --- | --- |
| `ai.default_provider` | string | `deepseek` |
| `ai.default_model` | string | `deepseek-chat` |
| `ai.test_case.max_batch_size` | integer | `50` |
| `ai.test_point.auto_review` | boolean | `true` |
| `test_case.default_language` | string | `zh-CN` |
| `notification.email_enabled` | boolean | `true` |
| `feature.test_case_review` | boolean | `true` |

以上是配置结构示例，不代表这些配置已经在当前系统实现。

#### 约束与索引

*   PK：`id`
*   FK：`organization_id → organizations.id`
*   FK：`updated_by → users.id`，ON DELETE RESTRICT
*   UNIQUE：`(organization_id, setting_key)`
*   INDEX：`(organization_id, updated_at DESC)`

#### 业务规则

1.  一个组织内同一个配置键只能有一条有效记录。
2.  修改配置时更新原记录，并写入审计日志。
3.  配置值必须通过对应配置 Schema 校验。
4.  组织管理员只能修改组织允许管理的配置。
5.  组织配置不能覆盖平台强制安全策略。
6.  API Key 等敏感凭据不能直接作为普通 JSON 明文保存。
7.  组织删除时，配置是否级联删除应与组织数据保留策略一致，建议使用受控清理流程，而不是无条件级联。

### 4.3 user\_preferences

**用途：保存用户个人偏好。**

用户偏好不等于权限配置。

例如主题、语言、表格密度和通知偏好属于用户体验设置。

#### 字段设计

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 偏好 ID |
| `user_id` | UUID | NOT NULL | 用户 ID |
| `theme` | VARCHAR(20) | NOT NULL | system / light / dark |
| `language` | VARCHAR(20) | NOT NULL | 用户语言 |
| `timezone` | VARCHAR(80) | NOT NULL | 时区 |
| `density` | VARCHAR(20) | NOT NULL | comfortable / compact |
| `preferences` | JSONB | NOT NULL | 其他个人偏好 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

#### 默认值建议

| 字段 | 默认值 |
| --- | --- |
| `theme` | `system` |
| `language` | `zh-CN` |
| `timezone` | `Asia/Taipei` |
| `density` | `comfortable` |
| `preferences` | `{}` |

注意：时区默认值只是部署或产品初始配置建议。实际用户时区可以由用户修改，不应根据 IP 推断后强制覆盖。

#### theme 规则

| 值 | 说明 |
| --- | --- |
| `system` | 跟随操作系统主题 |
| `light` | 强制浅色模式 |
| `dark` | 强制深色模式 |

主题设置需要与前端 UI 设计统一：

*   初次访问默认跟随系统。
*   用户手动选择 Light 后保存 `light`。
*   用户手动选择 Dark 后保存 `dark`。
*   用户重新选择 System 后保存 `system`。
*   页面刷新后读取用户偏好。
*   用户偏好未加载前，前端应避免明显的主题闪烁。

#### density 规则

| 值 | 说明 |
| --- | --- |
| `comfortable` | 标准信息密度 |
| `compact` | 紧凑信息密度 |

#### preferences 示例

```
{
  "sidebar_collapsed": false,
  "table_page_size": 20,
  "default_project_id": null,
  "notification_preferences": {
    "task_completed": true,
    "task_failed": true
  }
}
```

示例中的字段属于用户体验偏好，不应该承载用户角色、组织权限或安全策略。

#### 约束与索引

*   PK：`id`
*   FK：`user_id → users.id`，ON DELETE CASCADE
*   UNIQUE：`user_id`
*   CHECK：`theme IN ('system', 'light', 'dark')`
*   CHECK：`density IN ('comfortable', 'compact')`
*   INDEX：`(updated_at DESC)`

建议一个用户只有一条偏好主体记录。

如果用户尚未创建偏好记录，应用层可以使用默认值；也可以在用户首次登录时初始化。

#### 业务规则

1.  用户只能修改自己的个人偏好。
2.  用户偏好不允许覆盖组织权限。
3.  用户偏好不允许覆盖平台安全策略。
4.  用户更换组织时，个人主题偏好不应被重置。
5.  User 逻辑删除时，在同一事务内主动删除该用户的 user_preferences；外键 ON DELETE CASCADE 作为最终物理删除时的额外保障。
6.  preferences 中新增字段必须有明确的 Schema 定义。

### 4.4 system\_settings

**用途：保存平台级系统配置。**

该表用于平台管理员维护全局配置。

对于客户独立部署，平台级配置也可以对应单实例管理员配置。

#### 字段设计

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 配置 ID |
| `setting_key` | VARCHAR(160) | NOT NULL | 配置键 |
| `setting_value` | JSONB | NOT NULL | 配置值 |
| `value_type` | VARCHAR(30) | NOT NULL | 配置类型 |
| `description` | TEXT | NULL | 配置说明 |
| `is_sensitive` | BOOLEAN | NOT NULL | 是否敏感 |
| `is_editable` | BOOLEAN | NOT NULL | 是否允许管理界面修改 |
| `updated_by` | UUID | NULL | 修改人 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

#### 配置示例

| setting\_key | value\_type | 说明 |
| --- | --- | --- |
| `system.registration_enabled` | boolean | 是否允许注册 |
| `system.email_verification_required` | boolean | 是否要求邮箱验证 |
| `system.default_language` | string | 平台默认语言 |
| `system.default_timezone` | string | 平台默认时区 |
| `ai.global_enabled` | boolean | 是否启用 AI 功能 |
| `ai.default_provider` | string | 默认 Provider |
| `storage.default_backend` | string | 默认存储后端 |
| `security.session_timeout_minutes` | integer | Session 超时时间 |
| `security.password_min_length` | integer | 密码最低长度 |

#### 约束与索引

*   PK：`id`
*   FK：`updated_by → users.id`
*   UNIQUE：`setting_key`
*   INDEX：`(updated_at DESC)`

#### 业务规则

1.  平台配置只能由平台管理员修改。
2.  不允许普通组织管理员修改平台配置。
3.  `is_editable=false` 的配置不能通过普通配置管理接口修改。
4.  修改配置必须经过 Schema 校验。
5.  重要安全配置修改需要记录审计日志。
6.  配置更新后需要明确是否即时生效。
7.  配置变更不能绕过部署级环境变量和安全策略。
8.  Secret 不允许以明文形式写入 `setting_value`。

## 五、配置优先级与读取规则

本系统采用三级配置结构：

```
平台默认配置
      ↓
组织级配置
      ↓
用户个人偏好
```

但这不是所有配置都能简单覆盖的通用优先级。

必须按配置类型定义覆盖规则。

### 5.1 配置分类

| 配置类型 | 平台 | 组织 | 用户 | 说明 |
| --- | --- | --- | --- | --- |
| UI 主题 | 默认值 | 不覆盖 | 可覆盖 | 用户主题优先 |
| 语言 | 默认值 | 可设组织默认 | 可覆盖 | 允许个人偏好 |
| AI Provider | 默认值 | 可覆盖 | 不允许 | 组织管理 |
| AI 模型 | 默认值 | 可覆盖 | 不允许 | 组织管理 |
| AI 使用额度 | 平台策略 | 可配置组织额度 | 不允许 | 计费和限制 |
| Session 安全策略 | 强制 | 不允许覆盖 | 不允许覆盖 | 平台安全 |
| 功能开关 | 平台控制 | 允许范围内覆盖 | 不允许 | 功能权限 |
| 表格密度 | 默认值 | 可选默认值 | 可覆盖 | UI 偏好 |

### 5.2 推荐读取流程

1.  加载平台配置。
2.  加载当前组织允许覆盖的配置。
3.  加载用户个人偏好。
4.  根据配置类别决定是否允许覆盖。
5.  校验最终配置。
6.  返回前端有效配置。

前端不应直接获得 API Key、数据库密码或 Secret 内容。

## 六、AI 使用量统计设计

本阶段复用 0003 中已经设计的 `ai_usage_records`。

不新增重复的 AI 使用量表。

### 6.1 统计口径

一条 `ai_usage_records` 对应一次真实模型调用。

不能简单理解为：

*   一个业务批次一条。
*   一个 AI Task 一条。
*   一个 Attempt 一条。

一个 Attempt 可能调用模型多次，因此一个 Attempt 可以产生多条 Usage 记录。

示例：

```
AI Task
  └── Attempt 1
        ├── Model Call 1 → Usage 1
        ├── Model Call 2 → Usage 2
        └── Model Call 3 → Usage 3
```

### 6.2 核心统计指标

| 指标 | 统计来源 |
| --- | --- |
| 总请求次数 | Usage 记录数量 |
| 成功调用次数 | 成功 Usage 数量 |
| 失败调用次数 | 失败 Usage 数量 |
| Prompt Token | prompt\_tokens 汇总 |
| Completion Token | completion\_tokens 汇总 |
| Total Token | total\_tokens 汇总 |
| 总费用 | cost\_amount 汇总 |
| 平均响应时间 | latency\_ms 平均值 |
| Provider 使用分布 | provider\_id 分组 |
| 模型使用分布 | model\_config\_id 分组 |
| 组织使用量 | organization\_id 分组 |
| 用户使用量 | user\_id 分组 |
| 场景使用量 | scene 分组 |

### 6.3 ai\_usage\_records 需要核对的字段

由于该表已在 0003 设计，本阶段不重新建表，但必须确保包含以下能力：

| 字段 | 说明 |
| --- | --- |
| `organization_id` | 组织 |
| `user_id` | 发起用户 |
| `task_id` | AI Task |
| `attempt_id` | AI Attempt |
| `provider_id` | Provider |
| `model_config_id` | 模型配置 |
| `scene` | 业务场景 |
| `prompt_tokens` | 输入 Token |
| `completion_tokens` | 输出 Token |
| `total_tokens` | 总 Token |
| `cost_amount` | 费用 |
| `currency` | 币种 |
| `latency_ms` | 响应耗时 |
| `status` | 调用结果 |
| `created_at` | 调用时间 |

如果 0003 已有字段名称或类型与上述核对清单不同，应在全库最终整合时统一，而不是在 0008 重复创建字段。

### 6.4 费用字段规范

费用使用：

`NUMERIC(20, 10)`

不要使用 FLOAT 或 DOUBLE PRECISION 保存费用。

原因：

*   浮点数存在精度误差。
*   费用统计需要准确。
*   不同 Provider 可能使用不同计费精度。

币种使用 ISO 4217 标准代码，例如 USD。

### 6.5 使用量不可变性

AI Usage 应当记录调用时实际发生的数据。

模型价格后续发生变化，不应该重新计算并覆盖历史费用。

如果需要更正费用，应采用追加式调整记录或独立的费用修正机制，而不是直接覆盖历史调用记录。

## 七、审计与配置修改的关联

所有关键配置变更都需要生成审计日志。

示例：

```
组织管理员修改 AI 默认模型
       ↓
更新 organization_settings
       ↓
记录 audit_logs
       ↓
记录修改人、组织、配置键、修改时间
```

建议审计元数据保存：

```
{
  "setting_key": "ai.default_model",
  "changed_fields": [
    "setting_value"
  ],
  "source": "web"
}
```

是否保存修改前后的配置值，需要按敏感级别区分：

*   普通配置：可以记录必要的前后值。
*   敏感配置：只记录发生变更及 Secret 引用，不记录明文。
*   安全配置：应限制审计日志访问权限。

审计日志本身不应通过普通配置接口删除。

## 八、多租户与安全设计

### 8.1 租户隔离

*   `audit_logs` 组织级记录需要明确 organization\_id。
*   平台级操作可以 organization\_id 为 NULL。
*   `organization_settings` 必须关联有效组织。
*   `user_preferences` 归属于用户，不直接归属于组织。
*   `system_settings` 属于平台级数据。
*   `ai_usage_records` 按 organization\_id 统计和隔离。

用户个人偏好跨组织共享，但不得包含组织业务数据或组织权限信息。

### 8.2 权限控制

| 操作 | 权限建议 |
| --- | --- |
| 查看个人偏好 | 用户本人 |
| 修改个人偏好 | 用户本人 |
| 查看组织配置 | 组织授权成员 |
| 修改组织配置 | 组织管理员或指定角色 |
| 查看组织审计日志 | 组织管理员或审计角色 |
| 修改平台配置 | 平台管理员 |
| 查看平台审计日志 | 平台管理员或审计角色 |
| 查看组织 AI 使用量 | 组织授权管理角色 |
| 查看全平台 AI 使用量 | 平台管理员 |

### 8.3 审计数据保留

建议按数据类别制定不同保留策略：

*   安全审计：长期保留，具体期限由部署策略决定。
*   普通业务操作审计：按组织和合规要求保留。
*   AI 使用量：按计费、运营和统计需要保留。
*   调试日志：不应直接作为永久审计记录。

保留策略不应简单通过一个全局删除时间处理。

## 九、风险与设计边界

| 风险 | 处理方案 |
| --- | --- |
| 审计日志无限增长 | 时间分区、归档、保留策略 |
| 审计日志泄漏敏感数据 | 字段白名单和脱敏 |
| 配置 JSON 结构不一致 | 配置 Schema 校验 |
| 组织配置覆盖平台安全配置 | 配置类别和覆盖权限白名单 |
| 用户偏好被错误当成权限 | 分离权限模型 |
| AI 使用量重复统计 | 以真实模型调用为统计单位 |
| 历史费用因价格变化被修改 | 保存调用时费用快照 |
| 删除用户造成审计丢失 | 外键 SET NULL 或用户软删除 |
| 多组织统计数据越权 | 组织上下文校验 |
| Secret 泄漏 | Secret Manager 或加密存储 |

## 十、Alembic 实施顺序

本阶段预计新增 4 张表。

建议实施顺序：

1.  创建 `audit_logs`。
2.  创建 `organization_settings`。
3.  创建 `user_preferences`。
4.  创建 `system_settings`。
5.  添加主键和外键。
6.  添加唯一约束。
7.  添加 CHECK 约束。
8.  添加审计查询索引。
9.  添加组织配置查询索引。
10.  初始化平台默认配置。
11.  初始化用户默认偏好策略。
12.  验证配置读取优先级。
13.  验证审计记录追加式规则。

注意：

*   `ai_usage_records` 不在本迁移中重复创建。
*   如果 0003 中的字段需要调整，应通过最终整合方案处理。
*   初始化配置必须由明确的配置清单提供，不应把示例值直接作为生产环境的强制配置。

## 十一、待冻结业务规则

| 编号 | 待确认事项 | 建议默认方案 |
| --- | --- | --- |
| S01 | 普通管理员是否可以查看完整审计日志？ | 只能查看本组织授权范围 |
| S02 | 审计日志是否允许物理删除？ | 普通业务系统禁止 |
| S03 | 审计数据默认保留多久？ | 由部署策略和合规要求决定 |
| S04 | 组织是否可以自定义 AI 使用额度？ | 允许，但不能突破平台上限 |
| S05 | AI 费用是否按调用时价格记录？ | 是 |
| S06 | 用户偏好是否跨组织共享？ | 是，主题和语言等个人偏好共享 |
| S07 | 是否需要记录配置修改前后的值？ | 普通配置记录必要差异，敏感配置脱敏 |
| S08 | 是否允许用户设置默认项目？ | 允许，但需要校验用户是否有该项目访问权限 |
| S09 | 是否需要用户级 AI 模型配置？ | 第一版不开放 |
| S10 | 客户独立部署是否保留平台级配置概念？ | 保留，作为实例管理员配置 |

## 十二、验收清单

### 表结构

- [ ] 4 张表创建成功。
- [ ] 主键和外键正确。
- [ ] 配置唯一约束正确。
- [ ] 组织级配置具备租户隔离。
- [ ] 用户偏好与组织数据分离。

### 审计日志

- [ ] 登录和退出操作可以审计。
- [ ] 组织成员权限变更可以审计。
- [ ] 需求、测试点、测试用例关键操作可以审计。
- [ ] Prompt 发布和回滚可以审计。
- [ ] 配置修改可以审计。
- [ ] 失败操作可以审计。
- [ ] 普通业务接口无法修改或删除审计日志。
- [ ] 审计日志不包含敏感明文。

### AI 使用量

- [ ] 每次真实模型调用有对应 Usage。
- [ ] 一个 Attempt 可以关联多条 Usage。
- [ ] Token 数量统计正确。
- [ ] 费用统计使用精确数值类型。
- [ ] 历史费用不会随模型价格变化而改变。
- [ ] 支持组织、用户、Provider、模型和场景维度统计。

### 系统配置

- [ ] 平台配置可以正常读取。
- [ ] 组织配置可以覆盖允许覆盖的配置。
- [ ] 用户偏好可以覆盖允许覆盖的配置。
- [ ] 用户不能通过个人偏好覆盖权限或安全配置。
- [ ] Secret 不以明文存储。
- [ ] 配置修改可以追溯修改人和时间。

### 用户偏好

- [ ] 默认主题为 system。
- [ ] Light 模式可以保存。
- [ ] Dark 模式可以保存。
- [ ] System 模式可以恢复跟随系统。
- [ ] 页面刷新后主题保持一致。
- [ ] 用户切换组织不会丢失个人主题偏好。

## 十三、本阶段最终设计结论

0008 阶段新增 4 张表：

1.  `audit_logs`
2.  `organization_settings`
3.  `user_preferences`
4.  `system_settings`

复用前置迁移中的：

*   `ai_usage_records`
*   `ai_providers`
*   `ai_model_configs`

本阶段确定的核心规则：

*   审计日志追加式保存。
*   AI 使用量按真实模型调用记录。
*   历史费用保留调用时数据。
*   配置按平台、组织、用户分层。
*   用户偏好不能覆盖安全、权限和计费配置。
*   用户主题支持 system、light、dark。
*   Secret 不允许明文存储。

**至此，8 个数据库迁移领域的字段级设计全部覆盖，48 张目标表均已进入设计范围。**

---

## 十四、下一阶段：全库数据库设计最终整合审查

下一阶段不再新增业务领域，而是对 0001～0008 进行一次全库级别的最终检查。

重点包括：

1.  48 张表的最终字段清单。
2.  所有 PK、FK、复合 FK 和唯一约束。
3.  所有跨组织关联的租户隔离。
4.  循环外键和迁移依赖处理。
5.  所有状态字段的统一与区分。
6.  索引完整性和查询场景。
7.  删除策略与历史数据保留。
8.  PostgreSQL 类型、CHECK 约束和 JSONB 使用规范。
9.  旧 SQLite 16 张表的迁移映射。
10.  Alembic 0001～0008 的完整依赖顺序。
11.  数据迁移、回滚和验收策略。

最终输出：

**《GameTest-AI V2.0 数据库最终设计基线与 Alembic 迁移实施规范》**

该文档完成后，才进入正式 DDL 编写与数据库实施阶段。

### AUTH-06 审计日志与系统配置 User 外键删除策略同步

- audit_logs.actor_user_id：允许 NULL，FK → users.id，ON DELETE RESTRICT。审计事件保留操作者 UUID；User 逻辑删除时按已确认规则执行受控个人信息脱敏，不删除审计事件或清空 actor_user_id。
- organization_settings.updated_by：允许 NULL，FK → users.id，ON DELETE RESTRICT。
- system_settings.updated_by：允许 NULL，FK → users.id，ON DELETE RESTRICT。
- user_preferences.user_id：NOT NULL，FK → users.id，ON DELETE CASCADE。User 逻辑删除事务中主动删除对应偏好记录；CASCADE 是最终物理删除时的数据库保障。

审计日志整体保留期限仍需另行确定；本次外键策略不意味着永久保留所有原始个人信息。审计脱敏、追加式保护和普通业务账号不得 UPDATE/DELETE 的要求继续适用。

## MERGE-02 补充：审计与系统配置归属

- audit_logs.organization_id 可 NULL 表示平台级审计；task_id 非 NULL 时 CHECK 要求 organization_id 非 NULL，并使用 (organization_id,task_id) → ai_tasks(org,id) 复合 FK。
- audit_logs.actor_user_id 是全局历史 User 引用，RESTRICT；不强制操作者当前仍有组织 Membership。resource_type/resource_id 是多态资源标识，由产生审计记录的业务事务保证组织上下文。
- organization_settings.organization_id NOT NULL → organizations.id，UNIQUE(org,setting_key)；updated_by 是全局 User FK + RESTRICT。
- system_settings 是平台级表，不增加 organization_id；updated_by 是全局 User FK + RESTRICT。
- user_preferences.user_id 是全局 User FK、UNIQUE(user_id)，按既有规则 CASCADE；不作为组织级配置。


### MERGE-02 SQL 约束补充：审计 Task 租户归属

```sql
ALTER TABLE audit_logs
    ADD CONSTRAINT ck_audit_logs_task_requires_organization
    CHECK (task_id IS NULL OR organization_id IS NOT NULL);

ALTER TABLE audit_logs
    ADD CONSTRAINT fk_audit_logs_task_scope
    FOREIGN KEY (organization_id, task_id)
    REFERENCES ai_tasks (organization_id, id)
    ON DELETE RESTRICT;
```

若当前表已存在 `task_id → ai_tasks.id` 单列 FK，应以此复合 FK 替代，避免重复约束。task_id 为空的平台级审计不引用 Task；一旦引用 Task，organization_id 必须同时存在且匹配。actor_user_id 仍是全局 User 历史引用，不要求当前 Membership。
