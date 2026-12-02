# GameTest-AI V2.0 核心业务规则冻结与 ER 关系模型

**文档类型：** 数据库业务规则与关系模型  
**适用版本：** GameTest-AI V2.0  
**设计阶段：** 数据库设计冻结  
**当前状态：** 待业务确认  
**目标：** 为 PostgreSQL DDL、后端 API 和前端业务流程提供统一依据

---

# 一、V2.0 核心业务主链路

GameTest-AI 的核心不是简单的需求文档管理，而是围绕需求逐步生成、审核和维护测试资产。

建议将核心业务主链路确定为：

```
用户登录
   │
   ▼
选择组织
   │
   ▼
进入项目
   │
   ▼
上传需求文档
   │
   ▼
生成需求文档版本
   │
   ▼
需求分析
   │
   ▼
问题确认
   │
   ▼
生成测试点
   │
   ▼
测试点审核与维护
   │
   ▼
选择测试点
   │
   ▼
生成测试用例
   │
   ▼
Python 规则校验
   │
   ▼
AI Reviewer 审查
   │
   ▼
人工审核
   │
   ▼
Reviewer 确认
   │
   ▼
形成正式测试用例资产
```

这条链路是整个系统的数据组织核心。

但必须区分三个概念：

*   业务对象：用户实际管理的需求、测试点、测试用例。
*   业务批次：一次生成或处理活动。
*   AI 任务：后台异步执行过程。

三者不能混为一谈。

---

# 二、身份与组织规则

## 2.1 用户账户

用户账户独立于组织存在。

一个用户可以：

*   注册一个账户。
*   加入多个组织。
*   在不同组织拥有不同角色。
*   在不同组织访问不同项目和业务数据。

用户注销或退出组织，不应该直接删除历史业务记录。

## 2.2 组织创建

建议第一版规则：

1.  用户完成邮箱注册和验证。
2.  用户创建组织。
3.  创建者自动成为该组织 Owner。
4.  Owner 可以邀请其他成员。
5.  成员接受邀请后建立 `memberships` 记录。

## 2.3 角色体系

第一版固定五种角色：

| 角色 | 主要权限 |
| --- | --- |
| Owner | 组织全部管理权限 |
| Admin | 成员、项目和组织配置管理 |
| Test Lead | 需求、测试点、用例和审核管理 |
| Tester | 业务数据查看、生成和编辑 |
| Viewer | 只读访问 |

权限通过权限码控制，不在业务代码中到处硬编码角色名称。

例如：

*   `project.read`
*   `project.create`
*   `requirement.update`
*   `test_point.generate`
*   `test_point.approve`
*   `test_case.generate`
*   `test_case.edit`
*   `test_case.review`
*   `organization.member.manage`
*   `organization.settings.manage`

第一版暂不开放自定义角色编辑器。

---

# 三、需求文档与版本规则

## 3.1 文档主体与文档版本

采用两层结构：

*   `requirement_documents`：文档主体。
*   `requirement_document_versions`：具体内容版本。

一个文档主体可以拥有多个版本。

示例：

| 文档 | 版本 | 内容 |
| --- | --- | --- |
| 战斗系统需求 | V1 | 初始需求 |
| 战斗系统需求 | V2 | 增加暴击规则 |
| 战斗系统需求 | V3 | 修改伤害计算 |

## 3.2 版本规则

以下规则已冻结：

1. 已创建的需求文档版本不可直接覆盖或原位修改。
2. 用户成功上传并通过校验、解析后，必须创建新的文档版本；新版本自动成为该文档主体的当前版本。
3. 历史版本继续保留，允许查看、下载和追溯；不提供将历史版本手动切换为当前版本的功能。
4. 每次需求分析必须绑定发起分析时对应的具体文档版本。
5. 上传新版本只更新文档主体的 `current_version_id`，不得修改或迁移既有分析绑定的 `document_version_id`，历史分析结果和问题确认记录保持不变。
6. 用户可以查看历史版本，但普通文档更新接口不得直接设置 `current_version_id`。
7. 删除文档主体时，需要检查关联的分析、测试点和文件，不允许直接级联删除历史资产。

### 3.2.1 新版本上传与当前版本切换

新版本创建由后端文档服务统一执行，前端不得自行更新当前版本指针：

1. 文件上传、格式校验及内容解析成功后，后端开始创建版本事务；任一前置步骤失败，不产生新版本，也不改变当前版本。
2. 后端先锁定对应的 `requirement_documents` 主体行（`SELECT ... FOR UPDATE`），验证组织、项目及文档状态。
3. 在锁内分配下一个文档内递增版本号，创建不可变的 `requirement_document_versions` 记录。
4. 在同一数据库事务内将 `requirement_documents.current_version_id` 指向新版本；版本记录和当前指针必须原子提交。
5. 并发上传按取得文档主体行锁的顺序串行创建版本；版本号唯一约束作为数据库兜底，事务失败时整体回滚并按文件服务规则清理孤立对象。
6. 不提供历史版本回退、设置当前版本或任意修改当前版本指针的业务接口。当前版本只能由成功创建新版本的服务流程自动推进。
7. 已归档文档不得通过普通上传流程创建新版本；如需重新启用，应走单独的文档生命周期操作，不得借上传隐式解除归档。

## 3.3 分析与问题确认

`requirement_analyses` 必须关联：

*   organization\_id
*   project\_id
*   document\_id
*   document\_version\_id

问题确认记录必须关联具体分析。

