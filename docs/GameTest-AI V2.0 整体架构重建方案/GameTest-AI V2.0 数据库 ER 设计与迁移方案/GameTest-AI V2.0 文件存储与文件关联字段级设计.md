# GameTest-AI V2.0 文件存储与文件关联字段级设计

**文档类型：** V2.0 数据库设计规范  
**设计范围：** 文件元数据、对象存储、业务文件关联、文件版本、上传与清理  
**设计状态：** 架构设计阶段，尚未实施

---

## 一、设计目标

V2.0 文件系统需要满足：

1.  支持本地独立部署和 SaaS 部署。
2.  支持本地文件系统、MinIO、S3 兼容对象存储。
3.  文件元数据与实际文件内容分离。
4.  文件可以关联多个业务对象。
5.  支持文件哈希、大小、类型、上传状态和存储位置管理。
6.  支持需求文档的版本管理。
7.  支持文件软删除、引用检查和延迟清理。
8.  不允许跨组织读取或关联文件。
9.  文件迁移期间可以保留旧 SQLite 文件路径映射。

核心原则：

**数据库保存文件元数据和业务关系，对象存储负责保存文件内容。**

不建议继续将文件内容直接作为业务表中的字段，也不建议让业务表直接依赖服务器本地绝对路径。

## 二、目标数据关系

```
stored_files
    │
    ├── file_storage_objects
    │       └── 实际存储位置
    │
    └── file_attachments
            ├── project
            ├── requirement_document
            ├── requirement_document_version
            ├── ai_task
            └── 其他业务对象
```

这里将文件元数据、物理存储对象、业务关联拆成三个层次。

## 三、目标数据表

### 3.1 stored\_files

**职责：** 统一管理文件元数据。它代表一个文件资源，不直接存储文件二进制内容。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 文件主键 |
| organization\_id | UUID | 是 | 所属组织 |
| original\_filename | VARCHAR(512) | 是 | 用户上传时的文件名 |
| display\_name | VARCHAR(512) | 否 | 页面展示名称 |
| file\_extension | VARCHAR(30) | 否 | 文件扩展名 |
| mime\_type | VARCHAR(255) | 否 | MIME 类型 |
| file\_size | BIGINT | 是 | 文件大小，单位字节 |
| checksum\_sha256 | CHAR(64) | 否 | 文件 SHA-256 |
| status | VARCHAR(30) | 是 | 文件状态 |
| uploaded\_by | UUID | 否 | 上传用户 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |
| deleted\_at | TIMESTAMPTZ | 否 | 软删除时间 |

建议状态：

*   uploading
*   available
*   failed
*   pending\_delete
*   deleted

设计说明：

1.  文件名只作为展示信息，不能作为文件唯一标识。
2.  checksum\_sha256 用于完整性校验和重复文件识别。
3.  同一文件名可以存在多个文件记录。
4.  不建议第一版直接按 SHA-256 全局合并文件，因为不同组织之间存在数据隔离要求。
5.  文件上传成功后才允许进入 available 状态。
6.  deleted\_at 用于记录逻辑删除时间，实际文件清理由后台任务执行。

### 3.2 file\_storage\_objects

**职责：** 管理文件实际存放的位置和存储后端信息。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 存储对象主键 |
| organization\_id | UUID | 是 | 所属组织 |
| file\_id | UUID | 是 | 对应文件 |
| storage\_provider | VARCHAR(30) | 是 | 存储后端类型 |
| storage\_bucket | VARCHAR(255) | 否 | Bucket 名称 |
| storage\_key | VARCHAR(1024) | 是 | 对象存储 Key |
| storage\_region | VARCHAR(100) | 否 | 存储区域 |
| storage\_config\_id | UUID | 否 | 存储配置引用 |
| is\_primary | BOOLEAN | 是 | 是否主存储位置 |
| status | VARCHAR(30) | 是 | 存储对象状态 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| verified\_at | TIMESTAMPTZ | 否 | 最近完整性验证时间 |

storage\_provider 建议：

*   local
*   minio
*   s3

status 建议：

*   pending
*   available
*   failed
*   deleted

设计说明：

1.  stored\_files 不保存实际存储路径。
2.  storage\_key 是对象存储内部标识，不直接返回给前端。
3.  文件下载通过后端授权接口生成短时有效访问地址，或由后端流式返回。
4.  第一版一个文件只需要一个主存储对象，但保留扩展多个存储副本的能力。
5.  独立部署可以使用 local 或 MinIO，SaaS 可以使用共享或独立 Bucket。

### 3.3 file\_attachments

**职责：** 建立文件与业务对象之间的关联。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 关联主键 |
| organization\_id | UUID | 是 | 所属组织 |
| file\_id | UUID | 是 | 文件 ID |
| resource\_type | VARCHAR(50) | 是 | 业务对象类型 |
| resource\_id | UUID | 是 | 业务对象 ID |
| attachment\_role | VARCHAR(50) | 否 | 文件用途 |
| sort\_order | INTEGER | 是 | 排序 |
| attached\_by | UUID | 否 | 关联操作用户 |
| created\_at | TIMESTAMPTZ | 是 | 关联时间 |

resource\_type 建议：

*   project
*   requirement\_document
*   requirement\_document\_version
*   requirement\_analysis
*   test\_case\_generation\_batch
*   ai\_task
*   export\_job

attachment\_role 建议：

*   source
*   reference
*   report
*   export
*   attachment

设计说明：

1.  一个文件可以被多个业务对象引用。
2.  删除业务对象时，优先解除关联，而不是直接删除文件。
3.  解除最后一个关联后，文件进入待清理状态。
4.  业务关联必须经过后端授权检查。
5.  resource\_type 和 resource\_id 属于多态关联，普通外键无法直接约束目标业务表，因此必须在服务层校验目标对象的存在性和组织归属。

