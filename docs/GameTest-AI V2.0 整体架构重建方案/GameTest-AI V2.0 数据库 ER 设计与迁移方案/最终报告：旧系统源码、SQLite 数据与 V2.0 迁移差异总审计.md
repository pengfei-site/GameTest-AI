# 最终报告：旧系统源码、SQLite 数据与 V2.0 迁移差异总审计
## 最终报告：旧系统源码、SQLite 数据与 V2.0 迁移差异总审计

**审计仓库：** `pengfei-site/GameTest-AI`  
**源码分支：** `master`  
**数据库文件：** `gametest_ai.db`  
**数据库检查方式：** 只读 SQLite 查询  
**审计范围：** 旧系统业务规则、16 张旧表、3,112 条记录、版本关系、质量记录、审核记录、文件元数据和 V2.0 迁移映射。

**执行限制：**

*   未修改旧系统源码。
*   未修改 SQLite 数据。
*   未执行 PostgreSQL DDL。
*   未执行 Alembic 迁移。
*   未操作 GitHub 写入接口。

---

# 一、最终审计结论

本次最终交叉核对完成了三个层面的验证：

1.  源码实际上如何执行。
2.  SQLite 实际保存了什么。
3.  V2.0 应该如何承接这些业务语义。

目前可以确认：

*   旧数据库有 16 张业务表，合计 3,112 条记录。
*   SQLite `integrity_check` 结果为 `ok`。
*   `foreign_key_check` 没有发现外键违规。
*   253 个测试点全部有一条 `created` 历史记录。
*   494 个测试用例候选全部有一条 V1 版本。
*   494 条 Python Validator 记录全部通过。
*   494 条 AI Reviewer 记录中，187 条通过、306 条需要人工复核、1 条失败。
*   73 条候选人工审核通过，421 条仍待审核。
*   49 条 Reviewer 人工确认记录全部为 `confirmed_passed`。
*   存在一个失败的测试用例生成批次，但其中已经保存了 73 个候选。
*   文档和需求分析的数据库 `is_active` 字段，与 Repository 返回的计算状态存在不一致。
*   所有测试点生成批次的 `batch_status` 都是 `obsolete`，但这些批次仍然被测试用例生成批次作为来源使用。
*   旧系统需求分析 Job 与 V2.0 AI Task 的关系已在 ARCH-001 关闭：采用独立 Job，并通过 `ai_tasks.requirement_analysis_job_id` 建立 Job 1:N Task。

最重要的结论：

**目前的 48 张表设计基线已经覆盖主要业务领域，但还不能直接进入 DDL 实施。需要先处理本报告列出的几个关系和迁移语义问题。**

---

# 二、旧 SQLite 数据库完整盘点

## 2.1 数据库整体状态

| 检查项目 | 实际结果 |
| --- | --- |
| 业务表数量 | 16 |
| 记录总数 | 3,112 |
| SQLite integrity\_check | ok |
| foreign\_key\_check | 0 条违规 |
| JSON 结构化数据 | 已完成重点字段检查 |
| 历史版本关系 | 已完成重点检查 |
| 物理文件完整性 | 尚未完成 |

数据库文件大小约 4.74 MB。

## 2.2 16 张旧表及真实记录数

| 旧表名称 | 记录数 |
| --- | --- |
| `projects` | 1 |
| `documents` | 7 |
| `requirement_analyses` | 8 |
| `requirement_analysis_jobs` | 1 |
| `requirement_analysis_question_resolutions` | 1 |
| `generation_batches` | 5 |
| `test_points` | 253 |
| `test_point_history` | 480 |
| `test_case_generation_batches` | 5 |
| `test_case_generation_batch_points` | 253 |
| `test_case_candidates` | 494 |
| `test_case_candidate_versions` | 494 |
| `test_case_validation_records` | 494 |
| `test_case_reviewer_records` | 494 |
| `test_case_manual_reviews` | 73 |
| `test_case_reviewer_confirmations` | 49 |
| **合计** | **3,112** |

旧数据库中的 16 张表已经全部纳入盘点，不再存在“剩余表名待确认”的问题。

---

# 三、测试点：源码规则与实际数据交叉核对

## 3.1 测试点生成批次

实际有 5 个测试点生成批次。

