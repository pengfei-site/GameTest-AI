# PR-08 Slice 08 / G8-08-A 工作台基础设计与数据契约

- 文档状态：**设计冻结（实施输入基线）**
- 版本：V1.0
- 冻结日期：2026-12-19
- 目标分支：`refactor/v2.0.0-architecture`
- 适用阶段：G8-08-A～G8-08-E
- 上位计划：[`docs/V2.0 实际建设总计划与交付管理规范.md`](../V2.0%20实际建设总计划与交付管理规范.md)
- 前置建设记录：[`PR-08 Slice 07 AI任务中心与SSE`](PR-08-Slice-07-AI任务中心与SSE建设记录.md)

## 1. 目的与冻结结论

本文冻结 G8-08「组织级首页 + 项目级工作台」的基础设计、数据来源、API Schema、权限边界、统计口径、SQL 查询策略和验收标准，作为 G8-08-B（组织级首页）与 G8-08-C（项目级工作台）实施输入。

### 1.1 总体结构

1. **组织级首页**：展示当前组织可访问的项目列表、项目状态和项目入口；提供现有业务中心快捷入口。
2. **项目级工作台**：展示项目基本信息、需求进度、测试点资产、测试用例资产和 AI 任务状态，并链接到既有业务中心。
3. 业务中心继续承担需求上传、分析、确认、测试点/测试用例生成、编辑等业务操作。工作台只负责汇总、上下文组织和导航。

### 1.2 冻结决策

| 项目 | 冻结决策 |
|---|---|
| 组织级项目列表 | 复用现有项目列表 API；后续优化为数据库分页，不改变既有响应语义 |
| 项目详情 | 复用现有项目详情 API |
| 项目级概览 | 新增一个只读聚合 API：`GET /api/v1/projects/{project_id}/workbench/summary` |
| 聚合范围 | 项目、需求、测试点、测试用例、AI 任务五个区域 |
| 权限 | 按区域分别授权；无权限区域显式返回 `available=false` |
| 数据计算 | 服务端 SQL 聚合；禁止前端通过当前页长度推算总量 |
| 业务操作 | 不在工作台复制业务写操作，跳转到现有业务中心 |
| 任务实时能力 | 复用 G8-07 Task Center / SSE / result_resource / 深链契约 |
| 最近活动 | 不纳入本切片 |
| 组织级待办聚合 | 不纳入本切片，避免虚构跨项目口径 |
| 数据库变更 | 当前设计不要求新增表或 Migration；索引仅在实测后决定 |
| 内部 Metrics | 不复用 `/internal/metrics/ai-platform` 作为业务 API |

### 1.3 明确不包含

- 不重建项目、需求、测试点、测试用例或 AI 任务中心。
- 不重建 AI 任务状态机、Attempt、TaskEvent、SSE、取消或重新发起契约。
- 不新增人工审核、AI Reviewer、模块编辑或模块管理页。
- 不重做 AI 配置管理，不改变 Prompt、Schema 或 Provider 调用。
- 不实现导出；导出归 PR-09 单独规划。
- 不包含 VPS / HTTPS / Staging 部署专项。
- G8-07 尚未验证的断线恢复、任务分页交互、取消和重新发起继续按原记录暂缓；不为 G8-08 验收制造 AI 任务或调用 Provider。

## 2. 现有 API 审查与复用决策

以下是设计审查基线。实现前如 API 路径、响应结构或权限常量已有后续变化，应以目标分支当前代码和 OpenAPI 为准，并在实施记录中说明偏差。

