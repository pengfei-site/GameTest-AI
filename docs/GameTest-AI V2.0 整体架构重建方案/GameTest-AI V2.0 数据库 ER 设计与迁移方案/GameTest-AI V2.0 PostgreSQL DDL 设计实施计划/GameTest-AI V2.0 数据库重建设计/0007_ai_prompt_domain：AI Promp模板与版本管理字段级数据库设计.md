# 0007\_ai\_prompt\_domain：AI Prompt 模板与版本管理字段级数据库设计

**文档状态：** DDL 设计稿  
**前置迁移****：** `0001_identity_organization、0003_ai_plaform_tasks`  
**迁移编号：** `0007_ai_prompt_domain`   
**目标数据库：** PostgreSQL 16+  
**目标表数量：** 4 张

---

## 一、设计目标

本阶段将 AI Prompt 从业务代码中解耦，建立统一的模板管理、版本管理、变量定义和执行快照机制。

需要解决以下问题：

1.  不同 AI 业务场景的 Prompt 分散在代码中，修改和维护成本较高。
2.  Prompt 调整后，难以确认历史任务当时使用的是哪个版本。
3.  不同组织可能需要使用不同的 Prompt 配置。
4.  Prompt 变量缺乏统一定义，容易出现参数缺失、类型不匹配和默认值不一致。
5.  AI 任务重试时，需要保证使用原始执行上下文，避免 Prompt 变化导致重试结果不可追溯。
6.  后续需要支持 Prompt 发布、停用、回滚、预览和审计。

### 1.1 核心设计原则

*   模板主体与 Prompt 版本分离。
*   已发布 Prompt 版本不可直接修改。
*   历史执行必须绑定确定的 Prompt 版本。
*   平台默认模板与组织级模板共存。
*   普通技术重试为每个新 Attempt 创建独立快照行，并复制首次 Attempt 根快照的不可变执行上下文；多个 Attempt 不共享同一快照行。
*   用户主动重新生成时创建新的执行上下文。
*   敏感信息不允许无保护地写入执行快照。
*   Prompt 的修改、发布和回滚不能改变历史任务记录。

## 二、领域表清单

| 序号 | 表名 | 作用 |
| --- | --- | --- |
| 1 | `ai_prompt_templates` | Prompt 模板主体及作用域管理 |
| 2 | `ai_prompt_versions` | Prompt 不可变版本及发布记录 |
| 3 | `ai_prompt_variables` | Prompt 变量定义及参数 Schema |
| 4 | `ai_prompt_execution_snapshots` | AI 执行时的 Prompt 与输入快照 |

### 2.1 表之间的关系

*   一个 Prompt 模板可以拥有多个版本。
*   一个 Prompt 版本可以定义多个变量。
*   一个 Prompt 版本可以被多个执行快照引用。
*   一个 AI Task 可以产生多个 Attempt。
*   每次实际执行需要有可追溯的 Prompt 执行快照。
*   普通技术重试创建新的 Attempt 专属快照行，但复用根快照的 Prompt 版本、规范化输入和有效执行参数，不重新读取模板或重新渲染输入。
*   用户主动重新生成时，创建新的业务执行上下文和快照。

## 三、公共字段规范

本领域组织级数据遵循统一租户规范。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | UUID | 主键 |
| `organization_id` | UUID NULL | 组织 ID；NULL 表示平台级资源 |
| `created_at` | TIMESTAMPTZ | 创建时间 |
| `updated_at` | TIMESTAMPTZ | 更新时间 |

注意：

1.  平台默认模板允许 `organization_id IS NULL`。
2.  组织模板必须具有有效的 `organization_id`。
3.  组织级资源必须经过组织上下文校验。
4.  平台级资源的访问权限由平台管理权限控制。
5.  不应通过简单的 `UNIQUE(organization_id, name)` 处理所有作用域唯一性，因为 PostgreSQL 对 NULL 的唯一性处理需要额外设计。

建议分别使用部分唯一索引：

*   平台模板：`WHERE organization_id IS NULL`
*   组织模板：`WHERE organization_id IS NOT NULL`

## 四、表结构设计

### 4.1 ai\_prompt\_templates

**用途：Prompt 模板主体。**

该表负责管理 Prompt 模板的业务身份、适用场景、所属组织和当前发布版本。

Prompt 的实际内容不直接保存在模板主体中，而是保存在版本表中。

#### 字段设计

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 模板 ID |
| `organization_id` | UUID NULL | FK | 所属组织；NULL 为平台模板 |
| `template_key` | VARCHAR(120) | NOT NULL | 模板唯一业务标识 |
| `name` | VARCHAR(160) | NOT NULL | 模板名称 |
| `description` | TEXT | NULL | 模板说明 |
| `scene` | VARCHAR(80) | NOT NULL | 业务场景 |
| `scope` | VARCHAR(20) | NOT NULL | platform / organization |
| `status` | VARCHAR(20) | NOT NULL | active / disabled / archived |
| `current_published_version_id` | UUID | NULL | 当前发布版本 |
| `created_by` | UUID | NULL | 创建人 |
| `updated_by` | UUID | NULL | 最后修改人 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

