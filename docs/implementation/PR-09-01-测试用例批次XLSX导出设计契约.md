# PR-09-01 测试用例批次 XLSX 导出设计契约

- 文档状态：**设计契约冻结；尚未授权业务代码实施**
- 日期：2026-12-21
- 仓库：`pengfei-site/GameTest-AI`
- 目标分支：`refactor/v2.0.0-architecture`
- 上位准备：[PR-09-00 导出能力只读实施准备与范围建议](PR-09-00-导出能力只读实施准备与范围建议.md)
- 决策来源：用户确认“仅支持指定测试用例生成批次的 XLSX 导出，包含当前版本和来源追溯”；并确认“采用两个工作表、同步下载、配置化规模限制”。

## 1. 目标与冻结决策

PR-09 首期提供指定 TestCaseGenerationBatch 的 XLSX 导出能力。导出内容包括该批次当前有效测试用例的**当前版本**，以及生成时冻结的来源追溯信息。

以下决策冻结：

| 维度 | 冻结契约 |
|---|---|
| 导出对象 | 单个指定 TestCaseGenerationBatch |
| 文件格式 | XLSX |
| 工作簿 | 两个工作表：“测试用例”“来源追溯” |
| 版本语义 | 每条 TestCase 当前版本，不导出历史版本集合 |
| 来源语义 | 以不可变 TestPointSnapshot 为来源依据 |
| 有效性 | 仅导出 status=active 且未软删除的 TestCase |
| 批次准入 | 仅终态批次；queued / running 拒绝 |
| 下载方式 | 同步生成、单次 HTTP 文件响应 |
| 规模保护 | 最大用例数、最大生成文件字节数均配置化 |
| 权限 | 复用既有 test_case.export，不新增权限码 |
| 持久化 | 不持久化导出文件，不新增 StoredFile 记录 |
| 异步体系 | 不创建导出任务，不复用 AITask / Worker / Outbox |
| AI | 不调用 AI Provider，不创建或运行 AI 任务 |

本契约不包含需求文档原始文件下载、测试点独立导出、跨批次/跨项目/跨组织导出、历史版本导出、自定义模板、多格式转换、人工审核或 AI Reviewer。

## 2. 领域数据与导出一致性

### 2.1 数据来源

导出服务读取以下 V2 领域对象：

- `TestCaseGenerationBatch`：验证批次所属组织、项目、批次编号、批次状态及需求/分析/来源批次关联。
- `TestCase`：限定组织、项目、批次，筛选 active，读取 `case_key`、`current_version_id`、`current_version_no`、`module_id` 等。
- `TestCaseVersion`：通过 `current_version_id` 读取当前版本内容，并校验版本记录的 case / organization / project 归属及 `version_no == current_version_no`。
- `TestPointSnapshot`：通过 TestCase 的 `test_point_snapshot_id` 读取生成时冻结的来源测试点内容、来源测试点 ID、来源版本 ID、point_key、内容 SHA-256、analysis 与 module 关联。
- `TestPointGenerationBatch`：校验来源测试点批次与 TestCaseGenerationBatch 的来源链一致。需求文档 ID、文档版本 ID 和分析 ID 直接取自 TestCaseGenerationBatch 已冻结的 `document_id`、`document_version_id`、`analysis_id`，不需要读取当前需求文档正文。

不得从前端接收用例内容、版本 ID、来源测试点内容、模块归属或需求追溯字段作为导出依据。

### 2.2 一致性校验

导出数据必须满足：

1. Batch、TestCase、Version、Snapshot 的 organization_id / project_id / batch 关联一致。
2. TestCase.current_version_id 指向的版本记录属于该 TestCase。
3. Version.version_no 与 TestCase.current_version_no 一致。
4. TestCase.test_point_snapshot_id 指向当前批次内的来源快照。
5. TestCase.module_id 与来源 Snapshot.module_id 一致。
6. Snapshot 来源版本、来源测试点、point_key、内容和 SHA-256 按冻结记录原样导出。
7. Batch 的来源 TestPointGenerationBatch 和需求上下文属于同一组织、项目范围。

发现必需来源记录缺失、关联不一致或当前版本指针不一致时，整次导出失败，不生成部分成功文件；返回明确业务错误并记录安全的诊断日志，不泄露其他租户资源。

### 2.3 一致性与事务