| 工作台数据 | 现有 API / 资源 | 当前能力与限制 | 决策 |
|---|---|---|---|
| 组织项目列表 | `GET /organizations/{org_id}/projects?page=&page_size=` | 返回项目字段及 `meta.page/page_size/total`；当前 Service 先查询组织全部未删除项目，再由 Python 切片，total 准确但数据库未分页 | 复用；G8-08-D 优化为 SQL LIMIT/OFFSET + COUNT |
| 项目详情 | `GET /projects/{project_id}` | 单条项目资源，按项目权限检查 | 复用 |
| 需求文档 | `GET /projects/{project_id}/requirement-documents` | 全量列表，无分页 total | 工作台不调用列表计算总量 |
| 需求分析 | `GET /projects/{project_id}/requirement-documents/{document_id}/analyses` | 返回分析修订列表；分析投影包含模块信息，当前列表实现逐条加载模块信息 | 工作台不循环调用；聚合接口读取轻量当前状态 |
| 待确认问题 | `GET /projects/{project_id}/analyses/{analysis_id}/questions` | 当前分析范围的问题及最新确认事件状态；非跨文档聚合接口 | 工作台不循环调用 |
| 测试点批次 / 资产 | 项目批次列表、批次测试点列表 | 当前为全量查询；测试点 DTO 逐条加载模块元数据 | 工作台只做 COUNT / GROUP BY，不读取正文 |
| 测试用例批次 / 资产 | 项目批次列表、批次 Case 分页列表 | Case 列表支持 page/page_size，但响应未提供 total；DTO 逐条读取模块元数据 | 工作台不使用分页列表推算总量 |
| AI 任务 | `GET /projects/{project_id}/tasks?page=&page_size=&status=` | 有服务端分页、状态过滤和 total；列表 DTO 还会解析真实业务资源 | 任务中心复用；工作台用 SQL 状态分组，不加载 DTO / 事件 / Attempt |

### 2.1 Envelope 约定

新增聚合接口遵循现有 API Envelope：

- 成功响应：`{ "data": ..., "meta": { "request_id": ... } }`
- 项目不存在、已软删除、无权访问：按既有项目资源安全语义返回 404，不泄露资源存在性。
- 区域权限不足：仅该区域返回 `available=false`，其他已授权区域仍可返回。
- 不将权限不足伪装成零数据。

## 3. 新增 API 契约

### 3.1 Endpoint

```http
GET /api/v1/projects/{project_id}/workbench/summary
Authorization: Bearer <access-token>
```

- 方法：GET
- 语义：只读、无副作用、可重复请求。
- Path：`project_id`，UUID。
- Query：无分页参数；返回固定区域摘要，不返回资产明细。
- Cache：初版不定义跨请求缓存；必须反映当前已提交数据。
- 项目权限：首先要求 `project.read`。
- 项目软删除：404。
- archived 项目：允许读取摘要；前端只提供只读查看和导航，不提供新建/编辑/生成入口。

### 3.2 顶层 Schema

```json
{
  "data": {
    "project": {
      "id": "uuid",
      "organization_id": "uuid",
      "name": "string",
      "key": "string",
      "description": "string | null",
      "status": "active | archived",
      "created_at": "date-time",
      "updated_at": "date-time"
    },
    "requirements": {
      "available": true,
      "document_count": 0,
      "documents_without_version_count": 0,
      "latest_version_parse_status_counts": {
        "pending": 0,
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "failed": 0
      },
      "current_analysis_status_counts": {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "failed": 0,
        "cancelled": 0
      },
      "documents_without_current_analysis_count": 0,
      "pending_confirmation_count": 0
    },
    "test_points": {
      "available": true,
      "active_count": 0,
      "generation_batch_status_counts": {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "partial": 0,
        "failed": 0,
        "cancelled": 0
      },
      "latest_batch": null
    },
    "test_cases": {
      "available": true,
      "active_count": 0,
      "generation_batch_status_counts": {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "partial": 0,
        "failed": 0,
        "cancelled": 0
      },
      "latest_batch": null
    },
    "ai_tasks": {
      "available": true,
      "status_counts": {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "partial": 0,
        "failed": 0,
        "cancel_requested": 0,
        "cancelled": 0
      }
    },
    "generated_at": "date-time"
  },
  "meta": {
    "request_id": "string | null"
  }
}
```

上述计数对象必须完整返回其定义的状态键；没有记录时值为 0。若未来数据库增加状态枚举，必须同步更新 Schema、聚合实现、前端展示和测试，不得静默丢弃新状态。

