# 第四部分：文件存储与 AI Prompt 领域（0006～0007）
## 第四部分：文件存储与 AI Prompt 领域（0006～0007）

**文档性质：** 字段级设计核对稿  
**适用版本：** V2.0  
**对应迁移：** 0006\_file\_storage、0007\_ai\_prompt\_domain  
**当前阶段：** 数据库设计与约束审查，不执行 DDL，不修改代码

---

# 一、设计范围

本部分涉及两个领域，共 8 张目标表。

| 领域 | 表名 | 职责 |
| --- | --- | --- |
| 文件存储 | `stored_files` | 文件逻辑元数据 |
| 文件存储 | `file_storage_objects` | 文件物理存储对象及副本 |
| 文件存储 | `file_attachments` | 文件与业务实体的关联 |
| 文件存储 | `file_storage_configs` | 存储后端配置 |
| AI Prompt | `ai_prompt_templates` | Prompt 模板主体 |
| AI Prompt | `ai_prompt_versions` | Prompt 不可变版本 |
| AI Prompt | `ai_prompt_variables` | Prompt 变量定义 |
| AI Prompt | `ai_prompt_execution_snapshots` | Prompt 执行输入与参数快照 |

## 1.1 本部分设计原则

1.  文件逻辑元数据与物理二进制对象分离。
2.  一个逻辑文件允许存在多个物理副本。
3.  文件与业务对象的关联必须考虑租户隔离。
4.  文件删除先进行逻辑删除，再由后台任务执行物理清理。
5.  存储凭据不得明文保存。
6.  Prompt 模板与 Prompt 版本分离。
7.  已发布 Prompt 版本不可原地修改。
8.  Prompt 执行快照用于复现历史执行输入，不允许被后续重试覆盖。
9.  技术重试应复用原始 Prompt 版本和输入快照。
10.  用户主动重新生成属于新的业务执行，应生成新的执行快照。
11.  敏感业务数据不得未经处理直接写入 Prompt 快照。
12.  所有组织级资源必须遵循统一的租户隔离原则。

---

# 二、文件存储领域

## 2.1 stored\_files

**职责：** 保存文件的逻辑元数据，不直接承担文件二进制内容存储。

一个 `stored_files` 记录代表一个逻辑文件。物理文件可以存储在本地磁盘、MinIO 或 S3 兼容存储中，由 `file_storage_objects` 管理。

### 字段字典

| 字段 | 类型 | NULL | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| id | UUID | 否 | UUID 生成 | 主键 |
| organization\_id | UUID | 是 | NULL | 所属组织；平台级或系统级文件可为空，具体范围待冻结 |
| uploaded\_by | UUID | 是 | NULL | 上传用户；系统生成文件允许为空 |
| original\_filename | VARCHAR(512) | 否 | 无 | 原始文件名 |
| display\_name | VARCHAR(512) | 是 | NULL | 用户可见文件名称 |
| file\_extension | VARCHAR(32) | 是 | NULL | 文件扩展名 |
| mime\_type | VARCHAR(255) | 是 | NULL | MIME 类型 |
| file\_size\_bytes | BIGINT | 否 | 无 | 文件大小，单位 Byte |
| sha256 | CHAR(64) | 否 | 无 | 文件 SHA-256 |
| file\_category | VARCHAR(64) | 否 | 无 | 文件业务分类 |
| upload\_status | VARCHAR(32) | 否 | pending | 文件上传状态 |
| scan\_status | VARCHAR(32) | 否 | pending | 安全扫描状态 |
| is\_deleted | BOOLEAN | 否 | false | 逻辑删除标记 |
| deleted\_at | TIMESTAMPTZ | 是 | NULL | 删除时间 |
| created\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 更新时间 |

### 字段说明

**file\_category 建议值：**

*   `requirement_document`
*   `test_case_attachment`
*   `test_point_attachment`
*   `user_upload`
*   `generated_report`
*   `system_asset`
*   `other`

以上是建议分类，不代表旧数据库已有相同字段或枚举。

**upload\_status 建议值：**

*   `pending`
*   `uploading`
*   `completed`
*   `failed`
*   `cancelled`

**scan\_status 建议值：**

*   `pending`
*   `scanning`
*   `passed`
*   `rejected`
*   `failed`
*   `not_required`

文件只有在上传完成、物理对象有效且通过必要安全检查后，才应允许被业务流程正式使用。

### 约束矩阵

| 约束类型 | 设计要求 |
| --- | --- |
| PK | `PRIMARY KEY (id)` |
| FK | `organization_id → organizations.id`，允许 NULL |
| FK | `uploaded_by → users.id`，允许 NULL |
| CHECK | `file_size_bytes >= 0` |
| CHECK | `sha256` 必须符合 64 位十六进制格式 |
| CHECK | `deleted_at IS NOT NULL` 时 `is_deleted = true`，是否采用严格双向约束待冻结 |
| INDEX | `(organization_id, created_at DESC)` |
| INDEX | `(organization_id, file_category, created_at DESC)` |
| INDEX | `(sha256)`，是否全局唯一需要结合跨组织去重策略决定 |
| INDEX | `(upload_status, created_at)` |
| INDEX | `(is_deleted, deleted_at)` |

