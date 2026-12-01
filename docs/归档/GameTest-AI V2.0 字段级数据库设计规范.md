# GameTest-AI V2.0 字段级数据库设计规范

**文档版本：** V1.0  
**数据库：** PostgreSQL  
**ORM：** SQLAlchemy 2  
**迁移工具：** Alembic  
**设计状态：** 待评审，尚未实施

> 说明：以下是 V2.0 的目标字段设计，不是当前数据库已经存在的字段。字段类型、约束和默认值是建议基线，最终以完整业务评审和迁移验证为准。

---

# 一、数据库通用规范

## 1.1 主键规范

统一采用 UUID 主键。

```
id UUID PRIMARY KEY DEFAULT gen_random_uuid()
```

不再使用旧 SQLite 中混合的 TEXT ID 作为新数据库的统一主键类型。

## 1.2 时间字段规范

统一使用：

```
TIMESTAMPTZ
```

标准公共字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

时间统一按 UTC 存储，前端负责本地时区转换。

## 1.3 组织隔离规范

所有组织级业务表统一增加：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| organization\_id | UUID | 是 | 所属组织 |

每个组织级业务表应具备：

```
UNIQUE (organization_id, id)
```

跨表外键尽量使用：

```
FOREIGN KEY (organization_id, project_id)
REFERENCES projects (organization_id, id)
```

防止不同组织的数据建立错误关联。

## 1.4 JSON 字段规范

原 SQLite 中的 JSON 字符串字段，在 PostgreSQL 中优先使用：

```
JSONB
```

适用场景：

*   AI 分析结果。
*   测试点内容快照。
*   测试用例内容。
*   AI Review 报告。
*   Python 校验报告。
*   生成配置。
*   AI 任务输入和输出快照。

JSONB 中的业务结构仍需通过 Pydantic Schema 校验，不允许将其作为完全无约束的数据容器。

---

# 二、身份与组织领域

## 2.1 users —— 用户表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 用户 ID |
| email | VARCHAR(320) | 是 | 登录邮箱 |
| password\_hash | TEXT | 是 | 密码哈希 |
| display\_name | VARCHAR(100) | 是 | 用户显示名称 |
| avatar\_file\_id | UUID | 否 | 头像文件 |
| status | VARCHAR(20) | 是 | 账号状态 |
| email\_verified\_at | TIMESTAMPTZ | 否 | 邮箱验证时间 |
| last\_login\_at | TIMESTAMPTZ | 否 | 最后登录时间 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |
| deleted\_at | TIMESTAMPTZ | 否 | 软删除时间 |

状态建议：

```
pending_verification
active
suspended
```

约束：

*   邮箱统一规范化后进行唯一性校验。
*   密码仅保存哈希值。
*   用户停用后禁止创建新会话。
*   头像引用文件时需要检查文件所有权或访问授权。

## 2.2 organizations —— 组织表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 组织 ID |
| name | VARCHAR(150) | 是 | 组织名称 |
| slug | VARCHAR(100) | 是 | 组织唯一标识 |
| description | TEXT | 否 | 组织描述 |
| status | VARCHAR(20) | 是 | 组织状态 |
| owner\_user\_id | UUID | 是 | 初始所有者 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |
| deleted\_at | TIMESTAMPTZ | 否 | 软删除时间 |

状态：

```
active
suspended
archived
```

约束：

*   `slug` 全局唯一。
*   `owner_user_id` 关联用户。
*   Owner 必须同时拥有对应组织的 Membership。

## 2.3 memberships —— 组织成员关系表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 成员关系 ID |
| organization\_id | UUID | 是 | 所属组织 |
| user\_id | UUID | 是 | 用户 ID |
| role\_id | UUID | 是 | 角色 ID |
| status | VARCHAR(20) | 是 | 成员状态 |
| invited\_by | UUID | 否 | 邀请人 |
| joined\_at | TIMESTAMPTZ | 否 | 加入时间 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

状态：

```
invited
active
suspended
removed
```

唯一约束：

```
UNIQUE (organization_id, user_id)
```

成员关系是用户访问组织数据的核心依据，不能只通过用户登录状态判断访问权限。

## 2.4 roles —— 角色表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 角色 ID |
| organization\_id | UUID | 否 | 组织 ID，系统预置角色可为空 |
| code | VARCHAR(50) | 是 | 角色编码 |
| name | VARCHAR(100) | 是 | 角色名称 |
| description | TEXT | 否 | 角色说明 |
| is\_system | BOOLEAN | 是 | 是否系统角色 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

第一版预置：

