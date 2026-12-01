# GameTest-AI V2.0 测试用例领域字段级数据库设计

**文档类型：** V2.0 数据库设计规范  
**设计范围：** 测试用例生成、候选用例、版本、自动校验、AI Reviewer、人工审核  
**设计状态：** 架构设计阶段，尚未实施  
**设计原则：** 历史可追溯、版本不可覆盖、审核有据可查、组织数据隔离

---

## 一、设计目标

测试用例领域负责承接已经生成的测试点，并完成测试用例的生成、编辑、校验、审核和版本管理。

V2.0 需要解决以下问题：

1.  测试用例生成批次与 AI 后台执行任务分离。
2.  每个生成批次必须记录当时选择的测试点及其内容快照。
3.  同一个候选用例允许产生多个内容版本。
4.  Python 自动校验必须绑定具体用例版本。
5.  AI Reviewer 的审查结果必须绑定具体用例版本。
6.  人工审核必须绑定具体用例版本。
7.  AI Reviewer 的人工确认必须绑定对应 Reviewer 记录及对应版本。
8.  所有业务记录支持组织隔离。
9.  旧版本数据可以迁移，且不能伪造缺失的审核人、审核时间等信息。

## 二、业务关系总览

```
test_case_generation_batches
    │
    ├── test_case_batch_points
    │       └── 保存测试点内容快照
    │
    └── test_case_candidates
            │
            ├── test_case_versions
            │       └── 用例 V1 / V2 / V3
            │
            ├── test_case_validations
            │       └── Python 校验记录
            │
            ├── test_case_review_records
            │       └── AI Reviewer 审查记录
            │               └── test_case_review_confirmations
            │
            └── test_case_manual_reviews
                    └── 人工审核记录
```

注意：上图是业务关系示意。V2.0 中，校验、Reviewer 和人工审核表都必须通过复合外键约束关联到正确的候选用例版本，不能只保存 candidate\_id。

---

## 三、现有数据库结构核对

当前 SQLite 数据库中，以下 8 张表已经存在。

| 当前表名 | 主要职责 |
| --- | --- |
| test\_case\_generation\_batches | 测试用例生成批次 |
| test\_case\_generation\_batch\_points | 生成批次选择的测试点 |
| test\_case\_candidates | AI 候选测试用例 |
| test\_case\_candidate\_versions | 候选用例版本 |
| test\_case\_validation\_records | Python 自动校验记录 |
| test\_case\_reviewer\_records | AI Reviewer 审查记录 |
| test\_case\_manual\_reviews | 人工审核记录 |
| test\_case\_reviewer\_confirmations | AI Reviewer 人工确认记录 |

### 3.1 当前已有字段

#### 1\. test\_case\_generation\_batches

*   id
*   project\_id
*   requirement\_analysis\_id
*   module
*   status
*   generation\_config\_json
*   total\_points
*   total\_candidates
*   error\_message
*   started\_at
*   completed\_at
*   created\_at

#### 2\. test\_case\_generation\_batch\_points

*   id
*   batch\_id
*   test\_point\_id
*   point\_id
*   point\_content\_json
*   collection\_validation\_report\_json
*   created\_at

现有唯一约束：

*   UNIQUE(batch\_id, test\_point\_id)
*   UNIQUE(batch\_id, id)

其中 point\_content\_json 是历史快照的重要基础，应在 V2.0 中继续保留其语义。

#### 3\. test\_case\_candidates

*   id
*   batch\_id
*   batch\_point\_id
*   candidate\_no
*   current\_content\_json
*   current\_version
*   manual\_review\_status
*   created\_at
*   updated\_at

现有唯一约束：

*   UNIQUE(batch\_id, batch\_point\_id, candidate\_no)
*   UNIQUE(id, batch\_id)

#### 4\. test\_case\_candidate\_versions

*   id
*   candidate\_id
*   version\_no
*   content\_json
*   change\_type
*   change\_note
*   created\_at

change\_type 当前允许：

*   ai\_generated
*   manual\_edit

现有唯一约束：

*   UNIQUE(candidate\_id, version\_no)
*   UNIQUE(candidate\_id, id)

#### 5\. test\_case\_validation\_records

*   id
*   candidate\_id
*   candidate\_version\_id
*   passed
*   error\_count
*   warning\_count
*   report\_json
*   created\_at