| 字段 | 实际情况 |
| --- | --- |
| 批次数量 | 5 |
| `final_status` | 全部 `needs_manual_review` |
| `batch_status` | 全部 `obsolete` |
| 测试点总数 | 253 |
| Python Validator | 5 个批次全部通过 |
| AI Reviewer | 5 个批次全部为 `needs_review` |

没有发现 `final_status = validation_failed` 的实际批次。

因此，需要修正第三轮审计中的一个风险描述：

**测试点 Validator 失败后仍可能保存并自动标记 approved，是源码中存在的风险路径，但当前这份 SQLite 数据没有证明该路径曾经实际发生。**

不能把代码风险直接写成已发生的数据事故。

## 3.2 测试点审核状态

实际测试点状态：

| AI 审核状态 | 人工审核状态 | 数量 |
| --- | --- | --- |
| approved | approved | 228 |
| needs\_review | approved | 25 |
| **合计** |  | **253** |

所有测试点的人工审核状态都是 `approved`。

但这并不代表所有测试点都经过了可追溯的人工审核。

## 3.3 审核历史与当前状态差异

历史记录：

| 历史操作 | 数量 |
| --- | --- |
| created | 253 |
| batch\_approved | 221 |
| deleted | 3 |
| restored | 3 |

进一步核对发现：

*   221 个测试点有 `batch_approved` 历史记录。
*   32 个测试点没有 `approved` 或 `batch_approved` 历史记录。
*   这 32 个测试点在主体表中仍然是 `manual_review_status = approved`。

这说明：

**当前审核状态与审核历史记录不是完全等价的。**

对于迁移：

*   253 个测试点的当前审核状态可以按真实值迁移。
*   221 条审核历史可以按原始事件迁移。
*   另外 32 个测试点不能凭当前状态伪造人工审核历史。
*   不应为这 32 个测试点补造审核人、审核时间或审核意见。

## 3.4 AI Reviewer 需要人工复核的测试点

25 个测试点的 AI 审核状态为 `needs_review`，但人工审核状态为 `approved`。

其中：

*   20 个存在 `batch_approved` 历史记录。
*   5 个没有对应的人工审核历史记录。

V2.0 迁移时必须保留这两个不同事实：

*   当前主体审核状态。
*   可追溯的审核历史。

不能仅凭 `manual_review_status = approved` 推断每个测试点都经过了完整的审核流程。

## 3.5 测试点生成批次全部 obsolete 的问题

5 个 `generation_batches` 的 `batch_status` 全部是 `obsolete`。

同时，5 个测试用例生成批次都通过 `generation_config_json.source_test_point_batch_id` 关联了这 5 个旧批次。

也就是说，旧系统中存在：

*   来源批次标记为 obsolete。
*   测试用例生成仍然使用这些批次作为来源。

这需要进一步确认 `obsolete` 的业务含义：

*   如果它表示“不是当前最新批次，但仍允许作为历史来源”，当前行为合理。
*   如果它表示“已经失效，禁止继续生成”，则当前业务校验存在缺口。

迁移时不能简单把 `obsolete` 翻译成 `failed`、`deleted` 或 `archived`。

建议 V2.0 明确区分：

*   是否为当前有效批次。
*   是否允许作为历史来源。
*   是否允许启动新的下游生成。

---

# 四、测试用例：版本、质量记录与人工审核

## 4.1 候选和版本数据

| 检查项目 | 实际结果 |
| --- | --- |
| 候选数 | 494 |
| 候选版本数 | 494 |
| 候选当前版本号 | 全部为 1 |
| 每个候选的版本数量 | 恰好 1 |
| 当前正文与 V1 正文不一致 | 0 |

494 个候选的 `current_content_json` 与对应版本的 `content_json` 全部一致。

说明旧数据中的候选主体与版本表关系完整，可以按主体和 V1 版本分别迁移。

## 4.2 Python Validator

| 校验状态 | 数量 |
| --- | --- |
| passed | 494 |
| failed | 0 |

当前旧库中所有候选版本都有一条 Python Validator 记录，而且全部通过。

## 4.3 AI Reviewer

| Reviewer 状态 | 数量 |
| --- | --- |
| passed | 187 |
| needs\_review | 306 |
| failed | 1 |
| **合计** | **494** |

