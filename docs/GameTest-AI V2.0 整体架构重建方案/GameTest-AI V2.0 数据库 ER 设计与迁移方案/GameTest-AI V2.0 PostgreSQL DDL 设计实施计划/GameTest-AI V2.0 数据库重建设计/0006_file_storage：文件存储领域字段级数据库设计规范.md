# 0006\_file\_storage：文件存储领域字段级数据库设计规范

**文档状态：** DDL 设计稿  
**迁移编号：** `0006_file_storage`  
**目标数据库：** PostgreSQL 16+  
**目标表数量：** 4 张

---

## 一、设计目标

文件存储领域负责管理 GameTest-AI 中所有上传文件、源文件、解析文件及业务附件。

当前业务涉及的文件类型主要包括：

*   需求文档源文件；
*   Word、PDF、Excel 等上传文档；
*   需求文档解析产生的内容；
*   测试用例导入文件；
*   后续可能扩展的图片、压缩包及其他附件。

V2.0 需要解决以下问题：

1.  文件元数据与实际二进制内容分离。
2.  支持本地文件系统、MinIO、S3 兼容对象存储。
3.  文件可以被多个业务对象引用。
4.  文件与组织之间保持明确的租户隔离。
5.  文件删除不能误删仍被业务对象使用的文件。
6.  文件存储位置可以迁移，而不影响业务表中的文件引用。
7.  旧数据库中的文件路径、哈希、解析内容等信息能够安全迁移。
8.  独立部署与 SaaS 使用同一套文件管理模型。

### 1.1 核心设计原则

**文件元数据与物理存储分离**

业务表只引用文件 ID，不直接保存服务器绝对路径。

**文件存储后端可切换**

通过存储对象记录和存储配置支持不同后端。

**文件关联独立管理**

业务对象与文件之间通过附件关系建立关联，不在多个业务表中重复存储文件路径。

**文件生命周期独立**

文件上传、使用、解除关联、删除和物理清理分别管理。

**组织隔离**

组织级文件必须具备 `organization_id`，不能通过猜测文件 ID 或直接访问对象存储路径绕过权限检查。

---

## 二、领域表清单

本领域共设计 4 张目标表。

| 序号 | 表名 | 表说明 |
| --- | --- | --- |
| 1 | `stored_files` | 文件元数据及业务生命周期 |
| 2 | `file_storage_objects` | 文件实际物理存储对象 |
| 3 | `file_attachments` | 文件与业务对象之间的关联 |
| 4 | `file_storage_configs` | 文件存储后端配置 |

### 2.1 四张表的职责划分

| 表 | 管理内容 | 不负责的内容 |
| --- | --- | --- |
| `stored_files` | 文件身份、名称、类型、哈希、大小、状态 | 物理存储路径 |
| `file_storage_objects` | 存储后端、Bucket、Object Key、存储状态 | 文件业务含义 |
| `file_attachments` | 文件关联到哪个业务对象 | 文件二进制内容 |
| `file_storage_configs` | 存储后端连接和配置 | 具体文件记录 |

### 2.2 表关系

```
file_storage_configs
        │
        │ 1:N
        ▼
file_storage_objects
        ▲
        │ 1:N
        │
stored_files
        │
        │ 1:N
        ▼
file_attachments
        │
        ▼
业务对象
```

一个逻辑文件可以对应一个或多个物理存储对象，例如迁移过程中同时保留旧存储和新存储副本。

一个逻辑文件也可以被多个业务对象引用。

---

## 三、公共字段与数据库规范

### 3.1 公共字段

组织级文件数据统一包含：

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PRIMARY KEY | 记录唯一标识 |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

平台级存储配置可以采用 `organization_id IS NULL` 的方式表示平台默认配置，但必须明确配置作用域，不能简单依赖普通复合外键处理 NULL。

### 3.2 文件哈希规范

建议使用 SHA-256 计算文件内容哈希。

哈希用于：

*   文件完整性校验；
*   文件重复识别；
*   上传后完整性验证；
*   存储迁移前后校验；
*   文件损坏检测。

不能仅依靠文件名和文件大小判断两个文件是否相同。

### 3.3 文件名规范

文件名称需要区分：

*   原始文件名；
*   系统生成的存储名称；
*   对象存储 Key。

原始文件名仅用于业务展示，不能直接作为物理存储路径。

### 3.4 文件大小规范

文件大小使用 `BIGINT` 保存字节数，避免较大文件出现整数范围问题。

---

## 四、文件元数据表

### 4.1 表名

`stored_files`

### 4.2 表职责

保存文件的业务元数据和生命周期状态。

该表代表一个逻辑文件，不负责保存实际文件二进制内容。

业务模块需要引用文件时，只引用 `stored_files.id`。