其中 passed 为 0/1，记录 Python 校验结果。

#### 6\. test\_case\_reviewer\_records

*   id
*   candidate\_id
*   candidate\_version\_id
*   overall\_status
*   summary
*   report\_json
*   model\_name
*   created\_at

overall\_status 当前允许：

*   passed
*   needs\_review
*   failed

#### 7\. test\_case\_manual\_reviews

*   id
*   candidate\_id
*   candidate\_version\_id
*   action\_type
*   comment
*   created\_at

action\_type 当前允许：

*   approved
*   rejected
*   modified

当前数据库要求 rejected 操作必须填写非空 comment。

#### 8\. test\_case\_reviewer\_confirmations

*   id
*   reviewer\_record\_id
*   candidate\_id
*   candidate\_version\_id
*   confirmation\_status
*   confirmation\_comment
*   confirmed\_by
*   confirmed\_at
*   created\_at

confirmation\_status 当前允许：

*   confirmed\_passed
*   confirmed\_issues
*   recheck\_required

当前表通过复合外键，将 Reviewer 确认记录关联到对应的 Reviewer 审查结果和用例版本。

---

## 四、V2.0 目标表设计

V2.0 建议保留现有 8 张表的业务职责，统一调整表名，并增加组织隔离、执行关联和审计字段。

所有表统一使用：

*   id：UUID 主键
*   organization\_id：所属组织
*   created\_at：创建时间
*   updated\_at：更新时间（适用时）

时间字段统一使用 PostgreSQL TIMESTAMPTZ。

### 4.1 test\_case\_generation\_batches

**职责：** 管理一次完整的测试用例生成业务批次。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| project\_id | UUID | 是 | 所属项目 |
| requirement\_analysis\_id | UUID | 是 | 关联需求分析 |
| module | VARCHAR(255) | 否 | 所属模块 |
| status | VARCHAR(30) | 是 | 业务批次状态 |
| generation\_config | JSONB | 否 | 生成配置快照 |
| total\_points | INTEGER | 是 | 选择的测试点数量 |
| total\_candidates | INTEGER | 是 | 生成候选用例数量 |
| error\_message | TEXT | 否 | 失败原因 |
| ai\_task\_id | UUID | 否 | 关联 AI 执行任务 |
| started\_at | TIMESTAMPTZ | 否 | 开始时间 |
| completed\_at | TIMESTAMPTZ | 否 | 完成时间 |
| created\_by | UUID | 否 | 发起用户 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

建议状态：

*   pending
*   queued
*   running
*   completed
*   failed
*   canceled

设计说明：

1.  业务批次与 ai\_tasks 分离。
2.  ai\_task\_id 关联后台执行任务，不再把任务执行状态和业务批次状态混为一谈。
3.  generation\_config 保存本次生成所使用的配置快照。
4.  历史批次不因项目当前配置变化而改变。
5.  关联项目和需求分析时必须保证 organization\_id 一致。

### 4.2 test\_case\_batch\_points

**职责：** 保存生成批次选择的测试点及其历史内容快照。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| batch\_id | UUID | 是 | 生成批次 |
| test\_point\_id | UUID | 是 | 原始测试点 ID |
| point\_id | VARCHAR(100) | 是 | 测试点业务编号 |
| point\_content\_snapshot | JSONB | 是 | 测试点内容快照 |
| collection\_validation\_report | JSONB | 否 | 集合级校验报告 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

约束：

*   UNIQUE(batch\_id, test\_point\_id)
*   UNIQUE(organization\_id, batch\_id, id)

设计说明：

point\_content\_snapshot 必须保留本次生成实际使用的测试点内容。

不能只保存 test\_point\_id。因为原始测试点后续可能被修改、删除或恢复，历史生成批次仍然必须能够还原当时的输入。

collection\_validation\_report 用于记录本批次选点集合级别的校验结果，不替代单条测试用例校验。

### 4.3 test\_case\_candidates

**职责：** 保存 AI 生成的候选测试用例主体及当前状态。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| batch\_id | UUID | 是 | 所属生成批次 |
| batch\_point\_id | UUID | 是 | 来源测试点快照 |
| candidate\_no | INTEGER | 是 | 批次内候选编号 |
| current\_version\_id | UUID | 否 | 当前版本 ID |
| current\_version\_no | INTEGER | 是 | 当前版本号 |
| current\_content\_snapshot | JSONB | 是 | 当前内容快照 |
| manual\_review\_status | VARCHAR(30) | 是 | 当前人工审核状态 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |
| updated\_at | TIMESTAMPTZ | 是 | 更新时间 |