#### scene 业务场景枚举

| 值 | 说明 |
| --- | --- |
| `requirement_analysis` | 需求分析 |
| `test_point_generation` | 测试点生成 |
| `test_point_review` | 测试点审核 |
| `test_case_generation` | 测试用例生成 |
| `test_case_review` | 测试用例审核 |
| `test_case_regeneration` | 测试用例重新生成 |

场景采用字符串存储，具体允许值由应用层枚举和数据库 CHECK 约束共同管理。

#### scope 规则

*   `platform`：平台维护的默认模板，`organization_id` 必须为 NULL。
*   `organization`：组织自定义模板，`organization_id` 必须非 NULL。

建议增加 CHECK：

*   platform 与 NULL organization\_id 必须同时成立。
*   organization 与非 NULL organization\_id 必须同时成立。

#### 约束与索引

*   PK：`id`
*   FK：`organization_id → organizations.id`
*   FK：`created_by → users.id`，ON DELETE RESTRICT
*   FK：`updated_by → users.id`，ON DELETE RESTRICT
*   UNIQUE：平台作用域下的 `template_key`
*   UNIQUE：组织作用域下的 `(organization_id, template_key)`
*   INDEX：`(scene, status)`
*   INDEX：`(organization_id, scene, status)`

当前发布版本建议通过复合外键保证版本属于当前模板：

*   `UNIQUE(ai_prompt_versions.template_id, ai_prompt_versions.id)`
*   `FOREIGN KEY (id, current_published_version_id) REFERENCES ai_prompt_versions(template_id, id)`

由于该关系形成模板与版本之间的循环依赖，迁移时需要先创建表，再添加当前版本外键约束。

#### 业务规则

1.  删除模板不应级联删除历史版本和执行快照。
2.  已经被执行快照引用的模板不能物理删除。
3.  模板停用后，不允许创建新的执行快照。
4.  停用模板不影响历史快照的读取。
5.  平台模板与组织模板使用不同的唯一索引范围。
6.  组织模板只能在所属组织范围内使用。

### 4.2 ai\_prompt\_versions

**用途：保存 Prompt 的不可变版本。**

模板主体描述 Prompt 是什么，版本表描述某个时间点实际发布的 Prompt 内容是什么。

#### 字段设计

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 版本 ID |
| `organization_id` | UUID NULL | FK | Prompt 资产所有者作用域；NULL 为平台版本，非 NULL 必须与模板组织一致 |
| `template_id` | UUID | NOT NULL | 所属模板 |
| `version_number` | INTEGER | NOT NULL | 版本序号 |
| `system_prompt` | TEXT | NOT NULL | System Prompt |
| `user_prompt_template` | TEXT | NOT NULL | User Prompt 模板 |
| `output_schema` | JSONB | NULL | 输出 JSON Schema |
| `model_parameters` | JSONB | NOT NULL | 推荐模型参数 |
| `change_summary` | TEXT | NULL | 版本修改说明 |
| `status` | VARCHAR(20) | NOT NULL | draft / published / retired |
| `published_at` | TIMESTAMPTZ | NULL | 发布时间 |
| `published_by` | UUID | NULL | 发布人 |
| `created_by` | UUID | NULL | 创建人 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |

#### model\_parameters 示例

```
{
  "temperature": 0.2,
  "top_p": 0.9,
  "max_tokens": 4096
}
```

说明：

*   参数仅保存业务允许的模型调用参数。
*   实际模型及 Provider 选择仍由 AI 模型配置体系负责。
*   模型参数必须经过应用层校验。
*   不应将 API Key 或其他凭据保存在该字段中。

#### status 规则

| 状态 | 说明 |
| --- | --- |
| `draft` | 草稿，可以修改 |
| `published` | 已发布，可供新任务使用 |
| `retired` | 已停止作为新任务的默认版本 |

建议规则：

*   Draft 可以修改。
*   Published 不允许直接修改。
*   Retired 不允许作为新执行的默认版本。
*   已经产生执行快照的版本不得删除。
*   发布新版本不能覆盖旧版本。

#### 约束与索引

*   PK：`id`
*   FK：`template_id → ai_prompt_templates.id`
*   FK：`organization_id → organizations.id`
*   FK：`created_by → users.id`
*   FK：`published_by → users.id`，ON DELETE RESTRICT
*   UNIQUE：`(template_id, version_number)`
*   UNIQUE：`(template_id, id)`，用于复合外键
*   INDEX：`(template_id, status)`
*   INDEX：`(organization_id, status)`

建议增加复合外键：

`(organization_id, template_id) → ai_prompt_templates(organization_id, id)`

模板表需要提供对应的唯一约束 `(organization_id, id)`。

这样可以避免组织 A 的 Prompt 版本错误关联到组织 B 的模板。