这说明 AI Reviewer 的质量结论不能与 Python Validator 的结果合并。

例如：

*   Python Validator 全部通过。
*   但 AI Reviewer 仍有 307 条不是 passed。

V2.0 必须保留两种独立的质量记录。

## 4.4 候选人工审核状态

| 人工审核状态 | 数量 |
| --- | --- |
| approved | 73 |
| pending | 421 |
| **合计** | **494** |

73 条人工审核记录全部有对应候选主体的 `approved` 状态。

没有发现人工审核记录与候选当前状态不一致的情况。

## 4.5 Reviewer 人工确认

49 条 Reviewer 人工确认：

| 确认状态 | 数量 |
| --- | --- |
| confirmed\_passed | 49 |

49 条确认记录全部关联到正确的 Reviewer 记录和候选版本。

未发现确认记录跨候选或跨版本引用。

## 4.6 人工审核条件交叉核对

73 个已通过人工审核的候选中：

| AI Reviewer 状态 | Python Validator | Reviewer 确认 | 候选数量 |
| --- | --- | --- | --- |
| passed | passed | 无需额外确认 | 25 |
| needs\_review | passed | confirmed\_passed | 48 |
| **合计** |  |  | **73** |

剩余 421 个 pending 候选：

*   Reviewer passed：162。
*   Reviewer needs\_review：258。
*   Reviewer failed：1。

这与旧系统的人工审核规则相符：

*   Reviewer passed 可以进入人工审核通过路径。
*   Reviewer needs\_review 需要对应的人工确认。
*   Reviewer failed 不能直接通过人工审核。

这是可以用于 V2.0 迁移验收的明确数据关系。

---

# 五、测试用例批次：部分成功已在真实数据中发生

## 5.1 实际批次分布

| 批次状态 | 批次数量 | 测试点快照 | 候选数量 |
| --- | --- | --- | --- |
| completed | 4 | 216 | 421 |
| failed | 1 | 37 | 73 |
| **合计** | **5** | **253** | **494** |

失败批次：

*   `total_points = 37`
*   `total_candidates = 73`
*   实际测试点快照 = 37
*   实际候选数 = 73

批次失败并不代表没有产生候选。

失败原因记录中包含：

*   AI 返回 JSON 格式错误。
*   Pydantic Schema 类型校验失败。

但之前已经成功创建的候选没有被回滚。

## 5.2 V2.0 必须保留的语义

建议将以下概念分开：

1.  批次执行状态。
2.  测试点处理状态。
3.  候选创建状态。
4.  候选质量状态。
5.  候选人工审核状态。

失败批次中已成功生成的候选必须保留。

不能在迁移时因为批次状态是 `failed`，就删除或丢弃其中的 73 个候选。

## 5.3 批次统计验收

迁移完成后必须满足：

*   5 个批次全部保留。
*   253 个测试点快照全部保留。
*   494 个候选全部保留。
*   失败批次的 73 个候选全部保留。
*   批次的 `total_points` 和 `total_candidates` 与实际关联记录一致。

---

# 六、文档版本与需求分析有效状态：发现真实不一致

这一部分是本轮最重要的数据发现之一。

## 6.1 文档版本

旧库有 7 个文档版本：

| document\_key | 版本 | 数据库 is\_active | Repository 列表计算值 |
| --- | --- | --- | --- |
| INDEPENDENT\_NAVAL\_WAEFARE | 1 | 1 | 1 |
| SEASON-SYSTEM | 1 | 0 | 1 |
| TEST | 1 | 1 | 0 |
| TEST | 2 | 0 | 0 |
| TEST | 3 | 0 | 0 |
| TEST | 4 | 0 | 0 |
| TEST | 5 | 0 | 1 |

发现 3 条记录的数据库字段与 `list_documents()` 返回状态不一致。

原因：

`list_documents()` 会重新根据同一 `document_key` 下最新的未删除版本计算有效状态。

它不会直接采用数据库中的 `is_active` 字段。

与此同时，旧 Repository 仍保留：

*   `set_active_document_version()`
*   `deactivate_document_version()`

这些方法会修改数据库字段。

因此，旧系统存在两套不同的有效版本语义：