### 4.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 文件 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `original_name` | VARCHAR(500) | NOT NULL | 原始文件名 |
| `display_name` | VARCHAR(500) | NULL | 展示名称 |
| `extension` | VARCHAR(32) | NULL | 文件扩展名 |
| `mime_type` | VARCHAR(150) | NULL | MIME 类型 |
| `file_category` | VARCHAR(40) | NOT NULL | 文件分类 |
| `file_size` | BIGINT | NOT NULL | 文件大小，单位字节 |
| `sha256_hash` | VARCHAR(64) | NOT NULL | SHA-256 哈希 |
| `status` | VARCHAR(32) | NOT NULL | 文件生命周期状态 |
| `upload_source` | VARCHAR(40) | NOT NULL | 文件上传来源 |
| `uploaded_by` | UUID | NULL | 上传用户 |
| `metadata` | JSONB | NOT NULL | 文件扩展元数据 |
| `deleted_at` | TIMESTAMPTZ | NULL | 进入 pending_delete 的时间；物理清理完成后保留作审计时间 |
| `delete_grace_period_seconds` | INTEGER | NULL | 本次删除请求采用的延迟秒数快照；pending_delete 时必填，配置变更不回写 |
| `physical_delete_after` | TIMESTAMPTZ | NULL | 最早允许开始物理清理的绝对时间，按删除请求时的配置快照计算 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

### 4.4 file\_category 类型

| 类型 | 说明 |
| --- | --- |
| `requirement_document` | 需求文档 |
| `test_case_import` | 测试用例导入文件 |
| `image` | 图片文件 |
| `attachment` | 普通附件 |
| `other` | 其他文件 |

文件分类属于业务分类，不应直接由 MIME 类型推断。

### 4.5 status 状态设计

| 状态 | 说明 |
| --- | --- |
| `uploading` | 上传中 |
| `available` | 文件可用 |
| `processing` | 文件正在处理 |
| `failed` | 文件处理或存储失败 |
| `pending_delete` | 等待删除 |
| `deleted` | 已完成逻辑删除 |

物理文件是否存在、是否可访问，还需要结合 `file_storage_objects.status` 判断。

### 4.6 upload\_source 类型

| 类型 | 说明 |
| --- | --- |
| `user_upload` | 用户上传 |
| `system_generated` | 系统生成 |
| `migration` | 历史数据迁移 |
| `external_import` | 外部导入 |

### 4.7 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   外键：`organization_id` 关联 `organizations.id`。
*   外键：`uploaded_by` 关联 `users.id`，采用 `ON DELETE RESTRICT`。
*   复合唯一约束：`UNIQUE (organization_id, id)`。
*   检查约束：`file_size >= 0`。
*   检查约束：`delete_grace_period_seconds IS NULL OR delete_grace_period_seconds > 0`。
*   状态约束：`pending_delete` 必须同时具有 `deleted_at`、`delete_grace_period_seconds` 和 `physical_delete_after`；`available` 不得保留待删除期限字段。
*   检查约束：`sha256_hash` 必须符合 SHA-256 十六进制格式。
*   检查约束：`status` 必须属于规定状态集合。
*   检查约束：`file_category` 必须属于规定分类。

### 4.8 索引设计

*   `idx_stored_files_org_created`：`(organization_id, created_at DESC)`。
*   `idx_stored_files_org_status`：`(organization_id, status)`。
*   `idx_stored_files_org_hash`：`(organization_id, sha256_hash)`。
*   `idx_stored_files_org_category`：`(organization_id, file_category)`。

### 4.9 业务规则

1.  文件创建后先处于 `uploading` 状态。
2.  文件上传完成并通过完整性校验后，才能变为 `available`。
3.  文件上传失败时，应记录失败原因，不能将失败文件标记为可用。
4.  文件逻辑删除后，不能再创建新的业务附件关联。
5.  只有不存在有效业务引用且满足删除条件时，才能进行物理清理。
6.  原始文件名不能作为服务器文件路径。
7.  同组织内是否允许相同 SHA-256 的文件共用物理对象，需要在存储实现阶段明确。

---

## 五、物理存储对象表

### 5.1 表名

`file_storage_objects`

### 5.2 表职责

保存逻辑文件在具体存储后端中的物理存储信息。

一个 `stored_files` 记录可以对应多个存储对象，例如：

*   本地存储副本；
*   MinIO 副本；
*   S3 兼容存储副本；
*   存储迁移期间的新旧副本。

该表将文件业务身份与物理存储位置分离。

### 5.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 存储对象 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `file_id` | UUID | NOT NULL | 逻辑文件 ID |
| `storage_config_id` | UUID | NOT NULL | 存储配置 ID |
| `storage_provider` | VARCHAR(32) | NOT NULL | 存储后端类型 |
| `bucket_name` | VARCHAR(255) | NULL | Bucket 名称 |
| `object_key` | VARCHAR(1024) | NOT NULL | 对象存储 Key |
| `object_version` | VARCHAR(255) | NULL | 对象版本标识 |
| `is_primary` | BOOLEAN | NOT NULL DEFAULT FALSE | 是否为主要存储对象 |
| `status` | VARCHAR(24) | NOT NULL | 存储对象状态 |
| `stored_size` | BIGINT | NULL | 实际存储大小 |
| `stored_hash` | VARCHAR(64) | NULL | 存储对象哈希 |
| `verified_at` | TIMESTAMPTZ | NULL | 最近一次完整性校验时间 |
| `delete_attempt_count` | INTEGER | NOT NULL DEFAULT 0 | 该物理对象累计删除尝试次数 |
| `delete_next_retry_at` | TIMESTAMPTZ | NULL | 下次允许尝试删除或解除阻塞的时间 |
| `delete_last_error` | TEXT | NULL | 最近一次物理删除失败原因摘要 |
| `delete_lease_until` | TIMESTAMPTZ | NULL | deleting 状态的租约截止时间，用于回收崩溃 Worker 的任务 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

### 5.4 storage\_provider 类型

