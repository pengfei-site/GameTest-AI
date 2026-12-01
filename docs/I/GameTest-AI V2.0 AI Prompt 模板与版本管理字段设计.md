# GameTest-AI V2.0 AI Prompt 模板与版本管理字段级设计

**文档类型：** V2.0 数据库设计规范  
**设计范围：** Prompt 模板、Prompt 版本、变量定义、发布管理、执行快照  
**设计状态：** 架构设计阶段，尚未实施

---

## 一、设计目标

V2.0 的 Prompt 管理需要满足：

1.  不同 AI 业务场景使用独立 Prompt 模板。
2.  Prompt 内容支持版本管理。
3.  Prompt 修改不影响已经执行的历史任务。
4.  支持草稿、发布、停用和回滚。
5.  支持 Prompt 变量定义和参数校验。
6.  每次 AI 执行都能追溯实际使用的 Prompt 版本。
7.  支持组织级 Prompt 配置与平台默认 Prompt。
8.  支持独立部署和 SaaS 部署。
9.  Prompt 的修改和发布需要权限控制及审计。

核心原则：

**Prompt 模板负责管理，Prompt 版本负责内容，AI 执行记录负责追溯。**

不能只在 AI 任务表中保存一个 Prompt 名称，也不能在代码中硬编码所有业务 Prompt。

## 二、业务场景划分

建议第一版建立以下 Prompt 场景：

| 场景编码 | 场景名称 | 用途 |
| --- | --- | --- |
| requirement\_analysis | 需求结构化分析 | 将需求文档解析为结构化需求 |
| test\_point\_generation | 测试点生成 | 根据需求分析生成测试点 |
| test\_point\_review | 测试点审核 | 检查测试点完整性和准确性 |
| test\_case\_generation | 测试用例生成 | 根据测试点生成候选用例 |
| test\_case\_review | AI Reviewer | 审查候选测试用例 |
| test\_case\_regeneration | 测试用例重新生成 | 根据反馈重新生成或修正用例 |

场景编码建议作为稳定的业务标识，不依赖中文显示名称。

## 三、目标数据关系

```
ai_prompt_templates
        │
        └── ai_prompt_versions
                │
                ├── ai_prompt_variables
                │
                └── ai_task
                        └── 保存执行快照
```

说明：

*   模板是逻辑上的 Prompt 身份。
*   版本是具体 Prompt 内容。
*   变量定义描述模板需要哪些输入。
*   AI Task 记录实际执行时使用的 Prompt 版本和输入快照。

## 四、目标数据表

### 4.1 ai\_prompt\_templates

**职责：** 管理 Prompt 模板主体。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 否 | 所属组织，NULL 表示平台级模板 |
| prompt\_key | VARCHAR(100) | 是 | 稳定业务标识 |
| name | VARCHAR(255) | 是 | 模板名称 |
| description | TEXT | 否 | 模板说明 |
| scene | VARCHAR(100) | 是 | 业务场景 |
| status | VARCHAR(30) | 是 | 模板状态 |
| default\_version\_id | UUID | 否 | 当前默认发布版本 |
| created\_by | UUID | 否 | 创建人 |
| updated\_by | UUID | 否 | 最近修改人 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |
| deleted\_at | TIMESTAMPTZ | 否 | 软删除时间 |

status 建议：

*   active
*   disabled
*   archived

设计说明：

1.  平台级模板 organization\_id 为空。
2.  组织级模板必须绑定 organization\_id。
3.  组织级模板可以覆盖平台默认模板，但不能修改平台模板。
4.  prompt\_key 在平台级和组织级分别保证唯一。
5.  组织级模板默认只能被本组织成员访问。
6.  模板删除采用软删除，历史版本仍保留。

### 4.2 ai\_prompt\_versions

**职责：** 保存 Prompt 每次修改后的完整版本。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 否 | 与模板所属范围一致 |
| prompt\_template\_id | UUID | 是 | 所属模板 |
| version\_no | INTEGER | 是 | 版本编号 |
| system\_prompt | TEXT | 否 | System Prompt |
| user\_prompt\_template | TEXT | 是 | User Prompt 模板 |
| output\_format | VARCHAR(30) | 是 | 输出格式 |
| output\_schema | JSONB | 否 | 结构化输出 Schema |
| model\_parameters | JSONB | 否 | 模型参数默认值 |
| status | VARCHAR(30) | 是 | 版本状态 |
| change\_note | TEXT | 否 | 修改说明 |
| created\_by | UUID | 否 | 创建人 |
| published\_by | UUID | 否 | 发布人 |
| published\_at | TIMESTAMPTZ | 否 | 发布时间 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