1.  手动修改数据库 `is_active`。
2.  列表读取时按最新未删除版本重新计算。

这两者并不一致。

### V2.0 迁移要求

不能直接把旧 `documents.is_active` 映射为 `requirement_documents.current_version_id`。

需要明确采用哪一种规则：

*   最新未删除版本自动成为当前版本。
*   用户可以手动选择当前版本。
*   新版本创建后默认成为当前版本，但允许回退。

建议 V2.0 使用明确的 `current_version_id`，并通过事务更新。

对于旧数据：

*   如果产品确认“最新未删除版本”为准，TEST 应选择 V5。
*   如果产品确认历史手动选择状态为准，必须重新核对实际业务意图。
*   不应在没有业务确认的情况下自动认定数据库中的旧 `is_active` 字段为最终事实。

## 6.2 需求分析记录

旧库有 8 条需求分析记录。

Repository 的 `get_requirement_analysis()` 和 `list_requirement_analyses()` 会根据：

*   `created_at`
*   `rowid`

计算每个文档版本的最新分析记录。

数据库本身的 `is_active` 字段与计算结果存在 2 条不一致。

原因是部分分析记录的数据库字段仍为 `0`，但 Repository 根据创建时间和 rowid 将其计算为当前有效记录。

### V2.0 迁移要求

不能只根据旧数据库的 `requirement_analyses.is_active` 迁移当前有效分析。

建议：

*   所有 8 条需求分析记录全部迁移。
*   保留其对应的文档版本关系。
*   通过旧 Repository 的计算规则重建候选有效分析。
*   将“当前采用的分析”作为独立业务决策确认。
*   不要把最新创建记录自动等同于用户最终认可的需求分析。

---

# 七、文件迁移核对

旧库 `documents` 有 7 条记录：

| 检查项目 | 数量 |
| --- | --- |
| 文档记录 | 7 |
| `file_path` 为空 | 3 |
| `file_path` 非空 | 4 |
| `file_hash` 非空 | 7 |
| 64 位十六进制 Hash | 7 |
| `page_count` 非空 | 0 |

7 条文件 Hash 均符合 64 位十六进制格式。

但本轮没有取得旧系统完整的物理文件目录，因此没有验证 4 个非空 `file_path` 是否都能在原始运行环境中实际读取。

### V2.0 迁移要求

*   文件元数据迁移与物理文件迁移分开执行。
*   重新计算物理文件 SHA256。
*   与旧 `file_hash` 比对。
*   不能只因为数据库存在 `file_path` 就将文件标记为 available。
*   3 条空路径记录不能伪造文件对象。
*   如果文件缺失，保留原始元数据和迁移异常记录。

旧 `documents.parsed_content` 是解析后的文本内容，不是 JSON。

不能把它按 JSON 解析或作为文件二进制对象保存。

---

# 八、旧 16 张表到 V2.0 目标领域的迁移映射

当前 V2.0 目标基线为 48 张表。

旧库的 16 张表不能简单按表名一对一映射。

建议按领域拆分。

| 旧表 | V2.0 目标领域 | 迁移策略 |
| --- | --- | --- |
| `projects` | projects | 主体迁移 |
| `documents` | requirement\_documents、requirement\_document\_versions | 文档主体与版本拆分 |
| `documents` 文件字段 | stored\_files、file\_storage\_objects | 文件元数据与物理对象拆分 |
| `requirement_analyses` | requirement\_analyses | 记录迁移，保留文档版本关联 |
| `requirement_analysis_jobs` | `requirement_analysis_jobs` | 独立 Job 实体迁移；不映射为 AI Task 或 Attempt |
| `requirement_analysis_question_resolutions` | requirement\_question\_resolutions | 记录迁移 |
| `generation_batches` | test\_point\_batches | 批次主体与状态映射 |
| `test_points` | test\_points | 当前内容和审核状态迁移 |
| `test_point_history` | test\_point\_histories、audit\_logs | 内容历史与生命周期事件拆分 |
| `test_case_generation_batches` | test\_case\_generation\_batches | 批次迁移 |
| `test_case_generation_batch_points` | test\_case\_batch\_points | 测试点快照迁移 |
| `test_case_candidates` | test\_case\_candidates | 候选主体迁移 |
| `test_case_candidate_versions` | test\_case\_versions | 版本迁移 |
| `test_case_validation_records` | test\_case\_validations | 版本质量记录迁移 |
| `test_case_reviewer_records` | test\_case\_review\_records | AI Reviewer 记录迁移 |
| `test_case_manual_reviews` | test\_case\_manual\_reviews | 人工审核历史迁移 |
| `test_case_reviewer_confirmations` | test\_case\_review\_confirmations | Reviewer 确认历史迁移 |