对于平台模板，NULL 作用域的复合外键仍需配合 PostgreSQL 的 NULL 处理策略及应用层作用域检查，不能仅凭普通复合外键认为租户隔离已经完整。

#### 版本不可变规则

版本发布后：

1.  不允许修改 Prompt 正文。
2.  不允许修改输出 Schema。
3.  不允许修改模型参数。
4.  不允许修改版本序号。
5.  不允许通过更新记录实现回滚。
6.  需要调整内容时，创建新版本。

回滚采用重新发布旧版本的方式：

例如：

*   V1 已发布。
*   V2 已发布。
*   当前使用 V2。
*   管理员决定回滚 V1。

回滚后，模板当前发布版本重新指向 V1，不修改 V1 和 V2 的历史内容。

如果未来需要记录发布与回滚操作的完整历史，建议由 `audit_logs` 保存对应操作记录。

### 4.3 ai\_prompt\_variables

**用途：统一管理 Prompt 变量定义。**

变量定义属于具体 Prompt 版本，而不是模板主体。

这样可以保证不同 Prompt 版本可以拥有不同的变量结构，历史执行也能对应当时的参数定义。

#### 字段设计

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 变量 ID |
| `organization_id` | UUID NULL | FK | Prompt 资产所有者作用域；NULL 为平台变量，非 NULL 必须与模板/版本组织一致 |
| `template_id` | UUID | NOT NULL | 模板 ID |
| `prompt_version_id` | UUID | NOT NULL | Prompt 版本 ID |
| `variable_key` | VARCHAR(120) | NOT NULL | 变量名称 |
| `display_name` | VARCHAR(160) | NOT NULL | 显示名称 |
| `data_type` | VARCHAR(30) | NOT NULL | 数据类型 |
| `description` | TEXT | NULL | 变量说明 |
| `is_required` | BOOLEAN | NOT NULL | 是否必填 |
| `default_value` | JSONB | NULL | 默认值 |
| `validation_schema` | JSONB | NULL | 参数校验 Schema |
| `is_sensitive` | BOOLEAN | NOT NULL | 是否敏感变量 |
| `is_active` | BOOLEAN | NOT NULL | 是否启用 |
| `sort_order` | INTEGER | NOT NULL | 显示顺序 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |

#### data\_type 建议值

*   `string`
*   `integer`
*   `number`
*   `boolean`
*   `object`
*   `array`

变量类型需要与 JSON Schema 的类型定义保持一致。

#### 变量示例

| variable\_key | data\_type | required | sensitive | 说明 |
| --- | --- | --- | --- | --- |
| `requirement_content` | string | 是 | 否 | 需求正文 |
| `project_context` | object | 否 | 否 | 项目上下文 |
| `test_point_list` | array | 是 | 否 | 测试点列表 |
| `user_context` | object | 否 | 是 | 可能包含用户敏感信息的上下文 |
| `language` | string | 否 | 否 | 输出语言 |

#### 约束与索引

*   PK：`id`
*   FK：`prompt_version_id → ai_prompt_versions.id`
*   UNIQUE：`(prompt_version_id, variable_key)`
*   INDEX：`(prompt_version_id, is_active)`
*   INDEX：`(organization_id, template_id, prompt_version_id)`

建议使用复合外键：

`(organization_id, template_id, prompt_version_id) → ai_prompt_versions(organization_id, template_id, id)`

以保证变量属于指定模板的指定版本。

#### 变量管理规则

1.  已发布版本的变量定义不可修改。
2.  变量新增或删除通过创建新的 Prompt 版本完成。
3.  必填变量缺失时，不允许创建正式执行快照。
4.  默认值只在变量未提供且允许使用默认值时生效。
5.  敏感变量需要在日志和快照中进行脱敏或排除。
6.  变量校验应在应用层执行，数据库保存结构化 Schema。
7.  变量名称必须与 Prompt 模板中的占位符一致。

### 4.4 ai\_prompt\_execution\_snapshots

**用途：保存一次 AI 执行所使用的 Prompt 和输入上下文快照。**

这是整个 Prompt 领域最重要的追溯表。

它解决的问题是：

即使 Prompt 模板、变量定义、业务数据和模型参数在后续发生变化，也能够明确历史 AI 执行当时使用的配置。

#### 字段设计

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 快照 ID |
| `organization_id` | UUID NOT NULL | FK | 实际执行 Task 所属组织；平台模板执行也必须记录 Task 组织 |
| `ai_task_id` | UUID | NOT NULL | AI Task ID |
| `attempt_id` | UUID | NOT NULL | AI Attempt ID |
| `template_id` | UUID | NOT NULL | Prompt 模板 ID |
| `prompt_version_id` | UUID | NOT NULL | Prompt 版本 ID |
| `source_snapshot_id` | UUID NULL | FK | 首次 Attempt 根快照 ID；根快照自身为 NULL |
| `variable_values` | JSONB | NOT NULL | 脱敏后的变量值 |
| `rendered_prompt_hash` | VARCHAR(128) | NOT NULL | 渲染后 Prompt 摘要 |
| `input_snapshot_hash` | VARCHAR(128) | NOT NULL | 输入快照摘要 |
| `model_config_snapshot` | JSONB | NOT NULL | 实际模型配置快照 |
| `execution_parameters` | JSONB | NOT NULL | 实际执行参数 |
| `redaction_metadata` | JSONB | NOT NULL | 脱敏记录 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |

#### 字段说明

**variable\_values**

保存经过脱敏处理、允许持久化的变量内容。

不应将密码、API Key、访问令牌、个人敏感信息等未经处理地写入该字段。

对于不适合持久化的敏感输入，可以仅保留字段标识、脱敏状态和摘要，不保留原始内容。

**rendered\_prompt\_hash**

用于验证最终渲染 Prompt 是否发生变化。

建议使用 SHA-256 计算。

**input\_snapshot\_hash**

用于验证执行输入是否发生变化。

业务输入快照需要与 AI Task 的输入快照规则保持一致。

**model\_config\_snapshot**

记录实际执行使用的模型信息，例如：

```
{
  "provider_key": "deepseek",
  "model_name": "deepseek-chat",
  "model_config_id": "实际模型配置ID"
}
```

这里仅作为结构示例，实际模型配置仍由 `ai_model_configs` 管理。

**execution\_parameters**

保存本次执行的有效参数，例如：

```
{
  "temperature": 0.2,
  "top_p": 0.9,
  "max_tokens": 4096
}
```

这里保存的是实际执行时使用的参数，而不是模板当前推荐参数。

#### 约束与索引

*   PK：`id`
*   FK：`(organization_id, ai_task_id) → ai_tasks(organization_id, id)`，ON DELETE RESTRICT。
*   FK：`(organization_id, ai_task_id, attempt_id) → ai_task_attempts(organization_id, task_id, id)`，ON DELETE RESTRICT。
*   FK：`template_id → ai_prompt_templates.id`。
*   FK：`(template_id, prompt_version_id) → ai_prompt_versions(template_id, id)`，确保版本属于指定模板。
*   FK：`(organization_id, ai_task_id, source_snapshot_id) → ai_prompt_execution_snapshots(organization_id, ai_task_id, id)`，允许 NULL，ON DELETE RESTRICT。
*   UNIQUE：`attempt_id`，确保一个 Attempt 最多关联一条执行快照。
*   UNIQUE：`(organization_id, ai_task_id, id)`，供同 Task 根快照复合自引用。
*   INDEX：`(ai_task_id, created_at)`、`(organization_id, created_at)`、`(prompt_version_id, created_at)`、`(source_snapshot_id)`。

前置 0003 的 `ai_task_attempts` 必须提供 `UNIQUE (organization_id, task_id, id)`；`ai_tasks` 必须提供 `UNIQUE (organization_id, id)`。快照的 `organization_id` 必须与 AI Task 一致，不能因模板为平台级而置空。

`source_snapshot_id` 对首次 Attempt 根快照必须为 NULL；所有技术重试快照都直接引用同一 Task 的首次 Attempt 根快照。数据库复合外键保证来源快照与当前快照属于同一组织、同一 Task；服务事务/数据库触发器还必须验证来源记录本身是根快照，并验证执行上下文复制一致。平台级模板与组织级快照的模板作用域仍按模板规则单独验证，不能简单依赖 NULL 复合外键。

#### 执行快照不可变规则

1.  快照创建后不允许修改 Prompt 版本。
2.  快照创建后不允许覆盖输入摘要。
3.  快照创建后不允许修改模型参数快照。
4.  一条快照只能归属一个 Attempt；一个 Prompt-managed Attempt 只能有一条快照。
5.  同一 Task 的技术重试不得共享快照行；每个新 Attempt 创建自己的快照行，并复制根快照的不可变执行上下文。
6.  用户主动重新生成必须创建新的执行上下文。

## 五、Prompt 与 AI Task 的关系

本项目已经确认：

*   一个业务批次可以关联多个 AI Task。
*   一个 AI Task 可以有多个 Attempt。
*   技术重试通过 Attempt 管理，不创建新的 AI Task。

Prompt 快照需要遵循这一结构。

### 5.1 普通技术重试（MERGE-01 已统一）

普通技术重试遵循每个 Attempt 一条独立快照记录的模型：

```
AI Task A
  ├── Attempt 1 ── Prompt Snapshot S1 (root, source_snapshot_id = NULL)
  ├── Attempt 2 ── Prompt Snapshot S2 (source_snapshot_id = S1)
  └── Attempt 3 ── Prompt Snapshot S3 (source_snapshot_id = S1)
```