### 3.3 latest_batch Schema

```json
{
  "id": "uuid",
  "batch_no": 1,
  "status": "queued | running | succeeded | partial | failed | cancelled",
  "created_at": "date-time",
  "finished_at": "date-time | null"
}
```

按 `created_at DESC, id DESC` 选择最新批次，保证时间相同时结果确定。没有批次时为 `null`。

### 3.4 无权限区域 Schema

```json
{
  "available": false
}
```

无权限区域不返回计数、批次 ID、名称、时间或任何可推断资源存在性的数据。前端展示“无访问权限”而不是“暂无数据”。

## 4. 权限矩阵与隔离要求

| 区域 | 必需权限 | 无权限响应 |
|---|---|---|
| 项目基本信息 | `project.read` | 整个接口按项目安全语义 404 |
| 需求概览 | `requirement.read` | `{ "available": false }` |
| 测试点概览 | `test_point.read` | `{ "available": false }` |
| 测试用例概览 | `test_case.read` | `{ "available": false }` |
| AI 任务概览 | `ai_task.read` | `{ "available": false }` |

强制规则：

1. 通过当前登录 Principal 确定用户身份，不接受客户端传入 organization_id 作为授权依据。
2. 先按 project_id 定位未软删除项目，再检查其所属组织的 `project.read`。
3. 每个区域独立检查对应权限；禁止因拥有 project.read 就隐式授予全部业务数据权限。
4. 每条 SQL 都必须限定已验证的 `organization_id` 与 `project_id`；涉及关联资源时验证其组织/项目链路。
5. 跨组织、跨项目 UUID 不得造成数据泄露；项目不可见统一返回 404。
6. archived 项目允许只读摘要；创建、更新、生成等操作仍由原业务 API 执行原有状态校验。
7. 不能使用 `/internal/metrics/ai-platform` 替代业务聚合接口；该接口属于内部 Metrics。
8. 组织首页项目列表继续使用 `project.read` 组织权限，不将其他组织成员或项目混入当前组织。

## 5. 统计口径

### 5.1 通用原则

- 统计范围均为当前项目、当前组织且未软删除的有效资源。
- 所有数量由服务端数据库查询得到，不从前端分页结果、当前页面行数或缓存猜测。
- 状态分布返回完整枚举；每个状态计数非负整数。
- 工作台是时点快照，不承诺多个区域跨查询的全局事务快照；`generated_at` 表示服务端组装响应的时间。
- 不将历史修订、历史版本、历史事件或已删除资产重复计数。

### 5.2 需求概览

- `document_count`：项目中 `deleted_at IS NULL` 的需求文档数量，包含 active / archived 文档；文档状态不改变其资产存在性。
- 最新版本：每份文档按 `version_no DESC, id DESC` 选择唯一最新版本。
- `documents_without_version_count`：没有任何版本的未删除需求文档数量。
- `latest_version_parse_status_counts`：对每份文档的最新版本按 parse_status 分组；没有版本的文档不进入状态分布。
- 当前分析：仅关联每份文档最新版本的 `RequirementAnalysis.is_current=true` 分析记录。
- `current_analysis_status_counts`：对上述当前分析按 queued / running / succeeded / failed / cancelled 分组；没有当前分析的文档不进入状态分布。
- `documents_without_current_analysis_count`：没有当前分析记录的未删除需求文档数量，包括无版本文档。
- `pending_confirmation_count`：只统计当前分析状态为 succeeded 的分析中的问题；每个问题取最新 `QuestionResolutionEvent.revision_no` 事件，无事件或最新 action 为 reopened 计为 pending，最新 action 为 resolved / revised 计为非 pending。按问题唯一 ID 计数，不按事件数计数。
- 历史分析修订和非最新文档版本的问题不计入当前待确认数量。

### 5.3 测试点概览

- `active_count`：当前项目 `TestPoint.status='active'` 的数量；排除 deleted。
- `generation_batch_status_counts`：当前项目所有 TestPointGenerationBatch 按其 status 分组。
- `latest_batch`：当前项目最新 TestPointGenerationBatch，按 created_at DESC、id DESC。
- 不读取 `current_content`、版本正文、模块逐条投影或来源规则正文。