| 类型 | 说明 |
| --- | --- |
| `local` | 本地文件系统 |
| `minio` | MinIO |
| `s3` | S3 兼容对象存储 |

未来如果增加其他后端，应通过统一存储接口扩展，不应在业务模块中写入大量存储厂商判断逻辑。

### 5.5 status 状态设计

| 状态 | 说明 |
| --- | --- |
| `pending` | 等待写入 |
| `available` | 存储对象可用 |
| `uploading` | 正在上传 |
| `failed` | 上传或验证失败 |
| `delete_failed` | 物理删除失败，等待重试 |
| `migrating` | 存储迁移中 |
| `deleting` | 正在删除 |
| `deleted` | 已删除 |

### 5.6 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   复合外键：`(organization_id, file_id)` 引用 `stored_files(organization_id, id)`。
*   外键：`storage_config_id` 关联 `file_storage_configs.id`。
*   复合唯一约束：`UNIQUE (organization_id, file_id, id)`。
*   唯一约束：`UNIQUE (storage_config_id, bucket_name, object_key)`。
*   检查约束：`stored_size >= 0`，允许 NULL。
*   检查约束：`status` 必须属于规定状态集合，包含 `delete_failed`。
*   检查约束：`delete_attempt_count >= 0`。
*   同一个逻辑文件在同一个组织内只能有一个有效主要存储对象。

主要存储对象约束建议使用部分唯一索引，并在索引条件中排除已删除对象。

### 5.7 索引设计

*   `idx_storage_objects_file`：`(organization_id, file_id)`。
*   `idx_storage_objects_config`：`(storage_config_id, status)`。
*   `idx_storage_objects_status`：`(organization_id, status)`。
*   `idx_storage_objects_delete_retry`：`(status, delete_next_retry_at, delete_lease_until)`，供清理 Worker 领取到期或租约过期的删除任务。
*   `idx_storage_objects_primary`：针对有效主要存储对象建立部分唯一索引。

### 5.8 业务规则

1.  `object_key` 必须由系统生成，不能直接使用用户原始文件名。
2.  数据库不保存需要长期有效的公开访问 URL。
3.  下载文件时由后端完成权限验证，再生成短期有效的访问地址或执行文件流转。
4.  文件迁移过程中允许同一个逻辑文件存在多个物理存储对象。
5.  迁移完成并校验成功后，再切换主要存储对象。
6.  原存储对象应在确认新对象完整可用后才能删除。
7.  物理存储对象删除不能直接删除 `stored_files` 元数据。

---

## 六、文件业务关联表

### 6.1 表名

`file_attachments`

### 6.2 表职责

记录文件与业务对象之间的关联关系。

例如：

*   需求文档与上传源文件；
*   需求文档版本与源文件；
*   项目与附件；
*   测试用例批次与导入文件。

通过独立关联表，可以避免每一个业务表都重复保存文件路径和存储信息。

### 6.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 附件关联 ID |
| `organization_id` | UUID | NOT NULL | 所属组织 |
| `file_id` | UUID | NOT NULL | 文件 ID |
| `resource_type` | VARCHAR(48) | NOT NULL | 业务对象类型 |
| `resource_id` | UUID | NOT NULL | 业务对象 ID |
| `attachment_role` | VARCHAR(48) | NOT NULL | 附件用途 |
| `display_name` | VARCHAR(500) | NULL | 业务展示名称 |
| `sort_order` | INTEGER | NOT NULL DEFAULT 0 | 展示顺序 |
| `attached_by` | UUID | NULL | 关联操作用户 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 关联创建时间 |

### 6.4 resource\_type 类型建议

| 类型 | 对应业务对象 |
| --- | --- |
| `project` | 项目 |
| `requirement_document` | 需求文档 |
| `requirement_document_version` | 需求文档版本 |
| `test_case_generation_batch` | 测试用例生成批次 |

后续如果增加新的业务对象，需要在附件服务中明确支持范围。

### 6.5 attachment\_role 类型建议

| 类型 | 说明 |
| --- | --- |
| `source_file` | 原始源文件 |
| `attachment` | 普通附件 |
| `import_file` | 导入文件 |
| `export_file` | 导出文件 |
| `reference_file` | 参考文件 |

### 6.6 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   复合外键：`(organization_id, file_id)` 引用 `stored_files(organization_id, id)`。
*   外键：`attached_by` 关联 `users.id`，采用 `ON DELETE RESTRICT`。
*   唯一约束：`UNIQUE (organization_id, file_id, resource_type, resource_id, attachment_role)`，是否允许同一文件同一用途重复挂载，需要由业务规则最终确认。
*   检查约束：`sort_order >= 0`。
*   检查约束：`resource_type` 和 `attachment_role` 必须属于受控类型。

### 6.7 索引设计

*   `idx_file_attachments_resource`：`(organization_id, resource_type, resource_id)`。
*   `idx_file_attachments_file`：`(organization_id, file_id)`。
*   `idx_file_attachments_role`：`(organization_id, attachment_role)`。

### 6.8 多态关联风险

`resource_type + resource_id` 属于多态关联。

PostgreSQL 无法通过一条普通外键同时校验 `resource_id` 在多个不同业务表中是否存在。

因此，不能仅依赖数据库普通外键保证业务对象有效。

需要通过文件附件服务完成：