在一个只读数据库事务/一致性读取边界内完成批次、用例、当前版本、来源快照及冻结上下文的查询。不得在查询中逐条发起 N+1 查询；应使用批量查询或明确的 join/selectin 策略。

导出期间不锁定业务记录，不修改任何业务表。并发编辑发生时，单次导出必须使用同一数据库读取事务观察到的版本指针和版本内容，不能将新旧版本字段混合。

## 3. XLSX 工作簿结构

### 3.1 工作表一：测试用例

每个有效 TestCase 一行，列顺序冻结如下：

| 序号 | 列名 | 来源 / 规则 |
|---:|---|---|
| 1 | 导出序号 | 本次文件从 1 开始的稳定展示序号 |
| 2 | 用例标识 | `TestCase.case_key`，稳定业务标识 |
| 3 | 当前版本 | `TestCase.current_version_no` |
| 4 | 模块标识 | 冻结来源关系中的 module ID |
| 5 | 模块名称 | 通过服务端模块记录解析；若现有模型无稳定名称字段，实施时按实际模型字段确定，不得从客户端补值 |
| 6 | 用例标题 | 当前版本 content.title |
| 7 | 测试目标 | 当前版本 content.objective |
| 8 | 前置条件 | 当前版本 content.preconditions |
| 9 | 测试步骤 | 按 step_no 升序，多步骤在同一单元格内分段展示“步骤编号 / 操作 / 预期结果” |
| 10 | 后置条件 | 当前版本 content.postconditions |
| 11 | 优先级 | 当前版本 content.priority |
| 12 | 测试数据 | 当前版本 content.test_data，确定性 JSON 序列化 |

说明：
- `case_key` 是稳定用例标识；导出序号仅用于阅读，不替代业务标识。
- 不额外生成 TC001 等易变临时编号。
- 不增加人工审核状态、AI 评分或 Legacy 专属字段。
- 字段顺序、列名和语义均为首期契约；新增列需经单独设计变更。

### 3.2 工作表二：来源追溯

每个 TestCase 一行，与工作表一通过“用例标识”关联。列顺序冻结如下：

| 序号 | 列名 | 来源 / 规则 |
|---:|---|---|
| 1 | 用例标识 | TestCase.case_key |
| 2 | 生成批次编号 | TestCaseGenerationBatch.batch_no |
| 3 | 生成批次 ID | TestCaseGenerationBatch.id |
| 4 | 生成条目 ID | TestCase.generation_item_id |
| 5 | 来源快照 ID | TestCase.test_point_snapshot_id |
| 6 | 来源测试点批次 ID | Batch.source_test_point_batch_id |
| 7 | 来源测试点 ID | TestPointSnapshot.source_test_point_id |
| 8 | 来源测试点版本 ID | TestPointSnapshot.source_test_point_version_id |
| 9 | 来源测试点标识 | TestPointSnapshot.point_key |
| 10 | 来源测试点内容 | TestPointSnapshot.content_snapshot，确定性 JSON 序列化 |
| 11 | 来源内容 SHA-256 | TestPointSnapshot.content_sha256 |
| 12 | 分析 ID | TestPointSnapshot.analysis_id |
| 13 | 需求文档 ID | Batch 关联的冻结需求上下文 |
| 14 | 需求文档版本 ID | Batch 关联的冻结需求上下文 |
| 15 | 模块 ID | TestPointSnapshot.module_id |

来源追溯工作表记录的是生成时依据，不承诺导出需求原文或附件。需求文档 ID / 版本 ID 直接来自 TestCaseGenerationBatch 的不可变来源链，不将原始文件内容打包进 XLSX。

## 4. 导出 API 契约

### 4.1 Endpoint

```http
GET /api/v1/projects/{project_id}/test-case-generation-batches/{batch_id}/export
```

路径参数：
- `project_id`：UUID，必填。
- `batch_id`：UUID，必填。

无请求体、无导出字段自定义参数、无分页参数、无历史版本参数。

### 4.2 成功响应

- HTTP：`200 OK`
- Content-Type：`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`
- Content-Disposition：`attachment`
- 文件名建议：`test-cases-{batch_no}.xlsx`；必须对批次编号进行安全文件名处理，并正确编码非 ASCII 文件名。
- 响应体：完整 XLSX 二进制内容。
- 不包装 JSON Envelope；文件下载响应是该 endpoint 的明确例外。