- 每个 Attempt 都有自己的快照关联记录；多个 Attempt 不共享同一快照行。
- S2、S3 复制 S1 的 Prompt 版本、脱敏变量值、规范化输入、渲染 Prompt 哈希、模型配置快照、有效执行参数和脱敏元数据。
- `source_snapshot_id` 始终直接指向首次执行的根快照 S1，不形成 S1→S2→S3 的链式来源。
- 不因为技术重试重新读取当前发布的 Prompt，不重新渲染输入，不重新选择模板或模型参数。
- 每次 Attempt 的请求/响应、状态、错误、耗时和 Usage 独立保存；Usage 仍允许一个 Attempt 多条。
- 如果根快照缺失或上下文哈希/字段校验不一致，拒绝重试，不得静默重建上下文。

这种方式既保留每次 Attempt 的独立执行审计记录，也能通过根快照来源指针证明技术重试使用相同执行上下文。

### 5.2 用户主动重新生成

```
业务批次 A
  ├── AI Task A1
  │     └── Prompt Snapshot S1
  │
  └── AI Task A2
        └── Prompt Snapshot S2
```

用户主动重新生成时：

*   创建新的 AI Task。
*   重新确定 Prompt 版本。
*   重新生成业务输入快照。
*   创建新的 Prompt Execution Snapshot。
*   与原任务保留业务层关联关系。

不得把用户主动重新生成与技术重试混为一谈。

## 六、Prompt 模板选择规则

建议采用以下优先级：

1.  当前组织启用的自定义模板。
2.  平台默认模板。

例如：

组织 A 的测试用例生成：

*   如果组织 A 有启用的 `test_case_generation` 模板，则优先使用组织模板。
*   如果组织 A 没有自定义模板，则使用平台默认模板。
*   如果组织自定义模板停用，则回退到平台默认模板。
*   如果平台默认模板也不可用，则拒绝创建任务并返回明确错误。

模板选择必须在创建 AI Task 或其正式执行上下文时完成，并将选择结果固定到执行快照。

不能在每次技术重试时重新进行模板优先级选择。

## 七、版本发布与回滚生命周期

### 7.1 推荐生命周期

```
创建模板
   ↓
创建 Prompt V1
   ↓
编辑 Draft
   ↓
发布 V1
   ↓
创建 Prompt V2
   ↓
编辑 Draft
   ↓
发布 V2
   ↓
模板当前发布版本指向 V2
   ↓
必要时回滚到 V1
```

### 7.2 发布规则

发布操作建议使用数据库事务：

1.  锁定模板主体记录。
2.  校验当前用户是否具有发布权限。
3.  校验 Prompt 正文。
4.  校验变量定义。
5.  校验输出 JSON Schema。
6.  校验模型参数。
7.  将目标版本设置为 Published。
8.  更新模板的 `current_published_version_id`。
9.  写入审计日志。
10.  提交事务。

避免并发发布造成当前版本指针异常。

### 7.3 历史版本保留

*   不允许物理删除已发布版本。
*   已经被执行快照引用的版本必须保留。
*   停用模板不影响历史任务查询。
*   回滚不改变历史执行记录。
*   Prompt 版本号在模板内递增，不重复使用。

## 八、旧数据库与代码迁移映射

### 8.1 旧库情况

当前旧数据库没有独立的 Prompt 模板、版本和变量管理表。

因此本阶段主要是从旧代码提取 Prompt 定义，建立新的数据库管理机制。

### 8.2 需要提取的旧代码内容

| 旧代码内容 | V2 目标 |
| --- | --- |
| 硬编码 System Prompt | `ai_prompt_versions.system_prompt` |
| 硬编码 User Prompt | `ai_prompt_versions.user_prompt_template` |
| Prompt 占位符 | `ai_prompt_variables.variable_key` |
| 变量默认值 | `default_value` |
| 变量类型与必填校验 | `data_type`、`is_required`、`validation_schema` |
| 输出 JSON Schema | `output_schema` |
| 温度、Token 上限等参数 | `model_parameters` |
| 业务场景 | `ai_prompt_templates.scene` |
| 实际执行输入 | `ai_prompt_execution_snapshots.variable_values` |
| 实际执行参数 | `execution_parameters` |

### 8.3 迁移原则

1.  从真实代码中提取 Prompt，不根据业务名称自行补写旧 Prompt。
2.  识别 Prompt 的实际拼接顺序。
3.  识别变量是否经过预处理、过滤和格式化。
4.  识别输出 Schema 与后续 Python 校验逻辑。
5.  区分默认参数与实际执行参数。
6.  如果旧历史执行没有保存 Prompt 版本，不得伪造历史版本。
7.  对无法确认来源的旧 Prompt，标记为待人工确认。
8.  新系统初始化时创建平台默认 Prompt 模板和初始版本。

### 8.4 旧历史数据处理

旧历史任务如果没有完整保存执行时的 Prompt：

*   不应将当前最新 Prompt 版本冒充为历史执行版本。
*   可以标记为 `legacy_unversioned` 的迁移状态，但该状态应放在独立迁移映射或审计元数据中，而不是伪造一个真实 Prompt 版本。
*   旧任务仍保留原始业务结果。
*   新任务统一使用 Prompt Execution Snapshot。