```
owner
admin
test_lead
tester
viewer
```

第一版不开发自定义角色管理界面，但数据库可以预留组织级角色扩展能力。

## 2.5 permissions —— 权限表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 权限 ID |
| code | VARCHAR(100) | 是 | 权限编码 |
| name | VARCHAR(100) | 是 | 权限名称 |
| module | VARCHAR(50) | 是 | 所属模块 |
| description | TEXT | 否 | 权限描述 |

示例：

```
project.read
project.create
project.update
project.delete

requirement.read
requirement.create
requirement.update

test_point.read
test_point.generate
test_point.review

test_case.read
test_case.generate
test_case.approve
test_case.export

member.invite
member.remove
organization.update
```

## 2.6 role\_permissions —— 角色权限关联表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| role\_id | UUID | 是 | 角色 ID |
| permission\_id | UUID | 是 | 权限 ID |

主键：

```
PRIMARY KEY (role_id, permission_id)
```

## 2.7 user\_sessions —— 登录会话表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 会话 ID |
| user\_id | UUID | 是 | 用户 ID |
| token\_hash | TEXT | 是 | 会话令牌哈希 |
| user\_agent | TEXT | 否 | 浏览器信息 |
| ip\_address | INET | 否 | 登录 IP |
| expires\_at | TIMESTAMPTZ | 是 | 过期时间 |
| revoked\_at | TIMESTAMPTZ | 否 | 撤销时间 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| last\_used\_at | TIMESTAMPTZ | 否 | 最后使用时间 |

注意：

*   不保存明文 Refresh Token。
*   退出登录时撤销当前会话。
*   密码修改后可以撤销其他会话。
*   组织成员被移除后，组织访问必须立即失效，即使用户仍有有效登录会话。

## 2.8 邮箱验证与密码重置

建议分别建立：

`email_verification_tokens`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 记录 ID |
| user\_id | UUID | 是 | 用户 ID |
| token\_hash | TEXT | 是 | 令牌哈希 |
| expires\_at | TIMESTAMPTZ | 是 | 过期时间 |
| consumed\_at | TIMESTAMPTZ | 否 | 使用时间 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

`password_reset_tokens`

字段结构与邮箱验证令牌类似，但用于密码重置。

令牌应设置有效期、单次使用和撤销机制。

---

# 三、项目与需求领域

## 3.1 projects —— 游戏项目表

从旧项目 `projects` 迁移。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 项目 ID |
| organization\_id | UUID | 是 | 所属组织 |
| name | VARCHAR(150) | 是 | 项目名称 |
| description | TEXT | 否 | 项目描述 |
| status | VARCHAR(20) | 是 | 项目状态 |
| created\_by | UUID | 是 | 创建人 |
| updated\_by | UUID | 否 | 最后修改人 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |
| archived\_at | TIMESTAMPTZ | 否 | 归档时间 |

状态：

```
active
archived
```

约束：

```
UNIQUE (organization_id, id)
```

索引：

```
CREATE INDEX idx_projects_org_status
ON projects (organization_id, status);
```

## 3.2 requirement\_documents —— 需求文档主体表

从旧 `documents` 中拆分出来。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 文档 ID |
| organization\_id | UUID | 是 | 所属组织 |
| project\_id | UUID | 是 | 所属项目 |
| document\_key | VARCHAR(150) | 是 | 文档业务标识 |
| document\_name | VARCHAR(255) | 是 | 文档名称 |
| status | VARCHAR(20) | 是 | 文档状态 |
| created\_by | UUID | 是 | 创建人 |
| updated\_by | UUID | 否 | 修改人 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |
| deleted\_at | TIMESTAMPTZ | 否 | 删除时间 |

建议状态：

```
active
archived
deleted
```

约束：

```
UNIQUE (organization_id, id)
UNIQUE (organization_id, project_id, document_key)
```

## 3.3 requirement\_document\_versions —— 需求文档版本表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 版本 ID |
| organization\_id | UUID | 是 | 所属组织 |
| document\_id | UUID | 是 | 文档主体 ID |
| version\_no | INTEGER | 是 | 版本号 |
| file\_id | UUID | 否 | 对应存储文件 |
| file\_type | VARCHAR(50) | 是 | 文件类型 |
| object\_key | TEXT | 否 | 对象存储 Key |
| file\_hash | VARCHAR(128) | 否 | 文件 Hash |
| file\_size | BIGINT | 否 | 文件大小 |
| page\_count | INTEGER | 否 | 页数 |
| char\_count | INTEGER | 否 | 字符数量 |
| parsed\_content | TEXT | 否 | 解析后的文本 |
| is\_active | BOOLEAN | 是 | 是否当前有效版本 |
| created\_by | UUID | 是 | 上传人 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