重要补充：

如果某些核心关系必须由数据库强制约束，例如需求文档版本对应的源文件，建议使用专用关联表，而不是完全依赖多态关联。

### 3.4 file\_storage\_configs

**职责：** 管理组织使用的文件存储配置。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 配置主键 |
| organization\_id | UUID | 是 | 所属组织 |
| name | VARCHAR(255) | 是 | 配置名称 |
| provider | VARCHAR(30) | 是 | 存储类型 |
| bucket | VARCHAR(255) | 否 | Bucket |
| endpoint | VARCHAR(1024) | 否 | 服务地址 |
| region | VARCHAR(100) | 否 | 存储区域 |
| credential\_reference | VARCHAR(512) | 否 | 密钥引用 |
| is\_default | BOOLEAN | 是 | 是否默认配置 |
| status | VARCHAR(30) | 是 | 配置状态 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

安全要求：

*   不允许明文保存 Secret Key。
*   密钥应使用应用层加密或外部密钥管理系统。
*   credential\_reference 保存密钥引用，不保存明文密钥。
*   前端只能查看必要的非敏感配置。
*   修改存储配置必须有权限检查和审计记录。

第一版可以只支持一个默认存储配置，不需要立即做复杂的多存储管理界面。

---

## 四、需求文档与文件的关系

需求文档在 V2.0 中采用主体和版本分离设计：

```
requirement_documents
        │
        └── requirement_document_versions
                    │
                    └── stored_files
```

### 4.1 requirement\_documents

文档主体负责管理：

*   文档名称
*   所属项目
*   文档业务标识
*   当前版本
*   文档状态

### 4.2 requirement\_document\_versions

文档版本负责管理：

*   版本号
*   原始文件引用
*   文件哈希
*   解析内容
*   解析状态
*   页数和字符数
*   上传时间

建议版本表保留以下字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | UUID | 版本主键 |
| organization\_id | UUID | 所属组织 |
| document\_id | UUID | 文档主体 |
| version\_no | INTEGER | 版本号 |
| source\_file\_id | UUID | 原始文件 ID |
| parsed\_content | TEXT | 解析后的文本 |
| file\_hash | CHAR(64) | 文件内容哈希 |
| page\_count | INTEGER | 页数 |
| char\_count | INTEGER | 字符数 |
| parse\_status | VARCHAR(30) | 解析状态 |
| parse\_error | TEXT | 解析错误 |
| created\_by | UUID | 创建用户 |
| created\_at | TIMESTAMPTZ | 创建时间 |

parse\_status 建议：

*   pending
*   processing
*   completed
*   failed

设计说明：

1.  原始文件通过 source\_file\_id 关联 stored\_files。
2.  parsed\_content 是针对该版本解析后的内容快照。
3.  不建议每次读取文档时重新解析原始文件。
4.  文档版本创建后不应覆盖历史解析结果。
5.  requirement\_analyses 应绑定精确的 requirement\_document\_version\_id，而不是只绑定文档主体。

---

## 五、文件上传与下载流程

### 5.1 上传流程

```
用户选择文件
    ↓
后端验证用户和组织权限
    ↓
创建 stored_files 记录
    ↓
状态 = uploading
    ↓
上传至对象存储
    ↓
校验文件大小和 SHA-256
    ↓
创建 file_storage_objects
    ↓
状态 = available
    ↓
创建 file_attachments
    ↓
业务记录完成关联
```

上传失败时：

*   stored\_files 标记 failed。
*   记录错误信息或上传失败事件。
*   后台清理不完整对象。
*   用户可以重新上传。

### 5.2 下载流程

```
用户请求下载
    ↓
后端验证登录状态
    ↓
检查 organization_id
    ↓
检查业务资源访问权限
    ↓
检查文件是否 available
    ↓
读取存储对象
    ↓
返回短时签名 URL 或文件流
```

不能只验证用户是否知道文件 ID。

文件访问必须同时验证组织权限、业务对象权限和文件状态。

---

## 六、文件删除与生命周期

建议采用逻辑删除和延迟物理清理。

### 删除流程

1.  用户请求删除文件或解除业务关联。
2.  后端验证权限。
3.  检查是否仍有其他业务关联。
4.  如果仍有引用，只解除当前关联。
5.  如果没有引用，将文件标记为 pending\_delete。
6.  后台任务在保留期结束后再次检查引用。
7.  确认无引用后删除实际存储对象。
8.  更新文件状态为 deleted。

建议默认保留期：24 小时，可通过部署配置调整。

特别注意：

*   需求文档历史版本引用的文件不能因当前版本删除而被清理。
*   已完成的 AI 任务报告或审计附件可能仍需要保留。
*   删除操作应写入审计记录。
*   文件物理删除失败需要支持重试。

---

## 七、索引与约束

建议索引：

| 表 | 索引字段 | 用途 |
| --- | --- | --- |
| stored\_files | organization\_id, status, created\_at | 文件列表与状态 |
| stored\_files | organization\_id, checksum\_sha256 | 文件查重 |
| file\_storage\_objects | organization\_id, file\_id | 查找存储位置 |
| file\_storage\_objects | storage\_provider, storage\_bucket, storage\_key | 对象定位 |
| file\_attachments | organization\_id, file\_id | 文件引用查询 |
| file\_attachments | organization\_id, resource\_type, resource\_id | 业务对象附件查询 |
| file\_storage\_configs | organization\_id, is\_default | 默认存储配置 |

约束：

1.  一个组织最多一个默认存储配置。
2.  同一个文件同一个业务对象避免重复关联。
3.  storage\_key 应在同一存储配置范围