文件生成完成且通过规模检查后才开始发送响应。响应开始后不得尝试将传输错误改写为 JSON 错误。

### 4.3 错误响应

错误响应沿用项目统一错误 Envelope / 异常处理机制，具体 code 至少包括：

| HTTP | 错误码 | 条件 |
|---:|---|---|
| 401 | 现有认证错误 | 未认证 |
| 403 | 现有权限错误 | 缺少 test_case.export |
| 404 | 现有资源不可见语义 | 项目或批次不属于当前组织/项目，或不可访问 |
| 409 | TEST_CASE_EXPORT_BATCH_NOT_READY | 批次为 queued / running |
| 409 | TEST_CASE_EXPORT_SOURCE_UNAVAILABLE | 当前版本、快照或冻结追溯关联缺失/不一致 |
| 422 | TEST_CASE_EXPORT_EMPTY | 批次内没有有效 TestCase |
| 413 | TEST_CASE_EXPORT_LIMIT_EXCEEDED | 用例数或最终文件大小超过配置上限 |

无权、跨组织、跨项目和不存在资源不得通过错误消息区分其他租户资源是否存在。若项目当前统一权限策略要求无权资源统一 404，应遵循现有策略，不为导出单独改变。

## 5. 权限与租户隔离

复用现有 `test_case.export` 权限，不新增 `test_point.export`、`requirement.export` 或其他权限码。

既有系统角色矩阵：

| 角色 | test_case.export |
|---|---|
| owner | 允许 |
| admin | 允许 |
| test_lead | 允许 |
| tester | 允许 |
| viewer | 拒绝 |

服务端必须：
1. 通过当前认证上下文确定用户和活动组织，不信任客户端传入 organization_id。
2. 校验用户对目标组织具有 `test_case.export`。
3. 校验 project_id 属于活动组织且可访问。
4. 校验 batch_id 属于该 project_id 和组织。
5. 所有相关查询均带 organization_id、project_id、batch_id 范围。
6. 无权和越权请求 fail closed；不得先查询并返回可枚举的跨租户批次信息。

前端入口显示与否不是授权边界。导出 API 必须独立执行权限校验。

## 6. 批次准入与数据筛选

### 6.1 批次状态

| Batch.status | 导出准入 |
|---|---|
| queued | 拒绝 |
| running | 拒绝 |
| succeeded | 允许 |
| partial | 允许 |
| failed | 允许 |
| cancelled | 允许 |

仅允许终态批次。failed / cancelled 批次如果已有持久化且有效的 TestCase，仍可导出这些成果；不对 generation item 状态额外筛选。

### 6.2 TestCase 筛选

- 只包含目标批次下 `status = active` 且 `deleted_at IS NULL` 的 TestCase。
- 排除 deleted / 软删除记录。
- 不按 generation item 的 succeeded / failed / skipped 状态过滤已经存在的有效 TestCase。
- 不读取或导出历史版本集合。
- 不受测试用例列表 API 的 page_size 上限影响，必须全量导出符合条件的批次记录。
- 结果排序固定为 `created_at ASC, id ASC`，保证同一数据快照下导出顺序稳定。

如果有效用例数为 0，返回 `422 TEST_CASE_EXPORT_EMPTY`，不生成空白工作簿。

## 7. 同步生成与配置化规模限制

### 7.1 执行模式

采用同步 HTTP 请求内生成 XLSX：
1. 认证、权限、项目和批次范围校验。
2. 校验批次状态。
3. 查询有效 TestCase 数量。
4. 若数量超过配置上限，返回 413；不加载全部内容。
5. 在同一只读一致性边界内读取当前版本及来源追溯数据。
6. 生成两个工作表。
7. 检查生成文件实际字节数；超过配置上限则删除临时文件并返回 413。
8. 通过 HTTP 文件响应发送文件；响应结束或中断后清理临时文件。

不新增导出任务表、后台任务、队列、Worker、Outbox 或 AI Task。

### 7.2 配置项

新增服务端配置，具体命名遵循现有 Settings 命名规范：

| 逻辑配置 | 含义 | 要求 |
|---|---|---|
| 最大导出用例数 | 单次导出允许的有效 TestCase 数量上限 | 正整数、可通过环境变量配置 |
| 最大导出文件字节数 | 单次生成 XLSX 文件的最终字节数上限 | 正整数、可通过环境变量配置 |