status 建议：

*   draft
*   published
*   retired

output\_format 建议：

*   text
*   json
*   json\_schema

model\_parameters 可保存：

*   temperature
*   top\_p
*   max\_tokens
*   response\_format
*   其他 Provider 支持的参数

设计说明：

1.  已发布版本不可直接修改内容。
2.  修改 Prompt 必须创建新版本。
3.  每个模板可以存在多个草稿版本，但默认只允许一个有效默认发布版本。
4.  发布新版本时不删除旧版本。
5.  回滚应通过重新指定默认版本完成，不应篡改旧版本历史。
6.  model\_parameters 是 Prompt 级建议值，最终执行参数仍应记录在 AI Task 或执行记录中。

### 4.3 ai\_prompt\_variables

**职责：** 定义 Prompt 模板所需的变量。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 否 | 所属组织范围 |
| prompt\_version\_id | UUID | 是 | 对应 Prompt 版本 |
| variable\_key | VARCHAR(100) | 是 | 变量名称 |
| display\_name | VARCHAR(255) | 是 | 展示名称 |
| data\_type | VARCHAR(30) | 是 | 数据类型 |
| description | TEXT | 否 | 变量说明 |
| is\_required | BOOLEAN | 是 | 是否必填 |
| default\_value | JSONB | 否 | 默认值 |
| validation\_rules | JSONB | 否 | 校验规则 |
| sort\_order | INTEGER | 是 | 排序 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

data\_type 建议：

*   string
*   integer
*   number
*   boolean
*   object
*   array

设计说明：

1.  变量定义必须属于某一个 Prompt 版本。
2.  不同版本允许调整变量定义。
3.  Prompt 执行前必须校验变量完整性。
4.  不允许直接将未经验证的用户输入拼接进系统级 Prompt。
5.  变量默认值不能替代必要业务输入。

例如测试用例生成 Prompt 可以定义：

*   project\_name
*   module
*   requirement\_content
*   test\_point\_content
*   output\_schema

### 4.4 ai\_prompt\_execution\_snapshots

**职责：** 保存每次 AI 执行时实际使用的 Prompt 和变量快照。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| ai\_task\_id | UUID | 是 | 对应 AI 任务 |
| prompt\_template\_id | UUID | 是 | 模板 ID |
| prompt\_version\_id | UUID | 是 | 版本 ID |
| rendered\_system\_prompt | TEXT | 否 | 渲染后的 System Prompt |
| rendered\_user\_prompt | TEXT | 是 | 渲染后的 User Prompt |
| input\_variables | JSONB | 是 | 实际输入变量快照 |
| output\_schema\_snapshot | JSONB | 否 | 执行时使用的输出 Schema |
| model\_parameters\_snapshot | JSONB | 否 | 实际模型参数 |
| content\_hash | CHAR(64) | 否 | Prompt 快照哈希 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

设计说明：

1.  每次 AI Task 执行都应保存快照。
2.  快照不能因为 Prompt 模板后续修改而变化。
3.  变量快照需要避免保存密码、API Key 等敏感信息。
4.  需求文档、测试点等业务输入是否完整复制到快照，应结合数据规模和数据保留策略决定；必要时保存业务数据版本 ID 和输入内容哈希。
5.  重试时必须明确是否复用原快照，不能静默切换到最新 Prompt 版本。

推荐策略：

*   同一次任务的普通重试默认复用原 Prompt 版本和输入快照。
*   用户主动要求重新生成时，创建新的业务执行任务和新的快照。
*   如确实需要更换 Prompt 版本，应产生可审计的新执行记录。

## 五、Prompt 版本发布流程

```
创建模板
    ↓
创建草稿版本
    ↓
配置 Prompt 内容和变量
    ↓
校验变量定义
    ↓
测试 Prompt 输出
    ↓
提交发布
    ↓
发布版本
    ↓
更新模板默认版本
    ↓
AI Task 使用指定版本执行
```

发布时应在一个数据库事务中完成：

1.  检查模板是否有效。
2.  检查版本是否为 draft。
3.  检查变量定义和 Prompt 内容。
4.  检查输出 Schema。
5.  更新版本状态。
6.  更新模板默认版本。
7.  写入操作审计记录。