例如：

```
需求文档 V1
   └── 分析 A
        ├── 问题 1：已确认
        └── 问题 2：待确认

需求文档 V2
   └── 分析 B
        ├── 问题 1：已确认
        └── 问题 2：已重新识别
```

V2 的分析不能修改 V1 的问题确认历史。

### 3.3.1 待确认问题稳定标识与确认历史

- 最终分析结果的 `analysis_result.open_questions[]` 中，每个问题必须包含服务端生成的 `question_key`；该值为 UUID 字符串，不使用问题文本、数组下标或模型生成的 ID 作为长期标识。
- 后端在最终分析结果持久化时，将同一 `question_key` 写入 JSONB 问题对象和 `requirement_question_resolutions` 初始记录；初始 revision 为 1、状态为 `pending`。分析结果与初始问题记录必须在同一事务中提交。
- `question_key` 在同一个 `requirement_analysis_id` 范围内稳定；同一问题的后续确认/修改沿用原 key，递增 `revision_number`，并追加新记录，不覆盖旧记录。
- 重新分析会产生新的 Analysis 和新的 question_key；旧 Analysis 的问题确认记录继续保留，但不能继承或满足新 Analysis 的门禁。
- 最新问题状态按同一 Analysis、同一 question_key 的最大 revision_number 读取。**只有 `confirmed` 属于已解决状态**；`pending`、`rejected`、`deferred`、`needs_more_information` 均属于未解决状态。任何后续 revision 都以最新状态为准，历史 `confirmed` 不能覆盖更新的未解决状态。
- `open_questions` 为空时不生成问题确认记录；该分析可直接进入后续测试点生成资格检查。

### 3.3.2 测试点生成问题门禁服务契约

1. 测试点生成服务必须读取文档主体的 `current_analysis_id`，并验证当前 Analysis 状态为 succeeded；不存在当前有效分析时拒绝生成。
2. 生成任务创建事务先锁定 `requirement_documents` 主体行，再锁定当前 `requirement_analyses` 行（`SELECT ... FOR UPDATE`），以稳定当前分析指针并与问题确认写入串行化。
3. 服务从当前 Analysis 的 `analysis_result.open_questions[]` 读取预期 question_key 集合，并与 `requirement_question_resolutions` 的问题键集合核对；缺少问题记录、存在重复/不匹配映射或最新 revision 缺失时必须 fail-closed。
4. 对每个 question_key，读取最大 revision_number 对应的最新 `resolution_status`；**只有 `confirmed` 可以通过门禁**。最新状态为 `pending`、`rejected`、`deferred` 或 `needs_more_information` 时，均拒绝启动测试点生成。
5. 任意问题最新状态不是 `confirmed` 时，返回 `REQUIREMENT_QUESTIONS_UNRESOLVED`，并附上 `question_key`、问题内容和最新状态；`open_questions` 与数据库问题记录映射不一致、缺失或重复时返回 `REQUIREMENT_QUESTION_MAPPING_INVALID`。
6. 只有门禁通过后，才能在同一事务中创建测试点批次、AI Task、批次-Task 关联和 Outbox 事件；门禁失败不得留下部分批次或任务记录。
7. 问题确认服务追加 revision 前必须锁定所属 Analysis 行；与生成任务创建事务使用相同 Analysis 锁，避免确认状态在检查和任务创建之间发生竞态。生成任务创建与问题确认更新均遵循“文档主体行（如需读取/校验当前指针）→ Analysis 行”的锁顺序；完成门禁读取到创建批次、Task、关联及 Outbox 事件提交期间持续持有锁。
8. 新分析成功切换当前指针由 P0-02 的文档主体行锁保护；生成任务创建也先锁文档主体，因此并发切换时只会使用事务取得锁后读到的当前 Analysis。
9. 该门禁由后端业务服务强制执行，前端状态仅用于展示；AI Reviewer 是否启用、跳过或失败均不能改变需求问题状态，也不能绕过本门禁。



---

## 3.4 Requirement Analysis Job 与分析结果

`requirement_analysis_jobs` 是一次完整需求分析业务流程的实体，与 `ai_tasks`、`ai_task_attempts` 分层。

关系定义：

- 一个 Job 固定绑定一个组织、项目、需求文档主体和具体文档版本。
- 一个 Job 可以关联一个或多个 AI Task；通过 `ai_tasks.requirement_analysis_job_id` 专用外键表达一对多关系。
- 一个 AI Task 最多归属一个需求分析 Job；需求分析 Task 的 `task_type` 为 `requirement_analysis`，且 `project_id` 必须与 Job 项目一致，由组织与项目复合外键强制保证。
- 一个 AI Task 可以有多个 Attempt；技术重试只创建新的 Attempt，不创建新的 Task 或 Job。
- 一个 Job 最多关联一条最终 `requirement_analyses` 结果记录；分析结果通过 `requirement_analyses.job_id` 关联 Job。
- 中间阶段输出保留在对应 Task / Attempt 的结果和事件中，不创建多条最终分析记录冒充一个 Job 的多个最终结果。
- 新创建的需求分析结果必须绑定 Job；仅迁移中无法从旧数据证明 Job 归属的历史分析允许 `job_id` 为空，并标记为 legacy，记录迁移异常或说明。
- Job 成功完成必须与最终分析结果持久化保持一致；Job、Task、Attempt 各自维护状态，不互相覆盖。
- 同一需求文档主体的当前有效分析由 `requirement_documents.current_analysis_id` 指向；该指针与 `current_version_id` 独立，上传新文档版本不清空旧的当前有效分析。
- 每条成功完成的分析取得文档范围内递增的 `completion_sequence`；按成功完成事务顺序排序，不按 Job 创建时间、分析创建时间或启动时间排序。
- 成功完成时必须先锁定对应 `requirement_documents` 行（`SELECT ... FOR UPDATE`），再在同一事务内写入分析结果、Job/Analysis 成功状态、完成时间、完成序号和当前有效分析指针。
- 并发成功完成通过文档行锁串行化；后提交的成功完成事件取得更大序号并成为当前有效分析。
- 失败、取消、未完成或最终结果未持久化的 Job 不得改变当前有效分析指针；原当前有效分析继续有效。
- 当前指针只能引用同一组织、项目和文档主体下的分析；业务服务必须确保被指向的分析状态为 succeeded。