约束：

```
UNIQUE (organization_id, id)
UNIQUE (organization_id, document_id, version_no)
```

一个文档可以拥有多个版本，但同一文档同一时间只能有一个有效版本。

建议使用部分唯一索引实现：

```
CREATE UNIQUE INDEX idx_document_active_version
ON requirement_document_versions (organization_id, document_id)
WHERE is_active = TRUE;
```

版本内容原则上不可覆盖。新内容应生成新版本。

## 3.4 requirement\_analyses —— 需求分析记录表

从旧 `requirement_analyses` 迁移。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 分析 ID |
| organization\_id | UUID | 是 | 所属组织 |
| project\_id | UUID | 是 | 所属项目 |
| document\_version\_id | UUID | 是 | 需求文档版本 |
| ai\_task\_id | UUID | 否 | 关联 AI 任务 |
| module | VARCHAR(150) | 是 | 分析模块 |
| summary | TEXT | 否 | 分析摘要 |
| analysis\_data | JSONB | 是 | 完整结构化分析 |
| is\_active | BOOLEAN | 是 | 是否当前有效分析 |
| created\_by | UUID | 否 | 发起人 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

关键要求：

*   分析结果必须绑定精确的文档版本。
*   不能只关联文档主体。
*   历史分析结果不可覆盖。
*   `analysis_data` 应有明确 Pydantic Schema。

## 3.5 requirement\_question\_resolutions —— 需求问题确认表

从旧 `requirement_analysis_question_resolutions` 迁移。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 记录 ID |
| organization\_id | UUID | 是 | 所属组织 |
| analysis\_id | UUID | 是 | 分析 ID |
| question\_id | VARCHAR(150) | 是 | 问题业务 ID |
| status | VARCHAR(20) | 是 | 确认状态 |
| resolution | TEXT | 是 | 确认或修改后的结果 |
| comment | TEXT | 否 | 处理说明 |
| resolved\_by | UUID | 否 | 处理人 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

状态：

```
pending
confirmed
modified
```

唯一约束：

```
UNIQUE (organization_id, analysis_id, question_id)
```

---

# 四、AI 任务领域

## 4.1 ai\_providers —— AI 服务商表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | Provider ID |
| organization\_id | UUID | 否 | 所属组织，平台级配置可为空 |
| provider\_code | VARCHAR(50) | 是 | 服务商编码 |
| display\_name | VARCHAR(100) | 是 | 展示名称 |
| status | VARCHAR(20) | 是 | 状态 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

示例：

```
deepseek
openai
openai_compatible
```

## 4.2 ai\_model\_configs —— AI 模型配置表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 配置 ID |
| organization\_id | UUID | 否 | 组织 ID |
| provider\_id | UUID | 是 | 服务商 ID |
| model\_name | VARCHAR(150) | 是 | 模型名称 |
| endpoint | TEXT | 否 | API Endpoint |
| encrypted\_api\_key | TEXT | 否 | 加密后的 API Key |
| temperature | NUMERIC(4,3) | 否 | 温度参数 |
| max\_tokens | INTEGER | 否 | 最大输出 Token |
| is\_default | BOOLEAN | 是 | 是否默认模型 |
| status | VARCHAR(20) | 是 | 配置状态 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

注意：

*   密钥必须加密。
*   密钥不能返回给前端。
*   不同组织之间不能访问彼此的模型配置。
*   SaaS 平台级模型配置与组织级配置需要明确优先级。

## 4.3 ai\_tasks —— AI 任务主表

统一替代旧 `requirement_analysis_jobs` 的任务管理职责。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 任务 ID |
| organization\_id | UUID | 是 | 所属组织 |
| created\_by | UUID | 是 | 创建人 |
| task\_type | VARCHAR(50) | 是 | 任务类型 |
| status | VARCHAR(20) | 是 | 任务状态 |
| idempotency\_key | VARCHAR(150) | 否 | 幂等键 |
| input\_snapshot | JSONB | 是 | 任务输入快照 |
| result\_snapshot | JSONB | 否 | 任务结果快照 |
| error\_code | VARCHAR(100) | 否 | 错误编码 |
| error\_message | TEXT | 否 | 错误信息 |
| progress\_percent | SMALLINT | 是 | 当前进度 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| queued\_at | TIMESTAMPTZ | 否 | 入队时间 |
| started\_at | TIMESTAMPTZ | 否 | 开始时间 |
| finished\_at | TIMESTAMPTZ | 否 | 结束时间 |
| canceled\_at | TIMESTAMPTZ | 否 | 取消时间 |