注意：`documents` 会拆分到多个 V2.0 目标表，`test_point_history` 也可能拆分为内容历史与审计事件。

这意味着迁移需要使用 `migration_id_maps`，而不是依赖原始 ID 在多个目标表之间重复使用。

---

# 九、发现的 V2.0 架构待决问题

## ARCH-001：需求分析 Job 是否需要独立目标表？（已决策）

**状态：已解决，按用户已确认的 P0-01 执行。**

旧系统的 `requirement_analysis_jobs` 表达需求分析业务执行流程。V2.0 采用独立的 `requirement_analysis_jobs` 表，不将其转换为 AI Task。

关系冻结如下：

- 一个 Requirement Analysis Job 可以关联一个或多个 AI Task。
- `ai_tasks.requirement_analysis_job_id` 是专用外键，实现 Job 1:N Task；一个 Task 最多归属一个 Job。
- 一个 AI Task 可以有多个 Attempt；技术重试只创建新 Attempt。
- `requirement_analyses.job_id` 关联最终分析结果，一个 Job 最多一条最终结果。
- Job、Task、Attempt 分别维护业务流程状态、AI 工作项状态和单次执行状态。
- 用户主动重新分析创建新 Job；技术重试沿用原 Job / Task 并创建新 Attempt。

数据库基线保持 48 张：原 47 张基线加独立 `requirement_analysis_jobs`。该 Job 表归入 0002；0003 的 `ai_tasks` 增加 `requirement_analysis_job_id`，不新增中间关联表。

旧库迁移时，1 条旧 Job 映射为 1 条新 Job；旧库没有独立 AI Task / Attempt 证据，不得补造。8 条旧分析全部保留，只有在来源版本和执行时间等证据唯一匹配时才填写 `job_id`；无法证明的历史分析保留为 legacy 未关联记录并生成迁移说明。

## ARCH-002：文档当前版本的选择规则

需要确认：

*   最新版本自动成为当前版本。
*   手动选择当前版本。
*   新版本自动成为当前版本，但允许回退。

旧数据的 `is_active` 与 Repository 计算值不一致，不能自动迁移。

## ARCH-003：需求分析当前有效记录的选择规则

需要确认：

*   最新创建记录自动成为当前分析。
*   用户确认的分析才是当前分析。
*   重新分析后默认创建新记录，但不自动替换当前分析。

建议采用显式引用，而不是只用创建时间推导。

## ARCH-004：测试点批次 obsolete 的业务含义

需要确认：

*   obsolete 是否只是历史版本标记。
*   obsolete 是否禁止作为新任务来源。
*   是否允许继续查看和导出。
*   是否允许历史任务引用。

## ARCH-005：测试点自动批准与审核历史缺失

旧库存在 32 个测试点：

*   当前状态 approved。
*   没有明确的 approved 历史事件。

迁移时应保留状态，但不能补造人工审核历史。

V2.0 新系统应区分：

*   自动放行。
*   无需人工审核。
*   人工审核通过。

## ARCH-006：失败批次中的候选保留

旧库已经存在失败批次中保存候选的实际情况。

V2.0 必须保留部分成功数据，不能因为批次失败而级联删除候选。

## ARCH-007：文件完整性迁移

当前数据库记录无法证明物理文件都存在。

需要在迁移前获得完整旧文件目录并执行逐文件校验。

---

# 十、需要修正或补充的旧审计结论