建议状态：

*   pending
*   approved
*   rejected
*   modified

约束：

*   UNIQUE(batch\_id, batch\_point\_id, candidate\_no)
*   UNIQUE(organization\_id, batch\_id, id)
*   current\_version\_id 必须属于当前 candidate。

设计说明：

current\_content\_snapshot 是当前版本的读取优化字段，真正的历史版本以 test\_case\_versions 为准。

current\_version\_id 是目标结构中推荐新增的明确版本指针。它应通过复合外键保证引用的版本属于当前候选用例。

### 4.4 test\_case\_versions

**职责：** 保存候选测试用例的每一次内容版本。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| candidate\_id | UUID | 是 | 所属候选用例 |
| version\_no | INTEGER | 是 | 版本编号 |
| content | JSONB | 是 | 完整用例内容 |
| change\_type | VARCHAR(30) | 是 | 版本变更来源 |
| change\_note | TEXT | 否 | 变更说明 |
| created\_by | UUID | 否 | 创建用户 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

change\_type 建议：

*   ai\_generated
*   manual\_edit
*   ai\_regenerated
*   imported

约束：

*   UNIQUE(candidate\_id, version\_no)
*   UNIQUE(organization\_id, candidate\_id, id)

设计说明：

1.  已生成的版本不可原地覆盖。
2.  人工修改必须新增版本。
3.  AI 重新生成必须新增版本。
4.  历史版本永久保留，除非按平台的数据保留策略执行明确的数据清理。
5.  每次新版本创建后，更新候选用例的 current\_version\_id 和 current\_version\_no。

### 4.5 test\_case\_validations

**职责：** 保存 Python 自动校验记录。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| candidate\_id | UUID | 是 | 候选用例 |
| candidate\_version\_id | UUID | 是 | 被校验的精确版本 |
| validator\_version | VARCHAR(100) | 否 | 校验器版本 |
| passed | BOOLEAN | 是 | 是否通过 |
| error\_count | INTEGER | 是 | 错误数量 |
| warning\_count | INTEGER | 是 | 警告数量 |
| report | JSONB | 是 | 完整校验报告 |
| created\_at | TIMESTAMPTZ | 是 | 校验时间 |

设计说明：

1.  每次校验都生成一条独立记录。
2.  同一版本可以重复校验。
3.  必须绑定 candidate\_id 和 candidate\_version\_id。
4.  validator\_version 用于识别校验规则变化，便于复现历史校验结果。

### 4.6 test\_case\_review\_records

**职责：** 保存 AI Reviewer 对候选用例的审查记录。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| candidate\_id | UUID | 是 | 候选用例 |
| candidate\_version\_id | UUID | 是 | 被审查的精确版本 |
| ai\_task\_id | UUID | 否 | 对应 AI 任务 |
| overall\_status | VARCHAR(30) | 是 | 审查结果 |
| summary | TEXT | 否 | 审查摘要 |
| report | JSONB | 是 | 完整审查报告 |
| provider\_id | UUID | 否 | AI Provider |
| model\_config\_id | UUID | 否 | 模型配置 |
| model\_name | VARCHAR(255) | 否 | 实际使用模型 |
| prompt\_version\_id | UUID | 否 | 使用的 Prompt 版本 |
| created\_at | TIMESTAMPTZ | 是 | 审查时间 |

overall\_status：

*   passed
*   needs\_review
*   failed

设计说明：

1.  每次 AI Reviewer 执行均保留独立记录。
2.  审查记录绑定用例的精确版本。
3.  保存模型和 Prompt 版本，有利于审查结果复现。
4.  AI Reviewer 失败不应覆盖此前成功的审查记录。
5.  ai\_task\_id 用于追踪实际执行过程。

### 4.7 test\_case\_manual\_reviews

**职责：** 保存人工对候选用例的审核操作记录。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| candidate\_id | UUID | 是 | 候选用例 |
| candidate\_version\_id | UUID | 是 | 被审核的精确版本 |
| reviewer\_user\_id | UUID | 否 | 审核用户 |
| action\_type | VARCHAR(30) | 是 | 审核动作 |
| comment | TEXT | 否 | 审核意见 |
| created\_at | TIMESTAMPTZ | 是 | 审核时间 |