## 九、多租户与安全设计

### 9.1 租户隔离

*   平台模板：`organization_id IS NULL`。
*   组织模板：`organization_id` 必须为有效组织。
*   组织变量定义继承模板所属组织。
*   执行快照必须与 AI Task、Attempt 的组织一致。
*   组织用户只能查看本组织允许访问的 Prompt。
*   平台模板的修改权限只开放给平台管理员。

### 9.2 敏感数据保护

重点关注：

*   用户输入中可能包含的个人信息。
*   需求文档中的商业机密。
*   API Key、Token、密码等认证信息。
*   业务数据中的账号和身份标识。

建议：

1.  Prompt 变量支持 `is_sensitive`。
2.  快照写入前执行脱敏。
3.  日志不输出完整 Prompt 输入。
4.  Secret 不写入 Prompt 变量表。
5.  对确实需要保留的敏感执行输入，采用独立加密存储方案，并严格控制访问权限。
6.  记录敏感字段是否被脱敏及其处理方式。

### 9.3 权限建议

| 操作 | 建议权限 |
| --- | --- |
| 查看平台模板 | 有权限的组织成员 |
| 修改平台模板 | 平台管理员 |
| 查看组织模板 | 组织内授权成员 |
| 创建组织模板 | 组织管理员或指定角色 |
| 发布组织模板 | 组织管理员或指定角色 |
| 回滚组织模板 | 组织管理员或指定角色 |
| 查看执行快照 | 任务查看权限 + 敏感数据访问权限 |

## 十、风险与设计边界

| 风险 | 处理方式 |
| --- | --- |
| 平台模板与组织模板唯一约束冲突 | 使用部分唯一索引 |
| 模板与版本形成循环外键 | 分阶段建表和添加约束 |
| NULL 组织作用域复合 FK 不足 | 应用层显式校验，必要时使用额外约束 |
| Prompt 发布时并发修改 | 事务锁模板主体 |
| 已发布 Prompt 被修改 | 发布后不可变 |
| 技术重试使用了新 Prompt | 重试复用原始快照 |
| 敏感变量泄漏 | 脱敏、加密和权限控制 |
| 旧历史 Prompt 无法追溯 | 不伪造历史版本 |
| 模板停用影响历史任务 | 历史快照不依赖模板当前状态 |
| 组织模板误关联其他组织 | 复合外键及服务层校验 |

## 十一、Alembic 实施顺序

本阶段预计创建 4 张表。

建议实施顺序：

1.  创建 `ai_prompt_templates`。
2.  创建 `ai_prompt_versions`。
3.  创建 `ai_prompt_variables`。
4.  创建 `ai_prompt_execution_snapshots`。
5.  添加模板与版本之间的复合外键。
6.  添加版本与变量之间的复合外键。
7.  添加 Task、Attempt、Prompt Snapshot 之间的复合外键。
8.  添加部分唯一索引。
9.  添加 CHECK 约束。
10.  创建平台默认 Prompt 初始化数据。
11.  验证历史版本不可变规则。
12.  验证组织隔离规则。

注意：平台默认 Prompt 的初始化内容必须来源于实际确认过的业务 Prompt，不得使用未经确认的示例内容直接作为正式模板。

## 十二、待冻结业务规则

以下事项尚未得到明确确认，当前先采用建议默认方案。

| 编号 | 待确认事项 | 建议默认方案 |
| --- | --- | --- |
| P01 | 组织是否可以直接修改平台默认模板？ | 不允许，组织需要复制为自己的模板 |
| P02 | 平台默认模板升级是否自动影响组织？ | 不自动覆盖组织自定义模板 |
| P03 | 组织是否可以回滚到任意历史版本？ | 允许，但需要发布权限 |
| P04 | Prompt 发布后是否允许修改变量？ | 不允许，创建新版本 |
| P05 | 是否允许预览 Prompt？ | 允许，预览不创建正式 AI Task |
| P06 | Prompt 预览是否记录审计？ | 记录操作人、模板版本和时间，不保存敏感输入 |
| P07 | 历史快照是否保存完整渲染文本？ | 默认保存摘要和脱敏变量；完整文本按安全策略决定 |
| P08 | 平台是否允许组织复制平台模板后独立维护？ | 建议允许，复制后形成组织独立模板 |

这些规则需要在正式 DDL 前冻结。

## 十三、验收清单

### 表结构

- [ ] 4 张表创建成功。
- [ ] 主键、外键和复合外键正确。
- [ ] 平台级与组织级模板唯一约束正确。
- [ ] Prompt 变量只能关联所属版本。
- [ ] 执行快照只能关联所属 Task 和 Attempt。

### Prompt 版本

- [ ] 一个模板可以创建多个版本。
- [ ] Draft 可以修改。
- [ ] Published 不允许修改。
- [ ] 发布新版本不会覆盖旧版本。
- [ ] 回滚只修改当前发布版本指针。
- [ ] 历史执行仍引用原 Prompt 版本。