## 六、平台模板与组织模板优先级

建议采用以下解析规则：

1.  如果组织配置了对应业务场景的有效覆盖模板，优先使用组织模板。
2.  否则使用平台默认模板。
3.  如果模板被禁用且不存在可用回退版本，则阻止任务执行并明确提示。
4.  不允许用户跨组织读取其他组织的 Prompt。

平台模板与组织模板不能仅靠 organization\_id 的普通唯一约束解决，需要使用部分唯一索引或独立的模板作用域约束。

建议唯一性：

*   平台级：UNIQUE(prompt\_key) WHERE organization\_id IS NULL
*   组织级：UNIQUE(organization\_id, prompt\_key) WHERE organization\_id IS NOT NULL

## 七、索引与约束

建议索引：

| 表 | 索引字段 | 用途 |
| --- | --- | --- |
| ai\_prompt\_templates | organization\_id, scene, status | 场景模板列表 |
| ai\_prompt\_templates | prompt\_key | 模板查找 |
| ai\_prompt\_versions | prompt\_template\_id, version\_no | 版本查询 |
| ai\_prompt\_versions | prompt\_template\_id, status | 草稿与发布状态 |
| ai\_prompt\_variables | prompt\_version\_id, sort\_order | 变量定义查询 |
| ai\_prompt\_execution\_snapshots | organization\_id, ai\_task\_id | 执行快照查询 |
| ai\_prompt\_execution\_snapshots | prompt\_version\_id, created\_at | 版本使用追踪 |

必须保证：

1.  版本号在同一个模板内唯一。
2.  变量名称在同一个 Prompt 版本内唯一。
3.  模板默认版本必须属于该模板。
4.  组织模板的版本 organization\_id 必须与模板一致。
5.  执行快照的 task、template、version 必须属于同一个组织且相互匹配。
6.  已发布 Prompt 版本内容不可被普通更新接口修改。

## 八、旧系统迁移策略

当前旧数据库初始化 SQL 中没有独立的 Prompt 模板和 Prompt 版本管理表。

因此本领域属于 V2.0 新增能力，不存在可以直接一对一迁移的旧数据库表。

迁移建议：

1.  从现有代码中盘点硬编码 Prompt。
2.  按需求分析、测试点生成、测试用例生成、AI Reviewer 分类。
3.  提取 System Prompt、User Prompt、输出 Schema 和模型参数。
4.  建立平台级初始模板。
5.  为每个模板创建初始发布版本。
6.  记录模板来源和初始版本说明。
7.  新旧 Prompt 输出进行对比测试。
8.  验证通过后再切换至数据库驱动的 Prompt 管理。

迁移阶段不要只从代码中提取 Prompt 文本，还应同时提取：

*   输入变量
*   Prompt 拼接逻辑
*   输出格式要求
*   JSON Schema
*   模型参数
*   重试和异常处理策略

否则仅仅把字符串搬进数据库，并不能真正完成 Prompt 与业务代码的解耦。

## 九、需要冻结的业务规则

正式实施前建议确认：

1.  组织是否允许自定义 Prompt？
2.  组织自定义 Prompt 是否需要管理员审批？
3.  是否需要 Prompt 测试沙箱？
4.  是否允许普通用户查看 Prompt 内容？
5.  是否需要支持不同模型使用不同 Prompt？
6.  Prompt 发布后是否立即对新任务生效？

建议第一版：

*   平台提供所有基础 Prompt。
*   Owner、Admin 可以创建组织级 Prompt。
*   普通 Tester 不允许修改 Prompt。
*   Prompt 发布前需要通过结构和输出格式校验。
*   发布新版本立即对新任务生效。
*   已创建任务继续使用原快照。
*   暂不实现复杂的 Prompt A/B 测试和灰度发布。

## 十、设计结论

V2.0 Prompt 管理分为四层：

1.  ai\_prompt\_templates：模板主体。
2.  ai\_prompt\_versions：不可覆盖的 Prompt 版本。
3.  ai\_prompt\_variables：版本级变量定义。
4.  ai\_prompt\_execution\_snapshots：每次执行的实际 Prompt 快照。

这样可以做到：

*   Prompt 可维护。
*   Prompt 可回滚。
*   Prompt 可按组织覆盖。
*   AI 执行可追溯。
*   历史任务可复现。
*   业务代码不再承担全部 Prompt 文本管理职责。

本设计属于目标结构规范，尚未实施。