用户主动重新分析创建新 Job；系统技术重试沿用原 Job 和 Task，并新增 Attempt。

### 状态边界

| 层级 | 状态职责 | 核心规则 |
| --- | --- | --- |
| Job | 完整业务流程 | pending → queued → running → succeeded / failed / canceled；终态不可重新打开 |
| Task | 单个 AI 工作项 | pending → queued → running；Attempt 可重试时 Task 回到 queued；成功、失败、取消为终态 |
| Attempt | 单次技术执行 | pending / queued → running → succeeded / failed / canceled；终态不可复用 |

- Attempt 失败但仍可重试时，Task 保持同一 ID 并重新排队，Job 保持 running；只新增 Attempt。
- 必需 Task 耗尽重试后进入 failed，Job 随之失败；用户取消 Job 时，未终结 Task 进入取消流程。
- Job 只有在所有必需 Task 成功且最终分析结果持久化后才可 succeeded；Job、Analysis 成功状态及文档当前有效分析指针必须在同一事务中完成更新。
- 具体状态转换、时间戳和数据库约束以 0002 / 0003 DDL 设计为准。

# 四、AI 任务规则

## 4.1 三层模型

```
需求分析业务流程：
Requirement Analysis Job
   ├── AI Task 1
   │      └── Attempt 1..N
   ├── AI Task 2（可选）
   │      └── Attempt 1..N
   └── 最终 Requirement Analysis 结果（0..1）

其他生成业务：
业务批次
   └── AI Task
          └── AI Attempt
                 ├── Task Events
                 ├── Usage Records
                 └── Prompt Snapshots
```

每层职责：

| 层级 | 负责内容 |
| --- | --- |
| 业务对象 | 保存长期业务资产 |
| 业务批次 | 保存一次业务生成或处理活动 |
| AI Task | 管理异步任务 |
| AI Attempt | 管理一次执行尝试 |
| Task Event | 记录进度与状态变化 |
| Usage Record | 记录单次模型调用用量 |
| Prompt Snapshot | 保存执行时使用的 Prompt 快照 |

## 4.2 重试规则

建议区分三种情况。

**情况 A：系统自动重试**

例如模型请求超时。

*   保留原业务批次。
*   保留原 AI Task。
*   新增 Attempt。
*   保留上一次失败记录。
*   不覆盖已有 Token 消耗。

**情况 B：用户主动重试失败任务**

*   保留原业务批次。
*   创建新的执行 Attempt。
*   保留原始输入和 Prompt 版本。
*   记录本次重试来源。

**情况 C：用户主动重新生成**

例如用户修改了生成要求，希望重新生成一批测试点。

*   创建新的业务批次和新的 AI Task；原批次、Task、Attempt 与结果完整保留。
*   通过 `ai_task_regeneration_sources` 为新 Task 逐条记录来源 Task、来源批次和实际使用的来源测试点历史版本；一次重新生成可以引用多个来源。
*   新 Task 保存本次实际输入快照；关系表保存正式来源外键，二者不可互相替代。
*   来源批次必须与新任务属于同一组织和项目，且创建时不得为 `obsolete`；来源历史版本必须确实属于所记录的来源批次。
*   来源 Task、批次和历史版本采用限制删除策略；归档/obsolete 不切断历史来源关系。
*   连续重新生成形成逐跳来源链；每次重新生成只记录直接来源，不覆盖或压缩前序链路。
*   新批次、新 Task、批次任务关联及来源关系在同一事务中提交；来源校验失败整体回滚。
*   同一请求通过新 Task 的幂等键防重复创建；来源关系唯一约束防止同一来源版本在同一新 Task 中重复登记。

这样才能准确区分技术重试与业务重新生成。

## 4.3 AI Task 状态

统一使用：

| 状态 | 含义 |
| --- | --- |
| pending | 等待提交 |
| queued | 已进入任务队列 |
| running | 正在执行 |
| succeeded | 执行成功 |
| failed | 执行失败 |
| canceled | 用户或系统取消 |

状态变化必须由后端任务管理服务控制。

不允许前端直接修改 AI Task 状态。

---

# 五、测试点规则

## 5.1 测试点主体与历史

采用：

*   `test_points`
*   `test_point_histories`
*   `test_point_batches`

测试点主体负责当前资产，历史表负责版本追溯，批次负责生成过程。

## 5.2 测试点生成规则

一次测试点生成：

1.  选择需求分析结果。
2.  创建测试点生成批次。
3.  创建关联 AI Task。
4.  执行生成。
5.  保存生成结果。
6.  进入审核或维护流程。