### 5.4 测试用例概览

- `active_count`：当前项目 `TestCase.status='active'` 的数量；排除 deleted。
- `generation_batch_status_counts`：当前项目所有 TestCaseGenerationBatch 按 status 分组。
- `latest_batch`：当前项目最新 TestCaseGenerationBatch，按 created_at DESC、id DESC。
- 不读取 Case 正文、Steps、Snapshot 内容或 Version History。

### 5.5 AI 任务概览

- 仅统计 `AITask.project_id = 当前项目` 的任务。
- 按 queued / running / succeeded / partial / failed / cancel_requested / cancelled 分组。
- 组织级但 project_id 为空的任务不计入任何项目。
- 不查询 Attempt、TaskEvent、Outbox，不解析 result_resource，不建立 SSE 连接。
- 任务状态以 AITask 当前持久化 status 为准，不由工作台自行推断。

## 6. SQL 查询策略与性能约束

### 6.1 查询计划

聚合 Service 应以固定数量的集合查询实现，不得逐文档、逐批次、逐测试点或逐 Case 查询。

建议的逻辑查询单元：

1. 项目基本信息和组织归属（并完成 project.read 授权）。
2. 需求文档数量、最新版本与解析状态分布（CTE / window function 或等价集合查询）。
3. 最新版本当前分析状态与无当前分析文档数。
4. 成功当前分析的问题及每题最新确认事件状态聚合。
5. 测试点 active COUNT。
6. 测试点生成批次状态 GROUP BY 与最新批次查询。
7. 测试用例 active COUNT。
8. 测试用例生成批次状态 GROUP BY 与最新批次查询。
9. AI 任务状态 GROUP BY。

允许将相关统计合并为更少 SQL；以上是逻辑查询边界，不要求机械地执行九次往返。查询次数不得随项目内资源数量线性增长。

### 6.2 推荐 SQL 模式

- 最新版本：`row_number() over (partition by requirement_document_id order by version_no desc, id desc)`。
- 当前分析：按 document_version_id 关联 `is_current=true`，并同时限定 organization_id / project_id。
- 最新确认事件：`row_number() over (partition by question_id order by revision_no desc, id desc)`，或使用等价的 PostgreSQL DISTINCT ON。
- 状态统计：`GROUP BY status`，由 Service/Schema 补齐零值状态键。
- 数量统计：`COUNT(*)`，不加载实体集合到 Python 再 len()。
- 最新批次：`ORDER BY created_at DESC, id DESC LIMIT 1`。
- 所有聚合只选取必要列，避免加载 JSONB 正文。

### 6.3 N+1 与分页约束

- 禁止在循环中对每条需求文档查询分析或模块。
- 禁止在循环中对每条问题查询事件。
- 禁止在循环中对每条测试点 / Case 查询模块元数据。
- 工作台不调用全量列表 API 来计算 count。
- 组织项目列表当前 Python 切片必须在后续优化中改为 SQL 分页 + COUNT；保持 `page`、`page_size`、`total` 响应语义。
- 新聚合接口不返回测试资产明细，不需要分页。

### 6.4 索引与实测

现有相关索引包括项目范围、文档版本、分析当前记录、问题/事件、测试点批次、测试用例批次和 AI 任务组织状态索引。

AI 任务当前已有 `(organization_id, status, created_at)` 等索引，但项目级状态聚合还过滤 project_id。候选索引：

```sql
CREATE INDEX ix_ai_tasks_project_status_created
ON ai_tasks (organization_id, project_id, status, created_at);
```

该索引**不是本次冻结的必需 Migration**。只有在真实 E2E 数据执行 `EXPLAIN (ANALYZE, BUFFERS)`、确认现有索引导致明显扫描成本后，才可提出 Migration。其他索引同样遵循证据驱动，不凭 ORM 声明推断性能。