action\_type：

*   approved
*   rejected
*   modified

设计说明：

1.  每次审核操作新增一条记录。
2.  拒绝时必须填写原因。
3.  修改后应创建新的用例版本。
4.  历史审核记录不能因为当前审核状态改变而被覆盖。
5.  reviewer\_user\_id 关联 users，删除用户时不应级联删除历史审核记录。

### 4.8 test\_case\_review\_confirmations

**职责：** 保存用户对 AI Reviewer 审查结论的人工确认结果。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 是 | 主键 |
| organization\_id | UUID | 是 | 所属组织 |
| reviewer\_record\_id | UUID | 是 | AI Reviewer 审查记录 |
| candidate\_id | UUID | 是 | 候选用例 |
| candidate\_version\_id | UUID | 是 | 对应的精确版本 |
| confirmed\_by | UUID | 是 | 确认用户 |
| confirmation\_status | VARCHAR(30) | 是 | 确认结果 |
| confirmation\_comment | TEXT | 否 | 确认说明 |
| confirmed\_at | TIMESTAMPTZ | 是 | 确认时间 |
| created\_at | TIMESTAMPTZ | 是 | 创建时间 |

confirmation\_status：

*   confirmed\_passed
*   confirmed\_issues
*   recheck\_required

设计说明：

1.  必须关联一条真实存在的 Reviewer 审查记录。
2.  必须确保 Reviewer 记录、候选用例、用例版本三者完全一致。
3.  同一 Reviewer 记录是否允许多次确认，应通过业务规则明确；建议第一版只允许一条有效确认记录，后续变更通过新的审计记录体现。
4.  confirmed\_by 必须关联组织内有相应权限的用户。

---

## 五、关键数据库约束

### 5.1 组织隔离

以上 8 张表全部增加 organization\_id。

所有跨表关联都必须验证组织一致性。

例如：

*   batch\_points.batch\_id 必须属于相同 organization\_id 的 generation\_batch。
*   candidates.batch\_id 和 batch\_point\_id 必须属于同一个批次。
*   versions.candidate\_id 必须属于相同组织的 candidate。
*   validations、review\_records、manual\_reviews 必须引用相同组织的 candidate 和 version。
*   confirmations 必须引用相同组织的 Reviewer 记录及用例版本。

建议采用复合外键：

`(organization_id, candidate_id, candidate_version_id)`

引用：

`test_case_versions(organization_id, candidate_id, id)`

不能仅依赖前端传入 organization\_id。

### 5.2 用例版本不可覆盖

test\_case\_versions 应采用追加式写入：

*   禁止通过普通业务接口修改历史 content。
*   修改内容必须插入新版本。
*   删除候选用例不能级联删除历史版本。
*   审核、校验和 Reviewer 记录保留原版本引用。

### 5.3 当前版本一致性

test\_case\_candidates.current\_version\_id 必须引用自己的版本记录。

建议使用复合外键：

`(organization_id, id, current_version_id)`

引用：

`test_case_versions(organization_id, candidate_id, id)`

其中候选用例的 id 对应版本表的 candidate\_id。

同时通过事务保证 current\_version\_no 与当前版本记录一致。

### 5.4 审核与校验历史一致性

以下记录都必须绑定具体版本：

*   test\_case\_validations
*   test\_case\_review\_records
*   test\_case\_manual\_reviews
*   test\_case\_review\_confirmations

不能只保存 candidate\_id，否则候选用例更新后，无法准确判断某次审核针对的是哪个版本。

---

## 六、索引设计

建议建立以下索引：

| 表 | 索引字段 | 用途 |
| --- | --- | --- |
| test\_case\_generation\_batches | organization\_id, project\_id, created\_at | 项目批次列表 |
| test\_case\_generation\_batches | organization\_id, status, created\_at | 批次状态筛选 |
| test\_case\_batch\_points | organization\_id, batch\_id | 查询批次选点 |
| test\_case\_candidates | organization\_id, batch\_id | 查询批次候选用例 |
| test\_case\_candidates | organization\_id, manual\_review\_status | 审核状态筛选 |
| test\_case\_versions | organization\_id, candidate\_id, version\_no | 版本查询 |
| test\_case\_validations | organization\_id, candidate\_id, created\_at | 校验历史 |
| test\_case\_review\_records | organization\_id, candidate\_id, created\_at | Reviewer 历史 |
| test\_case\_manual\_reviews | organization\_id, candidate\_id, created\_at | 人工审核历史 |
| test\_case\_review\_confirmations | organization\_id, reviewer\_record\_id | Reviewer 确认查询 |