生成批次与 AI Task 分开保存。

### `obsolete` 批次规则（P0-03）

- `test_point_batches.status='obsolete'` 表示已失效但保留的历史批次，不等同于删除、归档、失败或取消。
- obsolete 批次及其关联测试点、历史版本、Task 关联和审计记录继续保留，允许历史查看和追溯。
- obsolete 批次禁止作为任何新建任务的输入来源；后端服务在任务创建时必须校验来源批次状态，拒绝并返回 `SOURCE_BATCH_OBSOLETE`。
- 不得只依赖前端禁用入口；直接调用 API 或其他服务路径同样必须执行门禁。
- obsolete 为终态，不得通过普通状态更新恢复为可用来源；新流程应创建新批次。


## 5.3 测试点修改规则

建议：

*   修改测试点内容时生成新的历史版本。
*   不直接覆盖旧历史。
*   保留修改来源。
*   记录修改人和修改时间。
*   已被测试用例批次引用的测试点，仍然允许后续修改，但不能改变历史批次的输入快照。

## 5.4 测试点与需求分析的关系

需要明确：

一个测试点可以关联多个来源吗？

第一版建议：

*   每个测试点至少关联一个明确的需求分析来源。
*   暂不支持一个测试点跨多个项目。
*   多个来源需求的复杂关联后续通过独立关联表扩展。

---

# 六、测试用例生成规则

## 6.1 业务批次

`test_case_generation_batches` 表示一次测试用例生成活动。

需要保存：

*   项目。
*   来源需求或分析上下文。
*   批次名称。
*   生成参数。
*   批次状态。
*   关联 AI Task。
*   创建者。
*   创建时间。

## 6.2 批次选点快照

`test_case_batch_points` 必须保存：

*   `test_point_id`：测试点主体 ID
*   `test_point_history_id`：选中的具体测试点历史版本 ID
*   `point_content_snapshot`：选点时实际参与生成的内容快照

**P1-02 唯一性规则：** 同一 `organization_id + batch_id + test_point_id` 只能出现一条记录。一个批次内同一个测试点主体只能选择一个历史版本；即使 `test_point_history_id` 不同，也不得重复选择。后端选点服务必须校验，数据库 `UNIQUE (organization_id, batch_id, test_point_id)` 作为最终防线；重复时返回 `DUPLICATE_TEST_POINT_IN_BATCH`。
*   选点时的必要元数据

原因：

测试点可能在生成用例后发生修改。

如果批次只保存测试点 ID，后续就无法准确还原当时 AI 实际接收到的测试点内容。

因此建议同时保存版本引用和内容快照。

## 6.3 候选用例与版本

采用：

*   `test_case_candidates`
*   `test_case_versions`

候选用例表示长期存在的业务对象。

用例版本表示具体内容。

例如：

| 候选用例 | 版本 | 状态 |
| --- | --- | --- |
| 验证暴击伤害 | V1 | 已审核 |
| 验证暴击伤害 | V2 | 待审核 |
| 验证暴击伤害 | V3 | 草稿 |

候选用例只维护当前版本指针和必要的业务状态。

每个版本的内容不可覆盖。

---

# 七、测试用例审核规则

这是 V2.0 需要重点冻结的业务规则。

## 7.1 审核链路

```
用例版本创建
      │
      ▼
Python 规则校验
      │
      ▼
AI Reviewer
      │
      ▼
人工审核
      │
      ▼
Reviewer 确认
      │
      ▼
最终审核状态
```

四种审核行为独立保存记录。

不能将四种结果合并到一个审核字段中。

## 7.2 审核结果绑定版本

每条审核记录必须关联：

*   organization\_id
*   test\_case\_candidate\_id
*   test\_case\_version\_id
*   审核主体
*   审核结论
*   审核时间

尤其不能只关联 `test_case_candidate_id`。

## 7.3 新版本产生后的审核状态

建议规则：

假设 V1 已经审核通过，用户修改后产生 V2。

| 版本 | 审核状态 |
| --- | --- |
| V1 | 保留已通过 |
| V2 | 新版本待审核 |

不能因为 V1 通过就自动将 V2 设置为通过。

候选用例的整体状态应根据当前版本状态计算或更新。

## 7.4 人工修改后的处理

- 人工修改创建新版本。
- 新版本自动进入待校验状态。
- 旧版本审核和校验结果继续保留，不继承到新版本。
- 新版本保存成功后，系统自动触发 Python Validator；版本创建与校验任务入队记录必须在同一数据库事务中提交。
- Validator 异步执行，校验记录绑定具体 test_case_version_id；失败、取消、重试均保留独立尝试记录。
- 只有新版本最新校验轮次最终 passed，才算该版本校验通过；未完成、失败、取消或没有校验记录均不通过。
- 是否重新执行 AI Reviewer，由审核策略决定。
- 人工审核必须针对新版本重新确认。
- 如果保存事务失败，不创建新版本，也不创建 Validator 任务；如果入队记录创建失败，整个保存事务回滚。
- Worker 使用行锁与 SKIP LOCKED 领取任务；重复事件通过 trigger_event_id 幂等，系统重试沿用 validation_group_id 并追加 attempt 记录。
## 7.5 Reviewer 确认

建议 Reviewer 确认只针对明确的审核记录或版本。

确认结果不能覆盖历史确认记录。

如允许多次确认，需要记录每次确认的时间、操作者和确认结果。

---

# 八、文件生命周期规则

文件管理与业务对象分离。