配置值必须有保守的默认值，并在 PR-09-02 实施前结合部署资源、现有 API 超时和 XLSX 生成方式确定；不得在设计文档中伪造已测得的生产阈值。启动配置校验拒绝 0、负数或非法值。

超过任一限制返回 `413 TEST_CASE_EXPORT_LIMIT_EXCEEDED`，错误详情可包含限制类型和配置上限，不应回显敏感配置或内部路径。

### 7.3 临时文件与资源清理

- 生成文件仅写入受控临时目录，不写入项目上传文件存储。
- 临时目录和文件名不得暴露给客户端。
- 文件响应采用可确保响应完成/取消时关闭文件并删除临时文件的生命周期管理。
- 生成失败、超限、客户端中断均必须触发清理。
- 不记录文件内容或测试数据；日志仅记录组织/项目/批次内部 ID、数量、耗时、结果码和字节数等必要诊断字段。
- 并发请求各自拥有独立临时文件，不共享可变工作簿对象。

## 8. XLSX 内容安全与格式

1. 用户可编辑文本字段不得被解释为 Excel 公式。对以 `=`、`+`、`-`、`@` 等危险前缀开头的文本执行安全写入处理，并通过读取生成文件的测试验证单元格类型/值。
2. 纯数值字段按明确类型写入；不能为了规避公式而破坏合法数值字段。
3. JSON 字段使用 UTF-8、非 ASCII 保留、稳定键排序和紧凑分隔符序列化；不允许 NaN / Infinity。
4. 多步骤按 step_no 升序，每一步在单元格内清晰换行；保留 action 和 expected_result。
5. 长文本、中文、换行、空值和特殊字符必须可读；必要时设置合理列宽、自动换行和首行冻结。
6. 不嵌入外链、宏、公式或外部数据连接。
7. 文件名只使用安全批次编号，不包含需求标题、用户输入文本或其他不受控内容。

## 9. 前端交互契约

导出入口位于测试用例中心的指定生成批次上下文，不提供全局或跨批次导出入口。

交互行为：
- 仅在用户具备导出权限且批次为终态时展示可用导出操作；前端展示逻辑仅用于体验，后端仍强制校验。
- 点击后发起同步下载请求；请求进行中禁用重复点击并展示进行中状态。
- 成功时由浏览器下载 XLSX，文件名采用服务端 Content-Disposition。
- 失败时解析统一错误 Envelope，展示明确、可理解的提示；对 401 / 403 按现有认证和权限体验处理。
- 413 提示用户批次超出当前单次导出规模限制，不提供自动拆批或后台导出旁路。
- 不把二进制响应交给通用 JSON Envelope 解析器。
- 用户重复点击（前一次结束后）允许重新生成；不要求缓存或导出幂等记录。

## 10. OpenAPI 与配置文档

实施时必须同步：
- OpenAPI 增加二进制响应定义及 401 / 403 / 404 / 409 / 413 / 422 错误响应。
- API 描述明确这是同步下载、单批次、当前版本、两个工作表。
- 配置文档说明两个规模上限的环境变量名、默认值、单位、校验规则和部署建议。
- 不新增 Migration；若实施发现必须新增数据库对象，暂停并提交设计变更，不得在本契约下自行扩展。

## 11. 验收矩阵