1.  根据 `resource_type` 选择对应业务表。
2.  验证 `resource_id` 是否真实存在。
3.  验证业务对象所属组织与 `organization_id` 一致。
4.  验证当前用户是否有权访问该业务对象。
5.  验证文件是否属于同一个组织且处于可用状态。

对于强一致性要求较高的核心关联，例如需求文档版本与源文件，建议在业务表直接保留专用 `source_file_id` 外键，不完全依赖多态附件关系。

### 6.9 业务规则

1.  一个文件可以被多个业务对象引用。
2.  删除附件关联不代表删除文件本身。
3.  只有在所有有效业务关联解除后，才可以考虑进入待删除流程。
4.  不允许将其他组织的文件关联到当前组织的业务对象。
5.  文件关联需要保留操作用户及创建时间。
6.  对于需求文档源文件，应同时维护专用业务外键和附件展示关系时，避免重复引用语义不一致。

---

## 七、文件存储配置表

### 7.1 表名

`file_storage_configs`

### 7.2 表职责

保存不同部署环境下的文件存储配置。

支持：

*   本地文件系统；
*   MinIO；
*   S3 兼容对象存储。

通过该表，文件服务可以在不改变业务文件表结构的情况下切换存储后端。

### 7.3 字段设计

| 字段名 | 数据类型 | 约束 | 字段说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 存储配置 ID |
| `organization_id` | UUID | NULL | 所属组织，NULL 表示平台级 |
| `config_name` | VARCHAR(120) | NOT NULL | 配置名称 |
| `provider_type` | VARCHAR(32) | NOT NULL | 存储后端类型 |
| `endpoint` | VARCHAR(500) | NULL | 服务端点 |
| `region` | VARCHAR(100) | NULL | 区域 |
| `bucket_name` | VARCHAR(255) | NULL | Bucket 名称 |
| `base_path` | VARCHAR(1024) | NULL | 本地基础目录或路径前缀 |
| `credential_reference` | VARCHAR(500) | NULL | 凭据引用标识 |
| `provider_options` | JSONB | NOT NULL | 其他后端配置 |
| `is_default` | BOOLEAN | NOT NULL DEFAULT FALSE | 是否默认配置 |
| `status` | VARCHAR(24) | NOT NULL | 配置状态 |
| `created_by` | UUID | NULL | 创建用户 |
| `created_at` | TIMESTAMPTZ | NOT NULL | 创建时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL | 更新时间 |

### 7.4 provider\_type 类型

| 类型 | 说明 |
| --- | --- |
| `local` | 本地文件系统 |
| `minio` | MinIO |
| `s3` | S3 兼容对象存储 |

### 7.5 status 状态

| 状态 | 说明 |
| --- | --- |
| `active` | 可使用 |
| `inactive` | 已停用 |
| `testing` | 测试连接中 |
| `error` | 配置异常 |

### 7.6 主键、外键及约束

*   主键：`PRIMARY KEY (id)`。
*   外键：`organization_id` 关联组织，允许 NULL 表示平台级配置。
*   外键：`created_by` 关联 `users.id`，采用 `ON DELETE RESTRICT`，允许 NULL。
*   复合唯一约束：应明确组织级和平台级配置的唯一性范围。
*   检查约束：`provider_type` 必须属于规定类型集合。
*   检查约束：`status` 必须属于规定状态集合。
*   同一组织只能存在一个有效默认配置。
*   平台级配置也需要独立保证默认配置唯一。

由于 PostgreSQL 普通 UNIQUE 对 NULL 的处理不能直接表达所有平台级与组织级唯一规则，建议分别建立部分唯一索引：

*   平台级默认配置唯一索引：`organization_id IS NULL AND is_default = TRUE AND status = 'active'`。
*   组织级默认配置唯一索引：`organization_id IS NOT NULL AND is_default = TRUE AND status = 'active'`，按组织分组。

### 7.7 索引设计

*   `idx_storage_configs_org_status`：`(organization_id, status)`。
*   `idx_storage_configs_provider`：`(provider_type, status)`。
*   平台默认配置部分唯一索引。
*   组织默认配置部分唯一索引。

### 7.8 凭据安全

以下信息不得明文保存：

*   Access Key；
*   Secret Key；
*   API Token；
*   其他可用于访问存储后端的凭据。

建议采用两种方式之一：

1.  使用部署环境的 Secret 管理机制，通过 `credential_reference` 引用；
2.  使用应用主密钥加密后保存凭据，并在数据库中只保存密文。

优先推荐 Secret 管理机制，避免数据库泄露时同时暴露对象存储访问权限。

### 7.9 业务规则

1.  存储配置可以是平台级，也可以是组织级。
2.  独立部署默认使用本地或客户自己的 MinIO/S3。
3.  SaaS 可以使用平台统一对象存储，也可以为特定组织分配独立存储。
4.  组织级配置优先级高于平台级默认配置。
5.  已被有效存储对象引用的配置不能直接删除。
6.  停用配置前必须确认是否存在正在使用的文件对象。
7.  配置修改不能导致历史文件对象的物理定位信息失效。

---

## 八、四张表之间的关联关系

### 8.1 表关系

| 主表 | 关联表 | 关系 | 说明 |
| --- | --- | --- | --- |
| `organizations` | `stored_files` | 1:N | 一个组织拥有多个逻辑文件 |
| `stored_files` | `file_storage_objects` | 1:N | 一个逻辑文件可有多个物理副本 |
| `file_storage_configs` | `file_storage_objects` | 1:N | 一个存储配置管理多个对象 |
| `stored_files` | `file_attachments` | 1:N | 一个文件可以关联多个业务对象 |
| `organizations` | `file_storage_configs` | 1:N | 一个组织可以配置多个存储后端 |