建议生命周期：

```
上传中
  │
  ▼
校验文件
  │
  ▼
available
  │
  ▼
业务引用
  │
  ▼
解除引用
  │
  ▼
pending_delete
  │
  ▼
延迟清理
  │
  ▼
deleted
```

规则：

1.  文件元数据和物理存储对象分离。
2.  一个文件可以被多个业务对象引用。
3.  删除一个业务对象不应直接删除共享文件。
4.  解除最后一个有效引用后才进入待删除状态。
5.  延迟清理前重新检查引用。
6.  删除文件后保留必要的审计信息。
7.  需求文档版本需要保留解析内容快照，不能只依赖原始文件。

文件删除默认延迟 7 天（604800 秒），通过部署级配置 `FILE_DELETE_GRACE_PERIOD_SECONDS` 调整，配置值必须为正整数。文件进入 `pending_delete` 时固化延迟秒数和绝对清理时间；之后的配置变更只影响新删除请求，不改变已待删除文件的截止时间。恢复仅允许在截止时间之前且任何物理副本尚未进入 deleting/deleted 时执行；恢复文件不自动重建附件关系。截止时间到达后，后台再次检查有效附件引用和运行中任务，逐个幂等删除所有物理副本；只有全部副本确认删除后才标记逻辑文件 deleted。失败按物理对象独立记录并指数退避重试（最长 24 小时），连续 5 次失败告警但持续自动重试；Worker 租约过期可重新领取。

---

# 九、Prompt 规则

Prompt 管理采用：

*   `ai_prompt_templates`
*   `ai_prompt_versions`
*   `ai_prompt_variables`
*   `ai_prompt_execution_snapshots`

规则：

1.  平台可以提供默认模板。
2.  组织可以在允许范围内创建自己的模板。
3.  已发布版本不可直接修改。
4.  修改已发布 Prompt 时创建新版本。
5.  新任务使用当前有效发布版本。
6.  历史任务保留原 Prompt 版本和执行快照。
7.  普通重试默认使用原执行快照。
8.  用户主动重新生成时，根据新任务配置生成新的执行快照。
9.  敏感内容不允许无条件明文写入快照。

---

# 十、审计与 AI 用量规则

## 10.1 操作审计

第一版记录：

*   登录成功与失败。
*   密码和认证信息变更。
*   组织成员管理。
*   角色与权限变更。
*   项目创建和删除。
*   需求文档更新。
*   测试点生成和审核。
*   测试用例生成、修改和审核。
*   文件删除。
*   AI 任务取消。
*   组织级配置修改。

普通读取操作暂不全部记录，避免产生大量低价值日志。

## 10.2 AI 使用量

一条 `ai_usage_records` 对应一次实际模型调用。

至少记录：

*   组织。
*   用户（建议增加 `user_id`）。
*   AI Task。
*   AI Attempt。
*   Provider。
*   Model。
*   输入 Token。
*   输出 Token。
*   总 Token。
*   耗时。
*   成本。
*   成本来源。
*   调用结果。

用户和项目可以通过 AI Task 或业务批次追溯。

如果需要直接按用户和项目进行高频统计，可以增加冗余归属字段，但必须保证其与任务归属一致。

---

# 十一、ER 关系模型

以下为 V2.0 的逻辑关系模型。它表达业务实体之间的主要关联，不代表完整 SQL 外键定义。

## 11.1 身份与组织

```
erDiagram
    USERS ||--o{ MEMBERSHIPS : joins
    ORGANIZATIONS ||--o{ MEMBERSHIPS : contains
    ROLES ||--o{ MEMBERSHIPS : assigned
    ROLES ||--o{ ROLE_PERMISSIONS : has
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : grants
    USERS ||--o{ USER_SESSIONS : owns
    USERS ||--o{ USER_PREFERENCES : configures
```

## 11.2 项目与需求

```
erDiagram
    ORGANIZATIONS ||--o{ PROJECTS : owns
    PROJECTS ||--o{ REQUIREMENT_DOCUMENTS : contains
    REQUIREMENT_DOCUMENTS ||--o{ REQUIREMENT_DOCUMENT_VERSIONS : versions
    REQUIREMENT_DOCUMENTS ||--o| REQUIREMENT_ANALYSES : current_analysis
    PROJECTS ||--o{ REQUIREMENT_ANALYSIS_JOBS : owns
    REQUIREMENT_DOCUMENTS ||--o{ REQUIREMENT_ANALYSIS_JOBS : source_document
    REQUIREMENT_DOCUMENT_VERSIONS ||--o{ REQUIREMENT_ANALYSIS_JOBS : source_version
    REQUIREMENT_ANALYSIS_JOBS ||--o{ AI_TASKS : schedules
    REQUIREMENT_ANALYSIS_JOBS ||--o| REQUIREMENT_ANALYSES : produces
    REQUIREMENT_ANALYSES ||--o{ REQUIREMENT_QUESTION_RESOLUTIONS : resolves
```

## 11.3 AI 任务与用量

```
erDiagram
    AI_PROVIDERS ||--o{ AI_MODEL_CONFIGS : provides
    REQUIREMENT_ANALYSIS_JOBS ||--o{ AI_TASKS : owns_analysis_tasks
    AI_TASKS ||--o{ AI_TASK_ATTEMPTS : attempts
    AI_TASKS ||--o{ AI_TASK_EVENTS : emits
    AI_TASK_ATTEMPTS ||--o{ AI_USAGE_RECORDS : consumes
    AI_TASK_ATTEMPTS ||--o| AI_PROMPT_EXECUTION_SNAPSHOTS : owns_one_prompt_snapshot
    AI_MODEL_CONFIGS ||--o{ AI_USAGE_RECORDS : used_by
```