### 重要设计判断

**1\. 不建议直接对 sha256 建立全局唯一约束。**

原因：

*   同一内容可能被不同组织分别上传。
*   不同组织可能需要独立的文件生命周期和权限。
*   全局唯一可能泄露文件是否已被其他组织上传。

建议第一版不使用全局唯一约束。是否在同一组织内去重，应在后续存储策略中明确。

**2\. organization\_id 允许 NULL 需要特殊处理。**

平台级文件和组织级文件可能具有不同的访问范围。普通复合外键不能自动保证 NULL 组织记录符合预期的租户规则。

需要在服务层区分平台级文件与组织级文件的访问权限。

**3\. uploaded\_by 允许 NULL。**

系统自动生成报告、迁移导入文件或后台任务生成文件时，可能不存在直接上传用户，不应伪造用户 ID。

---

## 2.2 file\_storage\_objects

**职责：** 保存逻辑文件对应的物理存储对象信息。

一个逻辑文件可以存在多个物理副本，例如：

*   本地存储副本。
*   MinIO 主副本。
*   S3 备份副本。

`stored_files` 不保存具体存储路径，具体物理位置由本表管理。

### 字段字典

| 字段 | 类型 | NULL | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| id | UUID | 否 | UUID 生成 | 主键 |
| stored\_file\_id | UUID | 否 | 无 | 对应逻辑文件 |
| storage\_config\_id | UUID | 否 | 无 | 使用的存储配置 |
| object\_key | VARCHAR(1024) | 否 | 无 | 存储后端中的对象键 |
| bucket\_name | VARCHAR(255) | 是 | NULL | Bucket 名称 |
| storage\_region | VARCHAR(128) | 是 | NULL | 存储区域 |
| object\_size\_bytes | BIGINT | 否 | 无 | 物理对象大小 |
| object\_sha256 | CHAR(64) | 否 | 无 | 物理对象校验值 |
| object\_status | VARCHAR(32) | 否 | active | 对象状态 |
| is\_primary | BOOLEAN | 否 | false | 是否为主存储对象 |
| created\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 创建时间 |
| verified\_at | TIMESTAMPTZ | 是 | NULL | 最近一次校验时间 |
| last\_error | TEXT | 是 | NULL | 最近一次存储操作错误摘要 |
| deleted\_at | TIMESTAMPTZ | 是 | NULL | 物理对象删除时间 |

### 关键字段说明

**object\_key**

用于定位物理文件，例如：

`organizations/{organization_id}/files/{stored_file_id}/{object_id}`

该路径仅作为建议格式。实际 Key 规则由存储适配器统一生成。

不建议将用户上传的原始文件名直接作为唯一对象 Key。

**object\_status 建议值：**

*   `pending`
*   `uploading`
*   `active`
*   `copying`
*   `failed`
*   `deleting`
*   `deleted`
*   `unavailable`

**is\_primary**

表示该逻辑文件当前优先使用的物理对象。

一个逻辑文件在正常状态下最多应有一个有效主对象。

### 约束矩阵

| 约束类型 | 设计要求 |
| --- | --- |
| PK | `PRIMARY KEY (id)` |
| FK | `stored_file_id → stored_files.id` |
| FK | `storage_config_id → file_storage_configs.id` |
| CHECK | `object_size_bytes >= 0` |
| CHECK | `object_sha256` 为 64 位十六进制字符串 |
| UNIQUE | `(storage_config_id, bucket_name, object_key)` |
| INDEX | `(stored_file_id, object_status)` |
| INDEX | `(storage_config_id, object_status)` |
| INDEX | `(stored_file_id, is_primary)` |

### 主存储对象约束

建议通过部分唯一索引保证每个逻辑文件最多一个有效主对象：

`UNIQUE (stored_file_id) WHERE is_primary = true AND object_status = 'active'`

该规则只保证最多一个有效主对象，不能保证每个文件必定有一个主对象。

文件上传完成后，业务服务应确保至少存在一个可用的主对象。

主对象切换必须在事务中完成，避免出现两个主对象或切换过程中找不到可用对象的情况。

### 租户隔离要求

`file_storage_objects` 不重复保存 `organization_id`，优先通过 `stored_file_id` 关联 `stored_files` 获取组织归属。

如果后续为了查询性能冗余保存组织 ID，必须增加复合外键，保证其与逻辑文件的组织 ID 一致，不能只依赖应用层约定。

---

## 2.3 file\_attachments

**职责：** 管理文件与业务实体之间的关联。