| ID | 类别 | 验收标准 |
|---|---|---|
| EX-01 | 正常下载 | 指定终态批次返回 200，浏览器获得有效 XLSX |
| EX-02 | 工作簿结构 | 恰有“测试用例”“来源追溯”两个工作表，列名和顺序一致 |
| EX-03 | 当前版本 | 修改过的用例导出当前版本内容及正确版本号 |
| EX-04 | 历史版本排除 | 不生成历史版本明细或重复用例行 |
| EX-05 | 来源快照 | 来源 ID、版本 ID、point_key、内容和 SHA-256 与快照一致 |
| EX-06 | 冻结需求依据 | 需求文档 ID / 版本 ID 来源于批次冻结上下文 |
| EX-07 | 模块继承 | 模块 ID 与 Snapshot / TestCase 关联一致 |
| EX-08 | 全量数据 | 超过列表 API 默认页大小仍完整导出全部有效用例 |
| EX-09 | 软删除 | deleted / deleted_at 非空用例被排除 |
| EX-10 | Item 状态 | 已持久化有效用例不因 generation item 非 succeeded 而被错误排除 |
| EX-11 | 批次状态 | queued / running 拒绝；四种终态允许 |
| EX-12 | 空批次 | 无有效用例返回 422，不返回空白 XLSX |
| EX-13 | 数量限制 | 超过最大用例数返回 413，且不加载完整数据集 |
| EX-14 | 文件大小限制 | 最终 XLSX 超过字节上限返回 413，临时文件被清理 |
| EX-15 | 权限矩阵 | owner/admin/test_lead/tester 允许；viewer 拒绝 |
| EX-16 | 组织隔离 | 跨组织访问 fail closed，不泄露批次存在性 |
| EX-17 | 项目隔离 | 跨项目访问 fail closed |
| EX-18 | 当前版本一致性 | current_version 指针/版本号不一致时整次失败 |
| EX-19 | 来源完整性 | Snapshot 缺失或关联不一致时整次失败 |
| EX-20 | Excel 公式注入 | 恶意文本按文本安全写入，不成为可执行公式 |
| EX-21 | 格式 | 中文、换行、长文本、特殊字符、JSON 和多步骤正确呈现 |
| EX-22 | 下载响应 | MIME、Content-Disposition、中文/特殊批次编号文件名正确 |
| EX-23 | 临时文件清理 | 成功、生成异常、超限、客户端中断均清理临时文件 |
| EX-24 | 并发下载 | 并发请求使用独立临时文件，不互相覆盖或串数据 |
| EX-25 | 前端交互 | 批次入口、进行中、成功下载、错误提示与重复点击行为正确 |
| EX-26 | 业务隔离 | 无 AITask、Provider 调用、Worker、Outbox 或业务数据写入 |
| EX-27 | 无 Migration | Alembic 结构无变化，不新增表、列或索引 |

## 12. 实施切片建议

在 PR-09-01 设计冻结后，按以下依赖实施：

- **PR-09-02：只读实施准备**——已完成 Settings、依赖、权限、查询关系、临时文件响应、测试设施核对；见 PR-09-02 文件级实施计划。
- **PR-09-03：后端查询与 XLSX 生成**——依赖锁定、Settings、批量只读查询、版本/快照一致性校验、双工作表、安全写入、服务层测试。
- **PR-09-04：同步文件响应与 API**——权限、项目/批次范围、状态准入、规模限制、临时文件生命周期、OpenAPI 和 API 集成测试。
- **PR-09-05：前端批次导出入口**——下载 API Client、权限展示、批次上下文操作、状态和错误体验、浏览器下载验收。
- **PR-09-06：端到端验收与阶段关闭**——自动化矩阵、CI、本机门禁、真实浏览器、文档和遗留项交接。

若实现中发现必须调整切片依赖，先更新实施索引和本契约，不扩大产品范围。

## 13. 明确不在本契约内的事项

- CSV、PDF 或其他格式。
- 需求文档、测试点独立导出或附件打包。
- 跨批次、跨项目、跨组织导出。
- 历史版本导出或版本选择器。
- 自定义字段、模板、列配置、导出预览。
- 持久化 StoredFile、预签名 URL、导出历史和下载次数。
- 异步导出任务、导出队列、后台 Worker。
- 自动拆分超限批次、后台导出旁路。
- 人工审核、AI Reviewer、审批门禁。
- 数据库 Migration、索引或业务数据写入。

## 14. 设计冻结与实施授权边界

PR-09-01 设计契约已根据用户确认的范围、双工作表、同步下载和配置化规模限制冻结。

**冻结仅代表产品/API/数据/权限/安全/验收设计基线确定，不代表业务代码实施授权。** PR-09-02 只读实施准备已完成，文件级实施计划见 [PR-09-02 导出能力只读实施准备与文件级实施计划](PR-09-02-导出能力只读实施准备与文件级实施计划.md)。后续实际代码切片顺延为 PR-09-03～PR-09-06；进入 PR-09-03 前仍需用户明确授权。

本阶段未修改业务代码、数据库、Migration、OpenAPI、Prompt、AI Provider、Worker、任务状态机或 SSE；未运行数据库命令、测试或应用；未创建或运行 AI 任务，未调用 AI Provider。