## 11.4 测试点

```
erDiagram
    REQUIREMENT_ANALYSES ||--o{ TEST_POINT_BATCHES : generates
    TEST_POINT_BATCHES ||--o{ TEST_POINTS : produces
    TEST_POINTS ||--o{ TEST_POINT_HISTORIES : versions
```

## 11.5 测试用例与审核

```
erDiagram
    TEST_CASE_GENERATION_BATCHES ||--o{ TEST_CASE_BATCH_POINTS : selects
    TEST_CASE_GENERATION_BATCHES ||--o{ TEST_CASE_CANDIDATES : produces
    TEST_CASE_CANDIDATES ||--o{ TEST_CASE_VERSIONS : versions
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_VALIDATIONS : validates
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_REVIEW_RECORDS : reviewed_by_ai
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_MANUAL_REVIEWS : reviewed_by_user
    TEST_CASE_VERSIONS ||--o{ TEST_CASE_REVIEW_CONFIRMATIONS : confirmed
```

## 11.6 文件、Prompt 与审计

```
erDiagram
    STORED_FILES ||--o{ FILE_STORAGE_OBJECTS : stored_as
    STORED_FILES ||--o{ FILE_ATTACHMENTS : attached
    FILE_STORAGE_CONFIGS ||--o{ FILE_STORAGE_OBJECTS : configures
    AI_PROMPT_TEMPLATES ||--o{ AI_PROMPT_VERSIONS : versions
    AI_PROMPT_VERSIONS ||--o{ AI_PROMPT_VARIABLES : defines
    AI_PROMPT_VERSIONS ||--o{ AI_PROMPT_EXECUTION_SNAPSHOTS : executed
    ORGANIZATIONS ||--o{ AUDIT_LOGS : records
```

---

# 十二、数据库建模前必须处理的结构调整

本轮审查发现，前面的表清单虽然完整，但有几个关系还需要正式补齐。

| 编号 | 调整项 | 建议 |
| --- | --- | --- |
| ER-01 | `test_point_histories` 版本唯一性 | 增加组织、测试点和版本号联合唯一约束 |
| ER-02 | `test_case_batch_points` 历史引用与批次唯一性 | 使用 `test_point_history_id` 绑定具体版本，并以 `(organization_id, batch_id, test_point_id)` 唯一约束防止同一测试点多版本重复进入批次 |
| ER-03 | `ai_usage_records` 用户归属 | 建议增加 `user_id`，记录发起调用的用户 |
| ER-04 | `ai_prompt_execution_snapshots` 任务归属 | 每条快照归属一个 Attempt；每个新 Prompt-managed Attempt 在同一事务中创建且仅创建一条快照；技术重试各建新快照行并指向首次 Attempt 根快照 |
| ER-05 | `test_case_candidates.current_version_id` | 使用复合外键确保版本属于当前候选 |
| ER-06 | `file_attachments` 多态关系 | 由文件服务校验资源存在和组织一致性 |
| ER-07 | AI Task 与业务批次 | 需要明确一对多还是一对一，避免把任务 ID 固定在不适合的字段中 |
| ER-08 | 需求分析与测试点来源 | 明确测试点是否允许多个需求分析来源 |
| ER-09 | 审核记录 | 明确审核记录与 Reviewer 确认记录的关联关系 |
| ER-10 | 组织成员角色 | 第一版建议每个组织成员一个主角色，预留未来多角色扩展 |

以上调整需要进入正式字段级设计，不能只停留在关系图中。

---

# 十三、业务规则冻结清单

以下是本轮推荐基线。

| 规则 | 推荐决定 |
| --- | --- |
| 用户是否可以加入多个组织 | 是 |
| 一个组织是否可以有多个 Owner | 是 |
| 需求文档是否保留版本 | 是 |
| 文档版本是否允许覆盖 | 否 |
| 历史分析是否绑定文档版本 | 是 |
| 测试点生成门禁的唯一已解决状态 | `confirmed`；其他所有问题状态均阻断 |
| AI Task 与业务 Batch 是否分离 | 是 |
| 自动重试是否创建新业务批次 | 否 |
| 用户主动重新生成是否保留旧批次 | 是 |
| 测试点是否保留历史版本 | 是 |
| 用例是否保留历史版本 | 是 |
| 审核是否绑定具体用例版本 | 是 |
| 新版本是否继承旧版本审核通过状态 | 否 |
| 人工修改是否产生新版本 | 是 |
| Prompt 发布后是否允许覆盖 | 否 |
| AI 用量是否按调用粒度记录 | 是 |
| 文件是否立即物理删除 | 否 |
| 用户主题是否支持跟随系统 | 是 |
| SaaS 与独立部署是否共用业务模型 | 是 |

---

# 十四、下一阶段交付标准

业务规则确认后，进入 PostgreSQL DDL 设计。

DDL 设计需要交付：

1.  完整 PostgreSQL 建表 SQL。
2.  主键、外键和复合外键。
3.  唯一约束与检查约束。
4.  索引设计。
5.  初始角色与权限数据。
6.  初始平台配置数据。
7.  Alembic Migration 目录和迁移顺序。
8.  数据库初始化与回滚方案。
9.  旧 SQLite 到 PostgreSQL 的迁移映射。
10.  数据库约束自动化测试。