任务类型：

```
requirement_analysis
test_point_generation
test_case_generation
test_case_review
quality_recheck
```

任务状态：

```
pending
queued
running
succeeded
failed
canceled
```

约束建议：

```
CHECK (progress_percent BETWEEN 0 AND 100)
```

任务幂等性应结合组织和任务类型设计，不应只依赖随机 UUID。

## 4.4 ai\_task\_attempts —— AI 任务执行记录

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 执行记录 ID |
| organization\_id | UUID | 是 | 所属组织 |
| task\_id | UUID | 是 | 任务 ID |
| attempt\_no | INTEGER | 是 | 执行次数 |
| status | VARCHAR(20) | 是 | 执行状态 |
| provider\_code | VARCHAR(50) | 否 | 服务商 |
| model\_name | VARCHAR(150) | 否 | 模型 |
| error\_code | VARCHAR(100) | 否 | 错误编码 |
| error\_message | TEXT | 否 | 错误信息 |
| started\_at | TIMESTAMPTZ | 否 | 开始时间 |
| finished\_at | TIMESTAMPTZ | 否 | 结束时间 |

唯一约束：

```
UNIQUE (organization_id, task_id, attempt_no)
```

## 4.5 ai\_task\_events —— AI 任务事件表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 事件 ID |
| organization\_id | UUID | 是 | 所属组织 |
| task\_id | UUID | 是 | 任务 ID |
| event\_type | VARCHAR(50) | 是 | 事件类型 |
| event\_data | JSONB | 是 | 事件数据 |
| created\_at | TIMESTAMPTZ | 是 | 事件时间 |

事件示例：

```
task_queued
task_started
progress_updated
provider_called
validation_started
validation_completed
task_succeeded
task_failed
task_canceled
```

事件记录用于恢复任务进度和审计，不应只依赖 SSE 连接状态。

## 4.6 ai\_usage\_records —— AI 使用量记录表

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 记录 ID |
| organization\_id | UUID | 是 | 所属组织 |
| task\_id | UUID | 是 | 任务 ID |
| attempt\_id | UUID | 否 | 执行记录 ID |
| provider\_code | VARCHAR(50) | 是 | 服务商 |
| model\_name | VARCHAR(150) | 是 | 模型 |
| input\_tokens | BIGINT | 是 | 输入 Token |
| output\_tokens | BIGINT | 是 | 输出 Token |
| total\_tokens | BIGINT | 是 | 总 Token |
| estimated\_cost | NUMERIC(18,8) | 否 | 估算费用 |
| currency | VARCHAR(10) | 否 | 货币单位 |
| created\_at | TIMESTAMPTZ | 是 | 记录时间 |

Token 和费用统计必须区分模型真实返回值与平台估算值。

---

# 五、测试点领域

## 5.1 test\_point\_batches —— 测试点生成批次

从旧 `generation_batches` 迁移。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 批次 ID |
| organization\_id | UUID | 是 | 所属组织 |
| project\_id | UUID | 是 | 项目 ID |
| requirement\_analysis\_id | UUID | 是 | 需求分析 ID |
| ai\_task\_id | UUID | 否 | AI 任务 ID |
| validation\_report | JSONB | 否 | Python 校验报告 |
| review\_report | JSONB | 否 | AI Review 报告 |
| final\_status | VARCHAR(50) | 是 | 最终质量状态 |
| batch\_status | VARCHAR(20) | 是 | 批次有效状态 |
| generated\_at | TIMESTAMPTZ | 是 | 生成时间 |
| created\_by | UUID | 否 | 发起人 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

`final_status` 保留原有业务语义：

```
ready_for_manual_review
needs_manual_review
review_failed
validation_failed
```

`batch_status`：

```
effective
obsolete
```

两个字段职责不同，不应合并。

## 5.2 test\_points —— 测试点表

从旧 `test_points` 迁移。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 测试点 ID |
| organization\_id | UUID | 是 | 所属组织 |
| batch\_id | UUID | 是 | 生成批次 |
| point\_id | VARCHAR(100) | 是 | 业务编号 |
| original\_content | TEXT | 是 | 原始内容 |
| current\_content | TEXT | 是 | 当前内容 |
| ai\_review\_status | VARCHAR(30) | 是 | AI 审查状态 |
| manual\_review\_status | VARCHAR(30) | 是 | 人工审核状态 |
| manual\_comment | TEXT | 否 | 人工审核说明 |
| reviewed\_by | UUID | 否 | 审核人 |
| reviewed\_at | TIMESTAMPTZ | 否 | 审核时间 |
| is\_deleted | BOOLEAN | 是 | 是否删除 |
| deleted\_at | TIMESTAMPTZ | 否 | 删除时间 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