### 执行快照

- [ ] 新 AI Task 可以创建 Prompt Snapshot。
- [ ] Snapshot 可以关联具体 Attempt。
- [ ] 普通技术重试复用原始快照。
- [ ] 主动重新生成创建新的执行上下文。
- [ ] 模型参数和 Prompt 版本可以追溯。
- [ ] 敏感变量不会以明文形式泄漏。

### 多租户

- [ ] 组织 A 不能访问组织 B 的自定义模板。
- [ ] 组织模板不能错误关联其他组织的 Prompt 版本。
- [ ] 组织执行快照不能关联其他组织的 AI Task。
- [ ] 平台模板只能由授权角色维护。

### 旧数据迁移

- [ ] 已检查旧代码中的全部 Prompt 定义。
- [ ] 已提取变量和输出 Schema。
- [ ] 已核对 Prompt 拼接逻辑。
- [ ] 未伪造旧历史执行版本。
- [ ] 新旧业务执行结果保持可追溯。

## 十四、本阶段最终设计结论

0007 阶段新增 4 张目标表：

1.  `ai_prompt_templates`
2.  `ai_prompt_versions`
3.  `ai_prompt_variables`
4.  `ai_prompt_execution_snapshots`

本阶段确立的核心规则：

*   Prompt 模板与 Prompt 版本分离。
*   已发布 Prompt 版本不可变。
*   平台默认模板和组织自定义模板并存。
*   变量定义绑定具体 Prompt 版本。
*   AI 执行必须保留 Prompt 快照。
*   普通技术重试复用原始执行快照。
*   用户主动重新生成创建新的执行上下文。
*   历史 Prompt 不可追溯时不得伪造。

**本阶段属于数据库设计，不代表已经完成代码实现或 DDL 执行。**

---

## 十五、下一阶段

下一阶段进入：

**0008\_audit\_system\_config：操作审计、AI 使用量与系统配置字段级数据库设计**

预计涉及 4 张表：

1.  `audit_logs`
2.  `organization_settings`
3.  `user_preferences`
4.  `system_settings`

其中 `ai_usage_records`、`ai_providers`、`ai_model_configs` 已在前置迁移中设计，不重复创建。

下一阶段将完成 48 张目标表中的最后一个领域，并对全部 8 个 Alembic 迁移模块进行最终整合检查。

### AUTH-06 AI Prompt 历史操作者外键删除策略同步

以下字段均为允许 NULL 的 User 外键，并统一采用 ON DELETE RESTRICT：
- ai_prompt_templates.created_by
- ai_prompt_templates.updated_by
- ai_prompt_versions.created_by
- ai_prompt_versions.published_by

ai_prompt_templates.created_by 与 updated_by 必须同时出现在全库字段字典；所有四个字段在正式 DDL 中均须明确外键及 ON DELETE RESTRICT。User 逻辑删除后保留已有操作者 UUID。


### MERGE-01 决策补充：事务与数据保护

- 首个 Prompt-managed Attempt 与根快照在同一事务创建；重试 Attempt 与其复制快照在同一事务创建。
- 重试快照必须从根快照复制：`template_id`、`prompt_version_id`、`variable_values`、`rendered_prompt_hash`、`input_snapshot_hash`、`model_config_snapshot`、`execution_parameters`、`redaction_metadata`。
- 复制一致性至少由服务事务校验，并由数据库触发器或等价强制机制保护；不得只依赖调用方约定。
- 快照创建后不可 UPDATE/DELETE；数据库访问权限或触发器须阻止绕过服务层的修改。
- 创建 Attempt、Snapshot、更新 Task 当前 Attempt 指针及 Outbox 入队按 0003 可靠性设计同事务提交。
- 本决策不新增表，0007 仍为 4 张表。

## MERGE-02 补充：Prompt 资产与执行租户作用域

**语义统一：** ai_prompt_templates.organization_id 表示模板所有者作用域（NULL=平台）；ai_prompt_versions.organization_id、ai_prompt_variables.organization_id 必须与模板作用域一致，允许 NULL。ai_prompt_execution_snapshots.organization_id 表示执行 Task 租户，必须 NOT NULL。将版本/变量原有“organization_id NOT NULL、表示执行 Task 组织”的字段说明修正为“允许 NULL、与模板作用域一致”。平台模板版本因此可被多个组织 Task 使用，而执行快照仍归属于实际 Task 组织。