一个文件可以被多个业务实体引用，例如同一份需求文档文件被多个需求分析版本使用。

### 字段字典

| 字段 | 类型 | NULL | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| id | UUID | 否 | UUID 生成 | 主键 |
| organization\_id | UUID | 否 | 无 | 所属组织 |
| stored\_file\_id | UUID | 否 | 无 | 逻辑文件 ID |
| target\_type | VARCHAR(64) | 否 | 无 | 业务目标类型 |
| target\_id | UUID | 否 | 无 | 业务目标 ID |
| attachment\_role | VARCHAR(64) | 否 | general | 附件用途 |
| attached\_by | UUID | 是 | NULL | 关联操作用户 |
| created\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 关联时间 |
| deleted\_at | TIMESTAMPTZ | 是 | NULL | 取消关联时间 |

### target\_type 建议值

*   `requirement_document`
*   `requirement_analysis`
*   `test_point`
*   `test_case`
*   `test_case_version`
*   `generated_report`

以上类型应由后端维护固定白名单，不允许客户端任意提交数据库表名或 SQL 标识符。

### attachment\_role 建议值

*   `source`
*   `reference`
*   `evidence`
*   `export`
*   `general`

### 约束矩阵

| 约束类型 | 设计要求 |
| --- | --- |
| PK | `PRIMARY KEY (id)` |
| FK | `(organization_id, stored_file_id)` 关联逻辑文件的组织和 ID |
| FK | `attached_by → users.id`，允许 NULL |
| UNIQUE | 是否对 `(stored_file_id, target_type, target_id, attachment_role)` 建立有效记录唯一约束，待业务规则冻结 |
| CHECK | `target_type` 必须属于后端允许的类型集合 |
| INDEX | `(organization_id, target_type, target_id)` |
| INDEX | `(organization_id, stored_file_id)` |
| INDEX | `(stored_file_id, created_at DESC)` |

### 重要限制：多态关联

`target_type + target_id` 是多态关联。

数据库无法通过一条普通外键同时验证：

*   目标业务记录是否存在。
*   目标业务记录是否属于当前组织。
*   目标记录是否允许挂载该类型文件。

因此必须由业务服务层执行关联校验。

不能将多态关联描述成已经获得数据库级完整外键保护。

### 强一致关联的处理方式

对于需求文档原始文件等必须保证强一致的业务关系，优先使用专用字段：

`requirement_documents.source_file_id → stored_files.id`

并配合组织一致性复合外键。

通用 `file_attachments` 用于灵活的业务附件关系，不能替代所有强一致业务外键。

---

## 2.4 file\_storage\_configs

**职责：** 保存文件存储后端配置。

支持：

*   Local
*   MinIO
*   S3 兼容对象存储

存储凭据不得以明文形式保存。

### 字段字典

| 字段 | 类型 | NULL | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| id | UUID | 否 | UUID 生成 | 主键 |
| organization\_id | UUID | 是 | NULL | 所属组织；NULL 表示平台级配置 |
| name | VARCHAR(128) | 否 | 无 | 配置名称 |
| storage\_type | VARCHAR(32) | 否 | 无 | 存储类型 |
| endpoint | VARCHAR(1024) | 是 | NULL | 存储服务地址 |
| bucket\_name | VARCHAR(255) | 是 | NULL | 默认 Bucket |
| region | VARCHAR(128) | 是 | NULL | 区域 |
| base\_path | VARCHAR(1024) | 是 | NULL | Local 存储根目录或对象前缀 |
| credential\_reference | VARCHAR(512) | 是 | NULL | 外部 Secret 引用 |
| encrypted\_credentials | BYTEA | 是 | NULL | 加密后的凭据；可选方案 |
| encryption\_key\_version | VARCHAR(64) | 是 | NULL | 加密密钥版本 |
| is\_enabled | BOOLEAN | 否 | true | 是否启用 |
| is\_default | BOOLEAN | 否 | false | 是否为默认配置 |
| created\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 更新时间 |

### storage\_type 建议值

*   `local`
*   `minio`
*   `s3`

### 约束矩阵

| 约束类型 | 设计要求 |
| --- | --- |
| PK | `PRIMARY KEY (id)` |
| FK | `organization_id → organizations.id`，允许 NULL |
| UNIQUE | `(organization_id, name)`，NULL 组织的唯一性需要单独处理 |
| INDEX | `(organization_id, is_enabled)` |
| INDEX | `(storage_type, is_enabled)` |
| CHECK | `storage_type` 必须属于支持的存储类型 |
| CHECK | 凭据引用与加密凭据的使用规则必须明确 |

### 安全要求

1.  不允许明文保存 Access Key、Secret Key、密码或其他存储凭据。
2.  优先使用外部 Secret 管理服务或部署环境注入。
3.  如果使用数据库加密字段，必须明确密钥管理、轮换和解密权限。
4.  不得在普通日志、审计日志和异常堆栈中输出完整凭据。
5.  组织管理员只能管理授权范围内的存储配置。
6.  平台级配置和组织级配置必须有明确的使用优先级。