**冻结原则：** 只有经过确认的业务规则才能进入正式 DDL。尚未确认的规则必须标记为待定，不应由开发者在实现时自行猜测。

---

# 十五、测试点历史版本审核规则（P1-03 / P1-04 / P1-05）

本节适用于 test_point_histories。0005 的 test_case_review_records、test_case_manual_reviews、test_case_reviewer_confirmations 仍只适用于 test_case_versions。

1. 同一测试点历史版本允许多次 AI Reviewer 审核；每次执行追加一条 test_point_review_records，不覆盖历史。
2. 同一测试点历史版本允许多次人工审核；每次执行追加一条 test_point_manual_reviews，不覆盖历史。
3. 多人 Reviewer 确认针对一条 AI Reviewer 审核记录，以 confirmation_round_id 区分确认轮次；每位被指定 Reviewer 在该轮各有一条独立记录。
4. 确认轮次创建时必须在同一事务内写入完整 Reviewer 集合，提交后集合固定；调整人员必须创建新轮次。
5. 本轮全部 Reviewer approved 才算通过；任意 rejected 则本轮不通过；仍有 pending 则待确认；空集合不能通过。
6. AI Reviewer 审核失败或取消的执行记录仍保留，但不产生审核通过结论。
7. 审核记录必须绑定具体 test_point_history_id。新版本不继承旧版本审核状态；旧版本审核记录继续保留。


---

# 十六、测试点历史版本状态汇总规则（P1-07）

1. 每条 `test_point_histories` 必须有且仅有一条 `test_point_version_statuses`；采用独立一对一状态汇总表，不向 `test_point_histories` 增加审核/校验状态字段。
2. `test_points.status` 仅表示主体生命周期（active / archived / deleted），不承载版本审核或质量校验状态。
3. 状态汇总表包含四个互相独立的维度：
   - Python Validator：not_started / queued / running / passed / failed / canceled。
   - AI Reviewer 原始结论：not_started / approved / needs_changes / rejected / failed / canceled。
   - 多人 Reviewer 确认：not_started / not_required / pending / approved / rejected。
   - 人工审核：not_reviewed / approved / needs_changes / rejected。
4. 状态汇总是明细记录的可重建投影。Validator 以该版本最新校验轮次及最新尝试计算；AI Reviewer 原始结论以该版本最新审核记录的 decision 计算，多人确认状态以该审核记录的最新确认轮次独立计算；确认通过不得覆盖 needs_changes / rejected；若策略要求多人确认，完整确认轮次必须与 AI Reviewer 审核记录同事务创建。人工审核以该版本最新人工审核记录计算。详细聚合规则以 0004 第十二章为准。
5. 每次创建历史版本必须在同一事务创建状态行；人工修改版本、首条 queued Validator 记录和 queued 状态投影必须原子提交。
6. 每次写入或推进审核/校验明细时，在同一事务锁定版本并重算对应状态行；同一版本的重算必须串行化。状态行可由明细记录完整重建。
7. 主体列表/详情通过 current_history_id 读取最新版本状态；历史版本读取各自状态。新版本不继承旧版本状态，旧版本状态不被新版本覆盖。
8. 本表不承载发布状态或发布资格；P1-08 继续单独处理，不改变既有发布定义。
9. 无法证明旧审核/校验记录归属具体历史版本时，不迁移或推断通过状态；所有可迁移历史版本均建立初始状态行。

---
## 8.5 测试点历史版本发布门禁（P1-08）

1. 发布仍使用项目既有发布定义和动作；本规则只增加发布动作前的版本级资格校验，不重新定义发布对象、生命周期或发布结果。
2. Python Validator 对每个目标历史版本始终必需，最新有效校验轮次必须为 `passed`。
3. 项目审核策略分别明确 AI Reviewer 原始结论、多人 Reviewer 确认、人工审核是否为发布必需环节。必需环节必须在目标版本上明确 approved；非必需环节不参与资格判断，但不得改写其原始状态。
4. 项目策略三项必须全部配置或全部未配置；未配置时发布拒绝，部分配置非法。TRUE/FALSE 分别表示必需/非必需。 对应字段为 `projects.require_ai_review`、`projects.require_reviewer_confirmation`、`projects.require_manual_review`。
5. 多人确认记录仍关联 AI Reviewer 审核记录。若多人确认必需而 AI Reviewer decision 非必需，仍须产生审核记录及完整确认轮次作为确认载体；确认结果不覆盖 AI Reviewer 原始 decision。
6. 发布资格由后端按目标 `test_point_history_id` 即时派生；必需条件未通过、策略未配置、状态行缺失或归属校验失败均拒绝（fail-closed）。
7. 发布门禁与既有发布动作在同一事务执行；项目策略和目标版本状态并发变更必须串行化。拒绝原因及策略/状态快照写入现有审计日志。
8. 不在 `test_point_version_statuses` 增加发布字段，不新增发布资格或发布状态表；发布资格不是第五个版本状态维度。
9. P0-05 的 `confirmed` 问题门禁仍只作为测试点生成前置条件，不改变其适用阶段或既有语义。
10. 完整状态组合、事务锁定顺序和验收用例以 0004 第十三章为准。


## 4.2.1 用户主动重新生成来源追溯（P1-09）