约束：
1. Template scope CHECK 保证 platform ⇔ organization_id IS NULL、organization ⇔ organization_id IS NOT NULL；组织 FK 与平台/组织部分唯一索引保留。
2. Version 保留 template_id 单列 FK；触发器验证 version.organization_id 与 template.organization_id 使用 `IS NOT DISTINCT FROM` 相等。
3. Template.current_published_version_id 使用 (template.id,current_published_version_id) → versions(template_id,id) 复合 FK，后置创建。
4. Variables 以 prompt_version_id 单列 FK 保证版本存在；触发器验证 template_id、version_id 和 organization_id 与版本/模板完全一致。
5. Snapshot organization_id NOT NULL；Task/Attempt/root Snapshot 继续遵循 MERGE-01；template/version 单列 FK + 触发器验证版本属于该模板、模板作用域为平台 NULL 或当前 Snapshot 组织。
6. Prompt 历史引用 RESTRICT。任何平台/组织 NULL 作用域跨表关系均不得依赖默认 MATCH SIMPLE 复合 FK。


### MERGE-02 SQL 约束补充：Snapshot 执行租户与 Prompt 资产一致性

```sql
CREATE OR REPLACE FUNCTION enforce_prompt_snapshot_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_task_org UUID;
    v_template_org UUID;
    v_version_org UUID;
    v_version_template UUID;
BEGIN
    SELECT organization_id INTO v_task_org
      FROM ai_tasks
     WHERE organization_id = NEW.organization_id
       AND id = NEW.ai_task_id
     FOR SHARE;

    IF NOT FOUND OR v_task_org IS DISTINCT FROM NEW.organization_id THEN
        RAISE EXCEPTION 'Prompt Snapshot Task organization mismatch'
            USING ERRCODE = '23514';
    END IF;

    SELECT t.organization_id, v.organization_id, v.template_id
      INTO v_template_org, v_version_org, v_version_template
      FROM ai_prompt_templates t
      JOIN ai_prompt_versions v ON v.id = NEW.prompt_version_id
     WHERE t.id = NEW.template_id
     FOR SHARE OF t, v;

    IF NOT FOUND
       OR v_version_template <> NEW.template_id
       OR v_version_org IS DISTINCT FROM v_template_org
       OR (v_template_org IS NOT NULL AND v_template_org <> NEW.organization_id) THEN
        RAISE EXCEPTION 'Prompt Snapshot template/version is outside execution scope'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_prompt_snapshot_scope
BEFORE INSERT OR UPDATE OF organization_id, ai_task_id, template_id, prompt_version_id
ON ai_prompt_execution_snapshots
FOR EACH ROW EXECUTE FUNCTION enforce_prompt_snapshot_scope();
```

此触发器验证平台模板（模板作用域 NULL）可供组织 Task 使用，组织模板只能由同组织 Task 使用；Prompt Version 必须属于该模板且与模板作用域完全一致。Snapshot 的 Attempt/Task/根快照关系仍由 MERGE-01 复合 FK 和来源一致性触发器负责。

### MERGE-02 SQL 约束补充：Prompt 资产 NULL-safe 作用域

```sql
CREATE OR REPLACE FUNCTION enforce_prompt_version_template_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_template_org UUID;
BEGIN
    SELECT organization_id INTO v_template_org
      FROM ai_prompt_templates
     WHERE id = NEW.template_id
     FOR SHARE;

    IF NOT FOUND OR NEW.organization_id IS DISTINCT FROM v_template_org THEN
        RAISE EXCEPTION 'Prompt version/template scope mismatch'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_prompt_version_template_scope
BEFORE INSERT OR UPDATE OF organization_id, template_id
ON ai_prompt_versions
FOR EACH ROW EXECUTE FUNCTION enforce_prompt_version_template_scope();


CREATE OR REPLACE FUNCTION enforce_prompt_variable_version_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_org UUID;
    v_template UUID;
BEGIN
    SELECT organization_id, template_id INTO v_org, v_template
      FROM ai_prompt_versions
     WHERE id = NEW.prompt_version_id
     FOR SHARE;

    IF NOT FOUND
       OR NEW.organization_id IS DISTINCT FROM v_org
       OR NEW.template_id IS DISTINCT FROM v_template THEN
        RAISE EXCEPTION 'Prompt variable/version/template scope mismatch'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_prompt_variable_version_scope
BEFORE INSERT OR UPDATE OF organization_id, template_id, prompt_version_id
ON ai_prompt_variables
FOR EACH ROW EXECUTE FUNCTION enforce_prompt_variable_version_scope();
```

Prompt Snapshot 另需 BEFORE INSERT 触发器验证：Task.organization_id = Snapshot.organization_id；模板/版本存在且版本属于模板；模板 organization_id 为 NULL 或等于 Snapshot.organization_id。Snapshot 的 Attempt/Task/root 快照复合 FK 继续按 MERGE-01 执行。以上作用域字段在引用后不可原位变更。


### MERGE-02 并发保护：Prompt 资产作用域不可原位迁移

Prompt Template.organization_id 在已有 Version/Execution Snapshot 引用时不得原位变更；Prompt Version 的 organization_id/template_id 在已有 Variable/Snapshot 引用时不得原位变更。相关子表触发器对模板/版本行使用 FOR SHARE 锁，防止并发作用域变更穿透。平台模板升级、组织复制和版本发布规则仍按 PR-01/PR-02 单独处理，不通过修改历史资产作用域实现迁移。