### 8.2 关系示意

```
organizations
    ├── stored_files
    │       ├── file_storage_objects
    │       │       └── file_storage_configs
    │       └── file_attachments
    │               └── 业务对象
    │
    └── file_storage_configs
```

### 8.3 核心业务规则

*   `stored_files` 是逻辑文件身份。
*   `file_storage_objects` 是物理文件位置。
*   `file_attachments` 是业务引用关系。
*   `file_storage_configs` 是存储服务配置。
*   业务模块不能直接依赖本地磁盘路径或对象存储 URL。
*   文件读取必须先经过组织和权限校验。

---

## 九、文件生命周期管理

### 9.1 文件上传流程

```
用户上传文件
    ↓
创建 stored_files
    ↓
status = uploading
    ↓
写入物理存储
    ↓
创建 file_storage_objects
    ↓
验证文件大小与 SHA-256
    ↓
status = available
    ↓
建立 file_attachments
    ↓
业务对象可以正常引用文件
```

### 9.2 文件删除流程

```
用户解除附件关联
    ↓
检查是否还有其他有效关联
    ↓
仍有引用？
    ├── 是：保留文件
    └── 否：进入 pending_delete
                ↓
            延迟清理
                ↓
            再次检查关联及任务状态
                ↓
            删除物理对象
                ↓
            标记 deleted
```

### 9.3 删除策略

建议采用以下默认策略：

*   删除附件关联：立即解除该业务引用；只有最后一个有效引用解除后，且不存在仍在运行的文件处理任务，才可把逻辑文件转入 `pending_delete`。
*   文件逻辑删除：设置 `status = pending_delete`，写入 `deleted_at`、`delete_grace_period_seconds` 和 `physical_delete_after`。
*   默认延迟：7 天（604800 秒）；通过部署级配置 `FILE_DELETE_GRACE_PERIOD_SECONDS` 调整，配置值必须为正整数。
*   配置快照：进入 `pending_delete` 时将当时的延迟秒数和计算后的绝对截止时间写入文件记录；后续配置变更只影响之后发起的删除，不追溯修改已经待删除文件的截止时间。
*   恢复：仅允许在 `physical_delete_after` 之前恢复；恢复事务锁定文件及存储对象，要求尚无任何物理对象进入 `deleting` 或 `deleted`，将文件恢复为 `available` 并清空本轮删除期限字段。恢复不自动重建已解除的附件关系，业务方需要显式重新关联。
*   物理删除前：Worker 必须在同一锁协议下再次检查所有有效附件引用和运行中的任务；仍有引用或任务时不得删除，记录下一次检查时间。
*   物理对象删除：逐个处理该逻辑文件的全部物理副本（包括迁移遗留副本）；对象不存在按幂等成功处理。只有所有对象均确认删除后，逻辑文件才标记 `deleted`。
*   删除失败：物理对象标记 `delete_failed`，记录尝试次数、错误摘要和下次重试时间；采用指数退避并设置最长 24 小时重试间隔，达到 5 次失败触发告警但不停止自动重试。Worker 崩溃留下的 `deleting` 任务由租约超时回收。
*   已删除元数据：保留必要审计信息，不立即清除数据库记录。

默认延迟清理为 7 天（604800 秒），由部署级 `FILE_DELETE_GRACE_PERIOD_SECONDS` 配置覆盖。每次进入 `pending_delete` 时固化秒数快照和绝对清理时间；配置变更仅对之后的删除请求生效。

---

### 9.4 删除期限快照、恢复窗口与配置变更（P1-10）

1. 部署配置键为 `FILE_DELETE_GRACE_PERIOD_SECONDS`，默认值 `604800`（7 天），必须为正整数；部署未显式配置时使用默认值。
2. 文件从可用状态转入 `pending_delete` 的同一事务中读取当前配置，并写入 `delete_grace_period_seconds` 与 `physical_delete_after = deleted_at + interval '1 second' * delete_grace_period_seconds`。两字段是该次删除请求的不可变策略快照。
3. 修改部署配置只影响之后进入 `pending_delete` 的文件，不延长、不缩短、不重算已进入待删除状态文件的截止时间。
4. 恢复窗口为 `deleted_at <= now() < physical_delete_after`。恢复和 Worker 领取删除任务都必须锁定同一 `stored_files` 行；先成功取得锁并完成状态转换的一方生效。
5. 恢复时要求所有 `file_storage_objects` 尚未进入 `deleting` 或 `deleted`。恢复后清空删除期限快照并将逻辑文件恢复为 `available`；已解除的业务附件不自动恢复。
6. 截止时间到达后，Worker 再次检查附件引用及运行中任务。检查必须与附件创建使用相同的文件行锁顺序；附件创建在文件为 `pending_delete` 时必须拒绝，避免检查与删除之间出现竞态。
7. 多个物理副本逐个幂等删除；对象存储返回对象不存在时视为删除成功。只有全部副本确认删除后，才将 `stored_files.status` 设为 `deleted`。
8. 删除失败只影响对应物理对象；记录失败次数、错误摘要、重试时间和租约。采用指数退避，最长间隔 24 小时；连续失败 5 次告警，后台仍持续重试，不能把失败标记成成功。
9. `deleting` 状态任务必须设置租约截止时间；Worker 崩溃或租约过期后允许其他 Worker 重新领取。清理操作必须可重复执行。
10. 逻辑文件元数据及必要审计信息保留，不因物理对象删除成功而立即删除数据库记录。