### 默认配置规则

建议采用：

*   平台级默认配置作为系统兜底。
*   组织级配置可以覆盖平台默认配置。
*   每个组织最多一个有效默认配置。
*   组织级配置不可访问其他组织的私有存储空间。

由于 PostgreSQL 对 NULL 的 UNIQUE 处理与普通非 NULL 值不同，平台级和组织级默认配置应分别使用部分唯一索引或明确的配置选择逻辑。

---

# 三、AI Prompt 领域

## 3.1 ai\_prompt\_templates

**职责：** 保存 Prompt 模板主体及其作用范围。

模板主体不直接保存完整 Prompt 内容，具体内容放在 `ai_prompt_versions`。

支持两种作用范围：

*   平台默认模板。
*   组织级自定义模板。

组织级模板可以覆盖平台默认模板，但不能修改平台模板的历史版本。

### 字段字典

| 字段 | 类型 | NULL | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| id | UUID | 否 | UUID 生成 | 主键 |
| organization\_id | UUID | 是 | NULL | 所属组织；NULL 表示平台级模板 |
| template\_key | VARCHAR(128) | 否 | 无 | 稳定业务标识 |
| display\_name | VARCHAR(255) | 否 | 无 | 模板名称 |
| description | TEXT | 是 | NULL | 模板说明 |
| scenario | VARCHAR(64) | 否 | 无 | 业务场景 |
| is\_enabled | BOOLEAN | 否 | true | 是否启用 |
| published\_version\_id | UUID | 是 | NULL | 当前发布版本 |
| created\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 创建时间 |
| updated\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 更新时间 |
| archived\_at | TIMESTAMPTZ | 是 | NULL | 归档时间 |

### scenario 建议值

*   `requirement_analysis`
*   `test_point_generation`
*   `test_point_review`
*   `test_case_generation`
*   `test_case_review`
*   `test_case_regeneration`

### 约束矩阵

| 约束类型 | 设计要求 |
| --- | --- |
| PK | `PRIMARY KEY (id)` |
| FK | `organization_id → organizations.id`，允许 NULL |
| UNIQUE | `(organization_id, template_key)`，平台级唯一需要单独处理 |
| FK | `published_version_id` 必须引用当前模板自己的版本 |
| INDEX | `(organization_id, scenario, is_enabled)` |
| INDEX | `(scenario, is_enabled)`，用于平台默认模板查询 |
| CHECK | `scenario` 必须属于系统支持的场景集合 |

### 发布版本关联

`published_version_id` 不能只通过普通外键引用 `ai_prompt_versions.id`。

应增加复合唯一键，例如：

`UNIQUE (template_id, id)`

然后使用复合外键：

`ai_prompt_templates(id, published_version_id) → ai_prompt_versions(template_id, id)`

由于模板表与版本表之间形成循环引用，建议：

1.  先创建 `ai_prompt_templates`。
2.  创建 `ai_prompt_versions`。
3.  在后续迁移步骤补充发布版本复合外键。
4.  发布版本更新时使用事务保证版本存在且属于当前模板。

发布版本字段为空代表尚未发布。

---

## 3.2 ai\_prompt\_versions

**职责：** 保存 Prompt 模板的具体版本。

Prompt 版本是历史执行可追溯的核心依据。

一个模板可以有多个版本，但已发布版本不得原地修改。

### 字段字典

| 字段 | 类型 | NULL | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| id | UUID | 否 | UUID 生成 | 主键 |
| template\_id | UUID | 否 | 无 | 所属模板 |
| version\_number | INTEGER | 否 | 无 | 模板版本号 |
| system\_prompt | TEXT | 是 | NULL | System Prompt |
| user\_prompt\_template | TEXT | 否 | 无 | User Prompt 模板 |
| output\_schema | JSONB | 是 | NULL | 期望输出结构 |
| model\_parameters | JSONB | 是 | NULL | 默认模型参数 |
| variable\_schema | JSONB | 是 | NULL | 变量 Schema 快照 |
| content\_hash | CHAR(64) | 否 | 无 | Prompt 内容哈希 |
| version\_status | VARCHAR(32) | 否 | draft | 版本状态 |
| change\_summary | TEXT | 是 | NULL | 版本变更说明 |
| created\_by | UUID | 是 | NULL | 创建人 |
| published\_by | UUID | 是 | NULL | 发布人 |
| created\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 创建时间 |
| published\_at | TIMESTAMPTZ | 是 | NULL | 发布时间 |

### version\_status 建议值

*   `draft`
*   `published`
*   `retired`

### 约束矩阵