AI 审查状态：

```
not_reviewed
approved
needs_review
```

人工审核状态：

```
pending
approved
rejected
```

唯一约束：

```
UNIQUE (organization_id, batch_id, point_id)
```

## 5.3 test\_point\_histories —— 测试点操作历史

从旧 `test_point_history` 迁移。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 历史记录 ID |
| organization\_id | UUID | 是 | 所属组织 |
| test\_point\_id | UUID | 是 | 测试点 ID |
| batch\_id | UUID | 是 | 批次 ID |
| action\_type | VARCHAR(30) | 是 | 操作类型 |
| before\_data | JSONB | 否 | 操作前数据 |
| after\_data | JSONB | 否 | 操作后数据 |
| comment | TEXT | 否 | 操作说明 |
| operated\_by | UUID | 否 | 操作人 |
| created\_at | TIMESTAMPTZ | 是 | 操作时间 |

操作类型保留：

```
created
edited
approved
rejected
deleted
restored
batch_approved
batch_rejected
```

历史记录采用追加模式，不允许修改已经产生的历史记录。

---

# 六、索引设计原则

第一版需要建立以下主要索引：

| 表 | 索引字段 | 用途 |
| --- | --- | --- |
| users | email | 登录查询 |
| memberships | organization\_id, user\_id | 成员关系查询 |
| projects | organization\_id, status | 项目列表 |
| requirement\_documents | organization\_id, project\_id | 文档列表 |
| requirement\_document\_versions | organization\_id, document\_id, version\_no | 版本查询 |
| requirement\_analyses | organization\_id, document\_version\_id | 分析记录 |
| ai\_tasks | organization\_id, status, created\_at | 任务中心 |
| ai\_task\_events | task\_id, created\_at | 进度事件 |
| test\_point\_batches | organization\_id, project\_id | 批次列表 |
| test\_points | organization\_id, batch\_id | 测试点列表 |
| test\_point\_histories | test\_point\_id, created\_at | 历史查询 |

索引应结合真实查询频率和执行计划逐步调整，不能为了字段齐全而给所有列添加索引。

---

# 七、当前设计需要特别注意的地方

## 7.1 AI 任务与业务批次不是同一个实体

例如一次测试用例生成：

```
AI Task
  |
  |--- 执行状态
  |--- 重试记录
  |--- Token 统计
  |--- 任务事件
  |
  |--- Test Case Generation Batch
          |
          |--- 生成的候选用例
```

AI 任务负责执行过程，业务批次负责业务结果。

## 7.2 需求分析必须绑定文档版本

不能只绑定 `document_id`。

否则同一文档后续上传新版本，旧分析结果将无法准确追溯原始内容。

## 7.3 组织隔离必须覆盖所有业务关联

不仅需要：

```
organization_id
```

还要保证外键关联双方的组织一致。

## 7.4 历史数据不能伪造

旧项目没有记录创建人、审核人或模型调用信息的地方：

*   新字段允许 NULL。
*   原始记录继续保留。
*   不能把所有历史操作人伪装成当前迁移用户。
*   无法还原的 Token 统计不补造。

---

# 八、下一轮设计范围

本次完成了基础字段字典，接下来还需要补齐剩余两个重要领域：

**A. 测试用例完整字段设计**

*   test\_case\_generation\_batches
*   test\_case\_batch\_points
*   test\_case\_candidates
*   test\_case\_versions
*   test\_case\_validations
*   test\_case\_review\_records
*   test\_case\_manual\_reviews
*   test\_case\_review\_confirmations

**B. 文件、Prompt、审计与系统配置**

*   stored\_files
*   ai\_prompt\_templates
*   ai\_prompt\_versions
*   audit\_logs
*   organization\_settings
*   user\_preferences

完成之后，再统一输出：

1.  完整数据库 ER 图。
2.  完整数据字典。
3.  PostgreSQL 建表约束清单。
4.  Alembic 迁移顺序。
5.  旧 SQLite 到 PostgreSQL 的字段映射表。

**本阶段验收标准：** 所有核心业务实体的字段、关联、组织边界和历史追溯规则都已经明确，后端开发不需要再临时决定数据库结构。