**0006 目标表数量仍为 4 张，不新增删除任务表；删除期限快照落在 `stored_files`，逐对象重试信息落在 `file_storage_objects`。**

---

## 十、与其他业务领域的关联

### 10.1 项目领域

项目可通过 `file_attachments` 关联普通附件。

项目删除时不能直接物理删除其关联文件，需要先执行附件引用检查。

### 10.2 需求文档领域

需求文档版本建议增加：

`source_file_id UUID NULL`

通过复合外键关联：

`stored_files(organization_id, id)`

这样可以直接定位需求文档版本对应的原始文件。

同时，需求文档版本还需要保留解析内容快照，避免原文件删除或重新解析后影响历史需求分析。

### 10.3 AI 任务领域

文件解析可以由 AI 或后台任务处理，但文件存储表不应承担 AI Task 的执行状态。

例如：

*   文件上传成功；
*   文件解析任务创建；
*   AI Task 执行；
*   解析结果写入需求文档版本或独立解析结果领域。

文件存储状态和 AI Task 状态应分开管理。

### 10.4 测试用例领域

测试用例导入文件、导出文件可以通过附件关系关联批次。

文件本身不需要存储用例业务内容，解析后的结构化用例数据由测试用例领域负责。

---

## 十一、旧数据库迁移设计

### 11.1 旧数据库字段

当前旧数据库中，文件相关信息主要保存在 `documents` 表中，已知字段包括：

| 旧字段 | 说明 | V2.0 目标处理 |
| --- | --- | --- |
| `file_path` | 文件路径 | 迁移到 `file_storage_objects.object_key` 或本地路径映射 |
| `file_type` | 文件类型 | 映射到 `mime_type` 或 `file_category`，需先核对语义 |
| `file_hash` | 文件哈希 | 迁移为 `sha256_hash`，先验证算法 |
| `page_count` | 页数 | 保留在解析元数据 |
| `char_count` | 字符数量 | 保留在解析元数据 |
| `parsed_content` | 解析内容 | 保留到需求文档版本或解析结果数据中 |

注意：不能仅根据字段名称推断旧哈希一定为 SHA-256，也不能直接把旧 `file_type` 同时映射到 MIME 类型和业务分类。

### 11.2 迁移映射

旧文件记录建议迁移为：

| 旧数据 | V2.0 目标表 | 处理方式 |
| --- | --- | --- |
| 文件元数据 | `stored_files` | 创建逻辑文件记录 |
| 文件真实路径 | `file_storage_objects` | 映射到新的存储位置 |
| 需求文档与文件关系 | `file_attachments` | 建立业务附件关联 |
| 旧存储配置 | `file_storage_configs` | 根据实际部署环境配置 |

当前旧数据库没有完整独立的文件管理领域，因此这次属于新增领域及旧字段迁移，不是简单的一对一表迁移。

### 11.3 文件迁移步骤

1.  读取旧 `documents` 数据。
2.  检查 `file_path` 对应的真实文件是否存在。
3.  检查文件大小。
4.  重新计算 SHA-256。
5.  根据实际部署配置确定目标存储后端。
6.  生成新的存储对象 Key。
7.  复制文件到目标存储。
8.  对目标文件重新计算 SHA-256。
9.  对比源文件与目标文件哈希。
10.  验证成功后创建或更新存储对象状态。
11.  建立需求文档与文件之间的关联。
12.  迁移解析内容和历史元数据。
13.  生成迁移完整性报告。

### 11.4 异常处理

| 异常 | 处理方式 |
| --- | --- |
| 原文件不存在 | 标记迁移失败，不创建可用文件 |
| 文件无法读取 | 进入异常清单 |
| 文件哈希不一致 | 禁止切换为主要存储对象 |
| 文件格式异常 | 保留元数据并记录异常 |
| 原始路径失效 | 不根据文件名猜测真实文件 |
| 解析内容缺失 | 不伪造解析结果 |
| 旧哈希算法不明确 | 重新计算并保留旧哈希信息 |

### 11.5 迁移完整性检查

迁移完成后至少检查：

*   旧文件记录数量；
*   成功迁移数量；
*   迁移失败数量；
*   文件缺失数量；
*   SHA-256 不一致数量；
*   文件附件关联数量；
*   无业务引用文件数量；
*   存储对象状态异常数量。

---

## 十二、多租户与安全设计

### 12.1 组织隔离

*   `stored_files` 必须包含 `organization_id`。
*   `file_storage_objects` 必须包含 `organization_id`。
*   `file_attachments` 必须包含 `organization_id`。
*   组织级存储配置必须包含对应组织 ID。
*   平台级存储配置通过明确的 NULL 作用域管理。

### 12.2 文件访问安全

文件下载不能只凭 `file_id` 直接访问物理文件。

必须执行：

1.  当前用户身份验证；
2.  当前组织上下文验证；
3.  文件所属组织验证；
4.  业务附件关系验证；
5.  业务对象访问权限验证；
6.  文件状态验证；
7.  文件访问记录或审计记录（如有需要）。