性能验证需记录数据量、查询计划、扫描行数、Buffers、执行时间和并发条件；本设计阶段未执行数据库运行时基准，不宣称已通过性能验收。

## 7. 前端数据加载与交互契约

1. 组织首页调用组织项目列表 API；项目列表为空时显示空态，不虚构项目。
2. 项目工作台进入后调用一次 summary API；按区域展示可用数据。
3. 区域 `available=false` 显示无权限状态；计数为零显示真实空数据状态；请求失败显示可重试错误状态。
4. 刷新后通过现有组织 / 项目路由上下文恢复；项目切换后清除旧项目摘要，避免短暂展示上一项目数据。
5. 工作台中的需求、测试点、测试用例、AI 任务入口跳转到原业务中心。
6. G8-07 深链继续使用已有 URL 参数和 result_resource 契约；不另造任务深链格式。
7. archived 项目显示只读状态提示，不展示可发起写操作的按钮。
8. 首版不展示最近活动时间线或组织级跨项目待办总数。

## 8. 验收标准

### 8.1 API / 数据验收

| ID | 验收项 | 通过标准 |
|---|---|---|
| W08-API-001 | 组织项目列表分页 | total 准确；数据库执行 LIMIT/OFFSET + COUNT，不再全量加载后 Python 切片 |
| W08-API-002 | 项目摘要接口 | 单次 HTTP 请求返回五个区域及 generated_at |
| W08-API-003 | 最新需求版本 | 每份文档只选唯一最新版本；无版本文档准确计数 |
| W08-API-004 | 当前分析 | 只统计最新版本对应的 is_current 分析，不重复计历史修订 |
| W08-API-005 | 待确认问题 | 无事件/reopened 为 pending；resolved/revised 非 pending；按 question 唯一计数 |
| W08-API-006 | 测试点统计 | active 数量排除 deleted；批次状态分布准确 |
| W08-API-007 | 测试用例统计 | active 数量排除 deleted；批次状态分布准确 |
| W08-API-008 | AI 任务统计 | 仅当前项目任务，状态分组与 AITask 持久化状态一致 |
| W08-API-009 | 分区权限 | 各区域独立权限；无权区域只返回 available=false |
| W08-API-010 | 组织隔离 | 跨组织资源不可见，返回安全的 404 |
| W08-API-011 | 项目隔离 | 同组织其他项目资源不进入统计 |
| W08-API-012 | 查询数量 | 不出现逐条查询导致的 N+1；查询次数不随资源数量线性增长 |
| W08-API-013 | 查询性能 | 使用真实 PostgreSQL 执行计划和代表性数据验证；记录 EXPLAIN ANALYZE / BUFFERS |
| W08-API-014 | archived 项目 | 可读摘要；不开放写操作入口 |
| W08-API-015 | 空数据 | 计数准确为零、状态键完整、latest_batch 为 null |
| W08-API-016 | 请求失败 | 前端不将请求失败或无权限伪装为零数据 |

### 8.2 工作台验收矩阵

原 G8-08 W08-001～W08-025 保留，解释如下：