| 约束类型 | 设计要求 |
| --- | --- |
| PK | `PRIMARY KEY (id)` |
| FK | `template_id → ai_prompt_templates.id` |
| FK | `created_by → users.id`，允许 NULL |
| FK | `published_by → users.id`，允许 NULL |
| UNIQUE | `(template_id, version_number)` |
| UNIQUE | `(template_id, id)`，支持模板发布版本复合 FK |
| CHECK | `version_number > 0` |
| CHECK | `content_hash` 必须为 64 位十六进制字符串 |
| INDEX | `(template_id, version_status)` |
| INDEX | `(template_id, created_at DESC)` |

### 版本不可变规则

已发布版本不可修改以下字段：

*   `system_prompt`
*   `user_prompt_template`
*   `output_schema`
*   `model_parameters`
*   `variable_schema`
*   `content_hash`
*   `version_number`

如果需要修改 Prompt，必须创建新版本。

如果需要回滚：

1.  不修改旧版本内容。
2.  将模板的 `published_version_id` 指向需要恢复的历史版本。
3.  记录发布或回滚操作。
4.  保留所有历史执行快照及原始版本引用。

`retired` 表示版本不再作为正常发布候选，但不代表历史执行记录可以删除。

### 变量定义一致性

`variable_schema` 和 `ai_prompt_variables` 存在潜在重复定义问题。

本设计建议：

*   `ai_prompt_variables` 作为结构化变量定义的权威来源。
*   `variable_schema` 作为版本发布时固化的变量定义快照。
*   发布后变量定义快照不可修改。
*   执行时依据指定版本的变量定义进行校验。

这样既能支持变量管理，又能保证历史版本不因变量定义变化而失真。

---

## 3.3 ai\_prompt\_variables

**职责：** 管理 Prompt 版本所需变量的结构化定义。

变量定义必须绑定具体 Prompt 版本，不能只绑定模板主体。

### 字段字典

| 字段 | 类型 | NULL | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| id | UUID | 否 | UUID 生成 | 主键 |
| template\_version\_id | UUID | 否 | 无 | 所属 Prompt 版本 |
| variable\_key | VARCHAR(128) | 否 | 无 | 变量名称 |
| display\_name | VARCHAR(255) | 否 | 无 | 变量显示名称 |
| description | TEXT | 是 | NULL | 变量说明 |
| data\_type | VARCHAR(32) | 否 | string | 变量数据类型 |
| is\_required | BOOLEAN | 否 | false | 是否必填 |
| default\_value | JSONB | 是 | NULL | 默认值 |
| validation\_schema | JSONB | 是 | NULL | 校验规则 |
| sensitivity\_level | VARCHAR(32) | 否 | normal | 敏感级别 |
| display\_order | INTEGER | 否 | 0 | 显示顺序 |
| created\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 创建时间 |

### data\_type 建议值

*   `string`
*   `integer`
*   `number`
*   `boolean`
*   `array`
*   `object`

### sensitivity\_level 建议值

*   `normal`
*   `sensitive`
*   `secret`

### 约束矩阵

| 约束类型 | 设计要求 |
| --- | --- |
| PK | `PRIMARY KEY (id)` |
| FK | `template_version_id → ai_prompt_versions.id` |
| UNIQUE | `(template_version_id, variable_key)` |
| CHECK | `display_order >= 0` |
| CHECK | `data_type` 必须属于支持类型 |
| CHECK | `sensitivity_level` 必须属于支持级别 |
| INDEX | `(template_version_id, display_order)` |

### 变量处理规则

1.  变量名称必须稳定且唯一。
2.  必填变量缺失时，执行前校验失败。
3.  默认值必须通过对应数据类型及 Schema 校验。
4.  `secret` 类型变量不得以明文写入执行快照。
5.  `sensitive` 类型变量应根据业务场景脱敏或仅保存引用。
6.  变量新增、删除、类型变化应创建新的 Prompt 版本。
7.  不允许直接修改已发布版本的变量定义。

### 变量 Schema 的双重保存

变量表负责编辑与查询，版本中的 `variable_schema` 负责发布时的不可变快照。

两者在发布时必须保持一致。

发布后如果发现变量定义需要变化，应创建新版本，而不是更新旧版本的变量行。

---

## 3.4 ai\_prompt\_execution\_snapshots

**职责：** 保存一次 AI 业务执行实际采用的 Prompt 版本、输入快照和有效参数。

该表用于：

*   历史执行复现。
*   AI 输出追溯。
*   问题定位。
*   版本效果对比。
*   审核历史解释。
*   技术重试的一致性保证。

### 字段字典