### 12.3 文件上传安全

需要执行：

*   文件大小限制；
*   MIME 类型检查；
*   文件扩展名检查；
*   文件内容格式识别；
*   文件名清理；
*   病毒或恶意文件扫描（部署条件允许时）；
*   存储路径隔离；
*   防止路径穿越；
*   防止未经授权的跨组织文件访问。

不能只根据浏览器提交的 MIME 类型认定文件真实类型。

---

## 十三、数据库设计风险与注意事项

| 风险 | 影响 | 处理方案 |
| --- | --- | --- |
| 业务表直接保存文件路径 | 存储后端切换困难 | 统一引用文件 ID |
| 文件元数据与二进制内容混合 | 数据库体积和备份复杂度增加 | 数据库保存元数据，文件存入外部存储 |
| 多态附件无法使用普通外键 | 可能产生无效业务关联 | 文件服务执行业务对象存在性和组织校验 |
| 删除附件直接删除文件 | 其他业务对象可能丢失文件 | 分离附件解除和文件删除 |
| 多个物理副本状态不一致 | 可能读取到错误副本 | 使用主要存储对象及完整性验证 |
| 文件哈希算法不统一 | 无法准确判断完整性 | 统一 SHA-256 |
| 凭据明文存储 | 对象存储可能被非法访问 | 使用 Secret 管理或加密 |
| 旧文件路径不可用 | 历史文件无法迁移 | 建立缺失文件异常清单 |
| 文件访问绕过业务权限 | 可能发生跨租户数据泄露 | 下载前进行组织和权限校验 |
| 文件清理时仍存在引用 | 业务文件被误删 | 延迟清理并再次检查引用 |

---

## 十四、0006 迁移实施顺序

建议本阶段 Alembic 迁移按照以下顺序实施：

1.  创建 `file_storage_configs`。
2.  创建 `stored_files`。
3.  创建 `file_storage_objects`。
4.  创建 `file_attachments`。
5.  添加复合外键、唯一约束和索引。
6.  配置平台级和组织级存储配置唯一性。
7.  完成文件服务层的多态业务关联校验。
8.  完成文件生命周期管理。
9.  完成旧文件迁移程序及完整性检查。

文件存储配置和文件元数据表的创建顺序可以根据实际外键设计调整，但必须避免存储对象引用尚未创建的配置。

---

## 十五、本阶段待确认事项

| 决策项 | 建议方案 | 说明 |
| --- | --- | --- |
| 文件是否允许跨组织共享 | 默认禁止 | 降低多租户安全风险 |
| 同组织相同 SHA-256 文件是否复用 | 第一版允许独立逻辑文件，暂不强制物理去重 | 简化权限与生命周期 |
| 默认文件删除延迟 | **7 天（604800 秒）** | 已确认；部署级配置可调整，删除请求时固化期限快照 |
| 是否支持文件版本管理 | 由业务文档版本管理负责，存储领域只管理文件实体 | 避免重复版本体系 |
| 文件最大上传大小 | 通过部署配置控制 | 不固定写入数据库结构 |
| 是否接入病毒扫描 | 预留处理接口 | 具体能力依部署环境决定 |
| 是否允许一个文件有多个主要存储副本 | 不允许，单一主要副本 | 避免默认读取目标不明确 |
| 附件是否允许重复关联 | 默认相同资源、文件和用途不重复 | 需要业务确认 |

---

## 十六、本阶段设计验收标准

- [ ] 4 张目标表字段定义完整。
- [ ] 文件元数据与物理存储对象分离。
- [ ] 文件与业务附件关联分离。
- [ ] 支持 local、MinIO、S3 存储后端。
- [ ] 支持平台级及组织级存储配置。
- [ ] 组织级文件具备多租户隔离约束。
- [ ] 文件哈希及完整性校验规则明确。
- [x] 文件删除默认 7 天、删除期限配置快照、恢复窗口、配置变更作用范围、引用/任务复检、逐物理对象删除及失败重试规则已明确。
- [ ] 多态附件关联的服务层校验要求明确。
- [ ] 需求文档版本可关联原始源文件。
- [ ] 旧数据库文件字段迁移映射明确。
- [ ] 缺失文件和哈希异常有明确处理方式。
- [ ] 文件凭据不会以明文保存。

---

## 十七、下一阶段

下一阶段进入：

**0007\_ai\_prompt\_domain：AI Prompt 模板与版本管理字段级数据库设计**

预计设计 4 张目标表：

1.  `ai_prompt_templates`
2.  `ai_prompt_versions`
3.  `ai_prompt_variables`
4.  `ai_prompt_execution_snapshots`

重点解决：

*   AI 场景 Prompt 分类；
*   平台默认 Prompt 与组织级自定义 Prompt；
*   Prompt 版本管理；
*   Prompt 发布与回滚；
*   Prompt 变量定义；
*   Prompt 执行输入快照；
*   AI Task 与 Prompt 版本关联；
*   Prompt 历史可追溯及敏感信息保护。

完成 0007 后，再进入 0008 操作审计、AI 使用量及系统配置领域设计。

### AUTH-06 文件存储历史操作者外键删除策略同步

- stored_files.uploaded_by：User 外键，允许 NULL，ON DELETE RESTRICT。
- file_attachments.attached_by：User 外键，允许 NULL，ON DELETE RESTRICT。
- file_storage_configs.created_by：User 外键，允许 NULL，ON DELETE RESTRICT。