唯一索引和复合外键所需的父键索引应在正式 DDL 中一并定义。

---

## 七、旧数据库迁移映射

| 旧表 | V2.0 目标表 | 迁移处理 |
| --- | --- | --- |
| test\_case\_generation\_batches | test\_case\_generation\_batches | 增加 organization\_id、ai\_task\_id 等 |
| test\_case\_generation\_batch\_points | test\_case\_batch\_points | point\_content\_json 迁移为 point\_content\_snapshot |
| test\_case\_candidates | test\_case\_candidates | 增加 current\_version\_id |
| test\_case\_candidate\_versions | test\_case\_versions | 保留版本历史 |
| test\_case\_validation\_records | test\_case\_validations | 保留校验报告及版本关联 |
| test\_case\_reviewer\_records | test\_case\_review\_records | 保留 Reviewer 报告及模型信息 |
| test\_case\_manual\_reviews | test\_case\_manual\_reviews | 保留审核动作和意见 |
| test\_case\_reviewer\_confirmations | test\_case\_review\_confirmations | 保留 Reviewer 人工确认 |

### 7.1 迁移注意事项

1.  旧表没有 organization\_id，需要通过项目归属关系回填。
2.  旧表没有 created\_by 的地方不能猜测用户。
3.  旧版本没有 validator\_version、prompt\_version\_id 等信息时允许为空。
4.  current\_version\_id 应根据旧 candidate\_id 与 current\_version 映射到真实版本记录。
5.  必须检查旧 current\_version 与实际版本记录是否一致。
6.  对缺失的历史版本不能凭空生成内容。
7.  迁移前应统计孤儿记录、重复版本号和无效关联。

### 7.2 必须执行的数据验收

*   每个候选用例至少有一条有效版本记录。
*   current\_version\_id 指向该候选用例自己的版本。
*   current\_version\_no 与版本号一致。
*   每条校验记录都能找到对应版本。
*   每条 Reviewer 记录都能找到对应版本。
*   每条人工审核记录都能找到对应版本。
*   每条 Reviewer 确认记录都能找到对应 Reviewer 记录。
*   所有跨表关联的 organization\_id 一致。
*   历史审核数量、校验数量、Reviewer 数量迁移前后保持一致。

---

## 八、需要在完整数据库设计阶段冻结的业务规则

以下规则涉及业务行为，不能只靠数据库字段决定：

1.  人工修改候选用例后，是否自动触发 Python 校验？
2.  人工修改后，是否自动触发 AI Reviewer 重新审查？
3.  旧版本已经通过审核，但新版本尚未审核时，候选用例整体应处于什么状态？
4.  AI Reviewer 的人工确认是否允许修改或撤销？
5.  候选用例被拒绝后，是否允许重新生成或重新编辑？
6.  一个候选用例是否允许多个有效的人工审核记录？
7.  AI Reviewer 失败是否允许人工审核继续进行？

**建议的默认原则：**

*   新版本创建后，旧版本的审核结果仍然保留，但不能直接视为新版本已通过审核。
*   新版本需要重新校验、重新审查。
*   人工审核与 AI Reviewer 审查相互独立，分别记录。
*   所有审核状态都应明确对应版本，避免出现“当前候选用例已通过”但实际通过的是旧版本的情况。

---

## 九、本领域设计结论

V2.0 测试用例领域继续沿用当前业务流程，但要进一步强化版本、审查和组织隔离能力。

最重要的三个设计要求：

1.  **候选用例与版本分离：** 候选用例代表业务主体，版本表保存不可覆盖的历史内容。
2.  **所有审查绑定版本：** Python、AI Reviewer、人工审核和 Reviewer 确认都必须追溯到精确版本。
3.  **批次保留输入快照：** 测试点内容变化不能影响历史用例生成批次。

本设计属于目标结构规范，不代表这些字段和约束已经存在于当前 SQLite 数据库中。