| 字段 | 类型 | NULL | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| id | UUID | 否 | UUID 生成 | 主键 |
| organization\_id | UUID | 是 | NULL | 所属组织；平台级任务可为空 |
| ai\_task\_id | UUID | 否 | 无 | 关联 AI Task |
| prompt\_template\_id | UUID | 否 | 无 | 使用的 Prompt 模板 |
| prompt\_version\_id | UUID | 否 | 无 | 使用的 Prompt 版本 |
| source\_snapshot\_id | UUID | 是 | NULL | 复用的原始快照 ID |
| input\_snapshot | JSONB | 否 | 无 | 脱敏后的输入快照 |
| input\_hash | CHAR(64) | 否 | 无 | 原始规范化输入摘要哈希 |
| effective\_parameters | JSONB | 否 | 无 | 实际生效模型参数 |
| effective\_parameters\_hash | CHAR(64) | 否 | 无 | 参数摘要哈希 |
| variable\_values\_snapshot | JSONB | 否 | 无 | 脱敏后的变量值快照 |
| snapshot\_status | VARCHAR(32) | 否 | created | 快照状态 |
| created\_at | TIMESTAMPTZ | 否 | CURRENT\_TIMESTAMP | 创建时间 |

### snapshot\_status 建议值

*   `created`
*   `validated`
*   `used`
*   `failed`

### 约束矩阵

| 约束类型 | 设计要求 |
| --- | --- |
| PK | `PRIMARY KEY (id)` |
| FK | `ai_task_id → ai_tasks.id` |
| FK | `prompt_template_id → ai_prompt_templates.id` |
| FK | `(prompt_template_id, prompt_version_id)` 必须指向同一模板版本 |
| FK | `source_snapshot_id → ai_prompt_execution_snapshots.id`，允许 NULL |
| CHECK | `input_hash` 必须为 64 位十六进制字符串 |
| CHECK | `effective_parameters_hash` 必须为 64 位十六进制字符串 |
| INDEX | `(ai_task_id, created_at)` |
| INDEX | `(prompt_template_id, prompt_version_id)` |
| INDEX | `(source_snapshot_id)` |

### AI Attempt 关联方式

`ai_prompt_execution_snapshots` 当前建议关联 `ai_task_id`，不直接将每次重试都当成一条新的业务快照。

`ai_task_attempts` 与快照之间需要进一步明确执行关系。

建议增加以下关联设计之一：

**方案 A：在 ai\_task\_attempts 中保存 prompt\_snapshot\_id**

优点：

*   每次 Attempt 都能明确使用哪个快照。
*   技术重试可以指向同一快照。
*   关系简单，便于追踪。

约束：

*   Attempt 记录的 Prompt 版本必须与快照版本一致。
*   同一 AI Task 的技术重试必须复用原始快照。
*   不允许重试时偷偷切换 Prompt 版本或输入。

**方案 B：在执行快照中记录首次 Attempt**

优点：

*   可以追溯最初使用该快照的 Attempt。

缺点：

*   一个快照会被多个 Attempt 复用。
*   单一 Attempt 外键不足以表达完整关系。

本设计推荐方案 A：由 Attempt 关联执行快照。

由于 `ai_task_attempts` 属于 `0003`，可在后续迁移中补充字段和外键，避免在 `0007` 中反向破坏已有迁移顺序。

### 技术重试规则

普通技术重试：

*   不创建新的业务 Prompt 版本。
*   不改变原始输入快照。
*   不改变原始有效模型参数。
*   Attempt 继续引用同一个执行快照。
*   可以记录本次 Attempt 实际使用的模型调用结果和错误信息。

如果确实需要调整模型参数或 Prompt 内容，应明确区分：

*   技术重试：复用原执行快照。
*   用户主动重新生成：创建新的业务执行和新的快照。
*   系统策略升级后重新生成：需要明确是否属于新的业务执行，不能伪装成原重试。

### 敏感数据要求

`input_snapshot` 和 `variable_values_snapshot` 不应直接保存密码、API Key、访问令牌或其他不必要的敏感信息。

建议：

1.  普通字段可以保存脱敏后的值。
2.  敏感字段只保存引用、摘要或经过脱敏的结构。
3.  Secret 类型变量不保存明文。
4.  原始输入哈希用于一致性验证，不代替访问控制。
5.  对快照读取设置独立权限。
6.  对快照内容设置合理保留期限，但不得随意删除仍被审核或审计引用的记录。

---

# 四、跨领域关系与迁移依赖

## 4.1 关系汇总