file_storage_configs.created_by 必须同时出现在字段定义、字段字典和约束矩阵中；User 逻辑删除不清空这些历史操作者 UUID。

## MERGE-02 补充：文件存储作用域

- stored_files.organization_id NOT NULL → organizations.id，并提供 UNIQUE(org,id)。
- file_storage_objects 使用 (org,file_id) → stored_files(org,id)，RESTRICT。
- file_storage_objects.storage_config_id 先以单列 FK 保证配置存在，再由触发器验证 config.organization_id 为 NULL（平台配置）或等于文件 organization_id。
- file_storage_configs.organization_id NULL 表示平台配置，非 NULL 时引用 organizations；平台/组织默认配置继续分开使用部分唯一索引。
- file_attachments 使用 (org,file_id) 复合 FK。resource_type/resource_id 为多态引用，必须由类型分派触发器或附件服务事务验证目标存在、类型白名单和组织一致；不能声称普通 FK 已闭环。
- 文件、物理对象、附件及配置生命周期不级联破坏历史；保留既有 7 天延迟删除规则。


### MERGE-02 SQL 约束补充：物理对象引用存储配置作用域

```sql
CREATE OR REPLACE FUNCTION enforce_file_storage_config_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_config_org UUID;
BEGIN
    SELECT organization_id INTO v_config_org
      FROM file_storage_configs
     WHERE id = NEW.storage_config_id
     FOR SHARE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Storage config does not exist' USING ERRCODE = '23503';
    END IF;

    IF v_config_org IS NOT NULL AND v_config_org <> NEW.organization_id THEN
        RAISE EXCEPTION 'Storage config belongs to another organization'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_file_storage_object_config_scope
BEFORE INSERT OR UPDATE OF organization_id, storage_config_id
ON file_storage_objects
FOR EACH ROW EXECUTE FUNCTION enforce_file_storage_config_scope();
```

该触发器配合 `storage_config_id → file_storage_configs.id` 单列 FK；平台配置可服务多个组织，组织配置仅服务本组织。resource_type/resource_id 多态附件仍需独立类型校验，不由该触发器代替。


### MERGE-02 SQL 约束补充：文件附件多态目标存在性与租户校验

当前 resource_type 白名单映射为：
- project → projects
- requirement_document → requirement_documents
- requirement_document_version → requirement_document_versions
- test_case_generation_batch → test_case_generation_batches

通过受控映射的触发器校验目标存在及 organization_id 一致。禁止直接将未经白名单验证的 resource_type 拼入 SQL。

```sql
CREATE OR REPLACE FUNCTION enforce_file_attachment_target_scope()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_table_name TEXT;
    v_target_org UUID;
    v_rows BIGINT;
BEGIN
    v_table_name := CASE NEW.resource_type
        WHEN 'project' THEN 'projects'
        WHEN 'requirement_document' THEN 'requirement_documents'
        WHEN 'requirement_document_version' THEN 'requirement_document_versions'
        WHEN 'test_case_generation_batch' THEN 'test_case_generation_batches'
        ELSE NULL
    END;

    IF v_table_name IS NULL THEN
        RAISE EXCEPTION 'Unsupported attachment resource_type'
            USING ERRCODE = '23514';
    END IF;

    EXECUTE format(
        'SELECT organization_id FROM %I WHERE id = $1 FOR SHARE',
        v_table_name
    )
    INTO v_target_org
    USING NEW.resource_id;
    GET DIAGNOSTICS v_rows = ROW_COUNT;

    IF v_rows = 0 THEN
        RAISE EXCEPTION 'Attachment target does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF v_target_org IS DISTINCT FROM NEW.organization_id THEN
        RAISE EXCEPTION 'Attachment target belongs to another organization'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_file_attachment_target_scope
BEFORE INSERT OR UPDATE OF organization_id, resource_type, resource_id
ON file_attachments
FOR EACH ROW EXECUTE FUNCTION enforce_file_attachment_target_scope();
```

触发器校验必须与附件写入处于同一事务；文件删除/恢复仍按统一 stored_files 行锁协议执行。新增 resource_type 时必须同时更新白名单触发器与服务校验，不得仅扩展 API 枚举。


### MERGE-02 并发保护：Storage Config 作用域不可原位迁移

file_storage_configs.organization_id 在已有 file_storage_objects 引用时不得原位变更。对象创建触发器对配置行使用 FOR SHARE 锁；配置作用域迁移必须创建新配置并迁移未来对象，不改变历史物理对象归属。

### MERGE-02 补充：多态附件目标的反向完整性与并发锁

附件写入触发器只能证明 INSERT/UPDATE 当时目标存在且属于同一 organization_id；由于 resource_type/resource_id 无普通 FK，不能阻止目标随后被删除或迁移组织。当前白名单四类目标（project、requirement_document、requirement_document_version、test_case_generation_batch）必须增加目标侧 DELETE/organization_id UPDATE 保护，或由受控服务事务在目标行上加锁并检查有效 file_attachments 引用。目标删除/组织迁移与附件创建必须使用一致的父行锁协议；存在有效附件时拒绝删除/迁移，或在同一事务中先按业务规则解除附件。不得仅依赖附件 INSERT 触发器宣称引用完整性闭环。新增 resource_type 必须同时实现正向存在性校验、反向删除保护和并发测试。