`ai_task_regeneration_sources` 是测试点领域的正式关系表。每行将一个新业务 Task 与一个来源 Task、来源批次及来源测试点历史版本关联。一个新 Task 可有多条来源行，以支持多来源输入。来源版本通过复合外键确认属于对应来源批次；新旧 Task 与批次均通过组织、项目复合外键及 `test_point_batch_tasks` 关联约束确认归属。

普通技术重试沿用原 Task / 批次 / 输入快照，仅新增 Attempt；不写入来源关系。用户主动重新生成创建新批次和新 Task，并写入来源关系。服务层要求新 Task 至少有一条来源关系、拒绝来源循环、拒绝跨组织/跨项目，并在创建时拒绝 `obsolete` 来源批次。来源数据采用 RESTRICT 保留，后续归档不影响历史追溯。


### ER 关系补充：主动重新生成来源链

`test_point_batches` / `test_point_batch_tasks` / `test_point_histories` 与 `ai_task_regeneration_sources` 建立来源关系。该表以一行表示一个新 Task 对一个来源 Task、来源批次及来源历史版本的引用；一个新 Task 可对应多行。技术重试不进入该关系表，只在 `ai_task_attempts` 中增加 Attempt。


---

## 13. MERGE-01：Prompt Snapshot 与 Attempt 基数冻结

### 13.1 唯一采用模型

采用**每个 Prompt-managed Attempt 一条独立 Prompt Execution Snapshot 记录**。不采用多个 Attempt 共享同一 Snapshot 行的模型。

关系：

- 一个 AI Task 有多个 Attempt。
- 一个 Prompt-managed Attempt 对应且仅对应一条 Prompt Execution Snapshot。
- 每条 Snapshot 必须且只能属于一个 Attempt。
- Attempt 与 Snapshot 的数据库引用方向固定为 Snapshot 的 `attempt_id` 外键指向 Attempt；Attempt 不保存反向 `prompt_snapshot_id`，也不重复保存 `prompt_version_id`。
- 一个 Attempt 仍可产生多条 Usage；Prompt Snapshot 不改变 Usage 的一对多关系。

### 13.2 技术重试的根快照复制规则

首次 Attempt 的 Snapshot 是该 Task 执行上下文的根快照，`source_snapshot_id=NULL`。每次技术重试创建新 Attempt 和新 Snapshot 行，新 Snapshot 的 `source_snapshot_id` 直接指向根快照，不指向上一轮重试。

所有重试快照必须复制并保持一致的内容：

- Prompt 模板 ID、Prompt 版本 ID；
- 脱敏变量值与规范化业务输入；
- 渲染 Prompt 哈希、输入快照哈希；
- 实际模型配置快照、有效执行参数；
- 脱敏元数据及用于验证复用一致性的上下文摘要。

每次 Attempt 的请求/响应、状态、错误、耗时和 Usage 独立记录。上下文相同不意味着模型响应、Token 用量或费用相同。

用户主动重新生成创建新业务 Task 和新的根快照，不能引用原 Task 的 Snapshot。

### 13.3 数据库与事务约束

1. 0003 `ai_task_attempts` 增加候选键 `UNIQUE (organization_id, task_id, id)`，供 0007 复合外键引用。
2. 0007 `ai_prompt_execution_snapshots` 的 `attempt_id` NOT NULL 且 UNIQUE。
3. Snapshot 通过 `(organization_id, ai_task_id, attempt_id)` 复合外键引用 Attempt 的 `(organization_id, task_id, id)`；Task 通过 `(organization_id, ai_task_id)` 复合外键验证组织归属。
4. Snapshot 的 `(organization_id, ai_task_id, id)` 唯一，`source_snapshot_id` 使用 `(organization_id, ai_task_id, source_snapshot_id)` 复合自引用，防止跨组织或跨 Task 引用。
5. 根快照的 `source_snapshot_id` 必须为 NULL；重试快照必须直接指向同 Task 首次 Attempt 的根快照。服务事务/数据库触发器验证来源是根快照且复制上下文一致。
6. 创建 Prompt-managed Attempt 时，Attempt、Snapshot、Task 当前 Attempt 指针及可靠入队记录按 0003 的统一事务/Outbox 规则提交。数据库唯一约束防止一个 Attempt 有多条 Snapshot；服务事务保证新 Attempt 至少有一条。
7. Snapshot 创建后不可更新或删除。历史 Attempt 缺少 Prompt 证据时不补造快照，不把当前 Prompt 版本冒充历史版本。
8. 0007 执行快照的 `organization_id` 必须 NOT NULL 并等于 Task 的组织；平台级 Prompt 模板可供组织 Task 使用，但 Snapshot 不属于平台级组织作用域。

### 13.4 迁移与验收边界

- 0003 仍为 6 张表；0007 仍为 4 张表；不新增表。
- 0003/0007 字段字典、DDL、ER 和 API 必须统一为上述关联方向。
- 迁移旧 Attempt 时，仅在能证明真实 Prompt 版本、输入和执行参数的情况下创建历史 Snapshot；无法证明则保留无快照状态并登记异常，不推断。
- 自动化验收必须覆盖：首个 Attempt 根快照、连续两次重试均指向同一根快照、跨 Task/组织来源被拒绝、同 Attempt 重复快照被唯一约束拒绝、上下文任一字段变化被拒绝、用户主动重新生成创建独立根快照、一个 Attempt 多条 Usage 不受影响。

**状态：MERGE-01 设计决策已冻结；DDL/字段字典同步已完成后仍需真实 PostgreSQL 约束、事务和自动化测试验收。**