| 来源表 | 目标表 | 关系 | 说明 |
| --- | --- | --- | --- |
| stored\_files | organizations | 多对一 | 组织级文件归属 |
| stored\_files | users | 多对一 | 上传人 |
| file\_storage\_objects | stored\_files | 多对一 | 一个逻辑文件多个物理副本 |
| file\_storage\_objects | file\_storage\_configs | 多对一 | 物理对象使用的存储配置 |
| file\_attachments | stored\_files | 多对一 | 文件被多个业务对象引用 |
| file\_attachments | users | 多对一 | 附件关联操作人 |
| file\_storage\_configs | organizations | 多对一 | 组织级存储配置 |
| ai\_prompt\_templates | organizations | 多对一 | 组织级 Prompt |
| ai\_prompt\_templates | ai\_prompt\_versions | 一对多 | 模板拥有多个版本 |
| ai\_prompt\_versions | ai\_prompt\_variables | 一对多 | 一个版本包含多个变量 |
| ai\_prompt\_execution\_snapshots | ai\_tasks | 多对一 | 一个 Task 可以有多个业务执行快照 |
| ai\_prompt\_execution\_snapshots | ai\_prompt\_versions | 多对一 | 执行使用指定 Prompt 版本 |
| ai\_prompt\_execution\_snapshots | ai\_prompt\_templates | 多对一 | 执行对应模板 |
| ai\_prompt\_execution\_snapshots | 自身 | 自关联 | 指向原始快照 |

## 4.2 与既有迁移的依赖

| 依赖领域 | 涉及表 | 说明 |
| --- | --- | --- |
| 0001 身份组织 | users、organizations | 文件上传人、组织归属、Prompt 创建人 |
| 0002 项目需求 | requirement\_documents、requirement\_analyses | 需求源文件及分析附件 |
| 0003 AI 任务 | ai\_tasks、ai\_task\_attempts | Prompt 执行与重试关联 |
| 0005 测试用例 | test\_case\_\* | 用例附件、生成报告等 |

### 迁移实施原则

1.  `0006` 文件存储领域依赖 `0001` 的组织和用户表。
2.  `0007` Prompt 领域依赖 `0001` 的用户和组织表。
3.  Prompt 执行快照依赖 `0003` 的 `ai_tasks`。
4.  Attempt 对快照的引用可以在后续迁移中补充。
5.  `0002` 和 `0005` 中需要使用文件的业务字段，应根据最终关系模型补充专用外键。
6.  不能为了方便而将所有业务文件关联都改成多态关系。

`0006` 和 `0007` 不应被机械地规定为必须先后执行。实际 Alembic revision 依赖应依据真实外键关系确定。

---

# 五、文件领域旧数据迁移方案

## 5.1 已知旧数据来源

旧 SQLite 数据库存在 `documents` 表。

当前已知字段：

| 旧字段 | 已知含义 |
| --- | --- |
| file\_path | 文件路径 |
| file\_type | 文件类型 |
| file\_hash | 文件哈希 |
| page\_count | 页数 |
| char\_count | 字符数 |
| parsed\_content | 解析后的内容 |

以上仅为目前已确认的字段信息，不代表旧表完整字段清单。

## 5.2 迁移映射建议

| 旧字段 | 目标位置 | 处理方式 |
| --- | --- | --- |
| file\_path | file\_storage\_objects.object\_key 或迁移临时路径字段 | 需要检查文件实际存在 |
| file\_type | stored\_files.file\_extension / mime\_type | 根据真实值映射 |
| file\_hash | stored\_files.sha256 | 核对算法及格式，不符合时重新计算 |
| page\_count | 需求文档相关业务元数据 | 保留原值，不随意丢弃 |
| char\_count | 需求文档相关业务元数据 | 保留原值 |
| parsed\_content | 需求文档版本或解析结果领域 | 需要结合完整旧 Schema 确定 |

### 迁移注意事项

1.  不允许仅凭旧数据库路径就认定物理文件存在。
2.  对实际文件执行存在性检查。
3.  对文件重新计算 SHA-256。
4.  校验旧 `file_hash` 的算法与新字段定义是否一致。
5.  文件缺失时不能伪造 `object_status = active`。
6.  迁移失败或文件缺失必须留下可追踪记录。
7.  旧文件路径不能直接暴露给前端。
8.  旧文件迁移完成后，仍需验证业务文档与文件的关联关系。

文件迁移的具体批次、失败重试策略和物理清理窗口需要在实施阶段单独制定。

---

# 六、删除、归档与保留策略

## 6.1 文件逻辑删除

文件被删除时：

1.  设置 `stored_files.is_deleted = true`。
2.  写入 `deleted_at`。
3.  阻止新业务附件继续引用该文件。
4.  检查是否仍有有效业务引用。
5.  只有满足清理条件时，才安排物理对象删除。

## 6.2 物理对象清理

建议采用异步清理流程：

1.  查询已经逻辑删除且满足清理条件的文件。
2.  检查业务引用和保留策略。
3.  将物理对象状态改为 `deleting`。
4.  调用对应存储适配器删除物理文件。
5.  删除成功后记录 `deleted`。
6.  删除失败时保留错误信息并允许重试。

24 小时可以作为初始建议的延迟清理窗口，但不是已经冻结的业务规则。

## 6.3 Prompt 版本保留

1.  已发布 Prompt 版本不允许物理删除。
2.  被历史执行快照引用的 Prompt 版本必须保留。
3.  模板归档不等于删除版本。
4.  模板停用不影响历史执行记录读取。
5.  回滚通过重新发布旧版本完成。