| ID | 验收项 | 通过标准 |
|---|---|---|
| W08-001 | 登录进入组织首页 | 展示当前组织可访问项目 |
| W08-002 | 组织切换 | 列表与入口按新组织刷新，不残留旧组织数据 |
| W08-003 | 项目列表权限过滤 | 仅显示当前用户有权访问的项目 |
| W08-004 | 项目入口 | 正确进入目标项目工作台 |
| W08-005 | 项目基本信息 | 与项目详情 API 一致 |
| W08-006 | 需求概览 | 与数据库及需求中心口径一致 |
| W08-007 | 分析状态 | 仅统计最新版本当前分析 |
| W08-008 | 待确认问题 | 与最新确认事件状态一致 |
| W08-009 | 测试点概览 | 与 active 测试点和批次记录一致 |
| W08-010 | 测试用例概览 | 与 active Case 和批次记录一致 |
| W08-011 | AI 任务概览 | 与当前项目 AITask 状态分布一致 |
| W08-012 | 失败任务业务入口 | 复用 G8-07 result_resource 深链 |
| W08-013 | 业务中心跳转 | 正确进入对应中心和项目上下文 |
| W08-014 | 刷新恢复 | 刷新后仍定位正确组织 / 项目 |
| W08-015 | 项目切换 | 清除旧数据并加载新项目摘要 |
| W08-016 | 空项目 | 显示真实空态 |
| W08-017 | 无权限 | 区域级无权限状态，不泄露计数 |
| W08-018 | 请求失败 | 显示错误和重试入口 |
| W08-019 | 数据刷新 | 手动刷新后更新摘要 |
| W08-020 | 统计一致性 | 页面数据与对应数据库统计一致 |
| W08-021 | 组织隔离 | 不展示其他组织项目或资产 |
| W08-022 | 项目隔离 | 不展示同组织其他项目资产 |
| W08-023 | 窄屏 | 320px / 768px 可用，不出现关键内容溢出 |
| W08-024 | 主题 | 浅色 / 深色主题均可读 |
| W08-025 | 现有功能回归 | 原业务中心与 G8-07 深链行为不回归 |

### 8.3 关闭门槛

- P0：权限、组织/项目隔离、数据口径、项目上下文和深链必须全部通过。
- P1：组织/项目概览、业务进度和任务状态全部通过，G8-08 才可关闭。
- P2：最近活动、视觉微调等体验增强可后续迭代，不得描述为本切片已交付。
- 自动化 CI 通过不替代用户真实浏览器验收。
- 未执行的真实数据库性能测试不得标记通过。

## 9. G8-08-B 实施准备清单

G8-08-A 设计冻结后，G8-08-B 只负责组织级首页，建议按以下顺序实施：

1. 复核当前 App 路由、组织上下文来源和组织切换机制。
2. 复用组织项目列表 API 与现有项目入口，不先新增组织级聚合 API。
3. 优先实现项目列表、项目状态、项目工作台入口和业务中心快捷入口。
4. 明确空组织、无组织、无项目、请求失败、无权限状态。
5. 项目列表分页优化属于接口性能任务；除非实施中证据表明必须同步完成，否则不要扩大 B 的 UI 范围。
6. 组织切换后清理 React Query / 页面状态中旧组织的数据。
7. 不在组织首页统计跨项目待确认问题或 AI 任务数量。
8. 按 W08-001～W08-004、W08-016～W08-018、W08-021 和 W08-025 的相关部分验收。

B 阶段实施前仍须只读核对当前主线 App 路由、组织上下文、项目列表 Client、权限和测试现状；本文件不授权跳过实施前代码审查。

## 9.1 G8-08-B 独立实施依据

G8-08-B 的文件级改造、逐步实施顺序、自动化测试矩阵、真实浏览器验收和完成定义，统一以 [`PR-08-Slice-08-G8-08-B-组织级首页实施计划.md`](PR-08-Slice-08-G8-08-B-组织级首页实施计划.md) 为准。该计划细化本契约，不改变本契约冻结的范围、字段、权限和统计语义。

## 10. 设计审查边界与后续验证

本设计已完成源码层 API、Service、ORM 和前端 Client/页面审查，但没有连接 E2E 数据库执行 EXPLAIN，也没有运行真实浏览器或性能基准。

以下事项属于实施/验收阶段，不阻止设计冻结：

- 真实 PostgreSQL 查询计划、索引选择与代表性数据性能验证。
- 聚合查询的具体 SQLAlchemy 表达和查询数验证。
- 新增 API 的 OpenAPI / Pydantic Schema 实现验证。
- 分区权限、跨组织和跨项目负向集成测试。
- 前端桌面 / 窄屏、浅色 / 深色和真实后端浏览器验收。

任何实现如需改变本契约中的字段、统计口径、权限或范围，必须先更新本设计文档并说明变更原因，不得由实现细节静默改变产品语义。

## 11. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| V1.0 | 2026-12-19 | G8-08-A 只读设计深化完成，冻结组织级 + 项目级工作台结构、项目摘要 API、权限、统计、查询和验收契约。 |