| 原审计结论 | 最终交叉核对后的结论 |
| --- | --- |
| Validator 失败的测试点被保存并批准 | 源码存在风险路径，但当前数据库没有 validation\_failed 批次，未证明实际发生 |
| 测试点审核状态与审核历史一致 | 不一致，32 个 approved 测试点没有对应批准历史 |
| 测试用例失败批次可能保留候选 | 已由真实数据确认，1 个 failed 批次保留 73 个候选 |
| 文档 is\_active 可表示当前版本 | 不可靠，7 条记录中有 3 条与 Repository 计算值不一致 |
| 需求分析 is\_active 可表示当前有效记录 | 不可靠，8 条记录中有 2 条与 Repository 计算值不一致 |
| 测试用例版本及质量记录关系完整 | 已确认，494 个候选、版本、Validator、Reviewer 记录均能正确关联 |
| Reviewer 人工确认关联版本 | 已确认，49 条确认均关联正确版本和 Reviewer 记录 |
| 文件路径存在即可迁移 | 不成立，物理文件完整性尚未验证 |

---

# 十一、V2.0 数据迁移实施前必须执行的验收

## 11.1 旧库冻结与备份

- [ ] 对旧 SQLite 文件制作只读备份。
- [ ] 记录文件 SHA256。
- [ ] 记录 16 张表记录数。
- [ ] 保存 `integrity_check` 结果。
- [ ] 保存 `foreign_key_check` 结果。
- [ ] 确认迁移期间旧系统停止写入。

## 11.2 主体与版本

- [ ] 7 条文档版本全部迁移。
- [ ] 8 条需求分析全部迁移。
- [ ] 253 个测试点全部迁移。
- [ ] 253 条测试点 created 历史全部迁移。
- [ ] 494 个候选全部迁移。
- [ ] 494 个候选 V1 版本全部迁移。
- [ ] 旧版本和当前版本关系全部核对。

## 11.3 质量与审核

- [ ] 494 条 Python Validator 记录全部迁移。
- [ ] 494 条 AI Reviewer 记录全部迁移。
- [ ] 73 条人工审核记录全部迁移。
- [ ] 49 条 Reviewer 确认全部迁移。
- [ ] 32 个没有明确批准历史的测试点不得伪造历史。
- [ ] 25 个 AI Reviewer needs\_review 的测试点保留原始 AI 状态。
- [ ] 失败 Reviewer 的候选不得自动改为通过。

## 11.4 批次

- [ ] 5 个测试点批次全部迁移。
- [ ] 5 个测试用例生成批次全部迁移。
- [ ] 253 个测试点快照全部迁移。
- [ ] 494 个候选全部保留。
- [ ] 失败批次中的 73 个候选全部保留。
- [ ] 批次统计与实际关联数据一致。
- [ ] obsolete 的语义已确认。

## 11.5 文件

- [ ] 7 条文件元数据全部迁移。
- [ ] 4 条非空路径逐一核验。
- [ ] 3 条空路径保留为空。
- [ ] 7 个旧 Hash 与实际文件重新计算结果比对。
- [ ] 缺失文件不能标记为 available。

## 11.6 关系完整性

- [ ] 所有旧 ID 都能通过 `migration_id_maps` 找到目标 ID。
- [ ] 候选与版本的归属关系正确。
- [ ] Validator 与 Reviewer 绑定正确版本。
- [ ] 人工审核与 Reviewer 确认绑定正确版本。
- [ ] 需求分析与文档版本关联正确。
- [ ] 测试用例批次与测试点快照关联正确。
- [ ] 租户归属一致。
- [ ] 目标库执行完整外键检查。

---

# 十二、最终阶段判断

## 已完成

*   旧 SQLite 16 张表完整盘点。
*   旧库 3,112 条记录核对。
*   核心业务源码三轮审计。
*   测试点内容和历史核对。
*   测试用例候选与版本核对。
*   质量记录与审核记录核对。
*   部分成功批次核对。
*   文档版本有效状态核对。
*   需求分析有效记录核对。
*   文件元数据核对。
*   旧库到 V2.0 领域映射初稿。
*   迁移验收标准整理。

## 仍未完成

*   物理文件目录核验。
*   ARCH-001～ARCH-007 业务规则冻结。
*   48 张表最终关系复审。
*   Alembic revision 依赖和循环外键最终复核。
*   PostgreSQL DDL。
*   迁移脚本。
*   迁移演练。

**本报告是旧系统审计与迁移差异总报告，不是数据库实施批准书。**

当前建议保持只读分析阶段，不直接进入 DDL 编写。