## 6.4 Prompt 快照保留

执行快照需要满足审计和问题复现要求。

删除前必须确认：

*   是否仍有 AI Task 引用。
*   是否仍有 Attempt 引用。
*   是否仍有测试用例审核或生成记录引用。
*   是否受审计、合规或客户保留策略约束。

---

# 七、需要继续冻结的设计问题

以下问题目前属于待确认事项，不应直接写入最终 DDL 作为已确认规则。

| 编号 | 问题 | 当前建议 | 状态 |
| --- | --- | --- | --- |
| FS-01 | 文件是否允许跨组织复用物理对象 | 逻辑文件按组织隔离，物理层可以在内部复用，但不得泄露跨组织信息 | 待冻结 |
| FS-02 | 文件哈希是否需要组织内去重 | 第一版暂不强制去重 | 待冻结 |
| FS-03 | 文件删除后延迟多久清理 | 可先采用 24 小时建议值 | 待冻结 |
| FS-04 | 是否需要病毒扫描 | 保留扫描状态字段，扫描服务接入时再确定 | 待冻结 |
| FS-05 | 平台级存储配置与组织级配置的优先级 | 组织配置优先，平台配置兜底 | 待冻结 |
| FS-06 | 文件附件是否允许同一目标重复关联 | 由 attachment\_role 和业务场景确定 | 待冻结 |
| FS-07 | 平台级文件是否允许组织级业务引用 | 默认禁止，特殊资源通过明确授权机制开放 | 待冻结 |
| PR-01 | 平台 Prompt 与组织 Prompt 的覆盖规则 | 组织级模板优先，平台模板兜底 | 待冻结 |
| PR-02 | Prompt 版本是否允许发布后撤回 | 允许停用或回滚，但不修改历史版本 | 待冻结 |
| PR-03 | 变量定义是否完全以版本快照为准 | 发布版本的变量快照作为执行依据 | 待冻结 |
| PR-04 | 普通技术重试是否允许修改模型参数 | 不允许，必须复用原有效参数 | 待冻结 |
| PR-05 | 敏感输入是否允许存储加密原文 | 第一版建议仅保存脱敏内容和外部引用 | 待冻结 |
| PR-06 | Prompt 快照保留期限 | 根据审计和客户部署要求确定 | 待冻结 |
| PR-07 | Prompt 版本是否需要独立的审核和发布审批 | 第一版可由权限控制，审批流程后续扩展 | 待冻结 |

---

# 八、本部分设计验收标准

## 8.1 文件存储验收

- [ ] 逻辑文件元数据与物理对象分离。
- [ ] 同一逻辑文件支持多个物理副本。
- [ ] 每个逻辑文件最多一个有效主存储对象。
- [ ] 文件存储配置支持 Local、MinIO 和 S3。
- [ ] 存储凭据不以明文保存。
- [ ] 文件附件关系明确区分数据库外键和服务层校验。
- [ ] 需求文档源文件等强一致关系使用专用外键。
- [ ] 文件删除具备逻辑删除和异步物理清理机制。
- [ ] 旧文件迁移执行真实存在性与哈希校验。

## 8.2 Prompt 领域验收

- [ ] Prompt 模板与 Prompt 版本分离。
- [ ] 平台级模板和组织级模板具备明确作用范围。
- [ ] 同一模板的版本号唯一。
- [ ] 已发布版本不可原地修改。
- [ ] 发布版本必须属于当前模板。
- [ ] Prompt 变量绑定具体版本。
- [ ] 变量定义与发布快照保持一致。
- [ ] 执行快照可以追溯 Prompt 版本、输入和有效参数。
- [ ] 技术重试复用原始快照。
- [ ] 用户主动重新生成创建新的业务执行快照。
- [ ] 敏感变量不得明文进入执行快照。
- [ ] 历史执行引用的 Prompt 版本不得随意删除。

---

# 九、本部分结论

本部分完成文件存储与 AI Prompt 两个领域的字段级设计核对，共涉及 8 张目标表。

文件存储领域的核心是：

**逻辑文件、物理存储、业务附件和存储配置分离。**

AI Prompt 领域的核心是：

**模板、不可变版本、变量定义和执行快照分离。**

特别需要注意：

*   文件附件多态关联不等于数据库完整外键约束。
*   文件主存储对象需要明确唯一性和切换机制。
*   Prompt 已发布版本必须不可变。
*   Prompt 执行快照不能被技术重试覆盖。
*   AI Attempt 应引用明确的 Prompt 执行快照。
*   敏感输入不能因为需要复现就无条件写入数据库。

本部分仍属于字段级设计核对稿，后续必须结合实际旧 SQLite Schema、现有业务代码和完整 ER 关系进行复核，不能直接视为可执行 DDL。

**下一部分：第五部分——操作审计、系统配置与全库字段级约束交叉核对（0008 及跨领域关系）。**