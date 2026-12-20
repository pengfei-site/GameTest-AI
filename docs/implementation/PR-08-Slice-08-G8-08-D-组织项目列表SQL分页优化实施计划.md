# PR-08 Slice 08 / G8-08-D 组织项目列表 SQL 分页优化实施计划

- 文档状态：**实施完成；功能验收通过；性能基准因代表性数据不足而暂缓；G8-08-D 结项**
- 版本：V1.0（只读准备稿）
- 准备日期：2026-12-21
- 目标分支：`refactor/v2.0.0-architecture`
- 只读基线 HEAD：`e62ea29404cd1613133da35e871d1cc9f9192773`
- 上位契约：[G8-08-A 工作台基础设计与数据契约](PR-08-Slice-08-G8-08-A-工作台基础设计与数据契约.md)
- 前置阶段：[G8-08-C 项目级工作台实施计划](PR-08-Slice-08-G8-08-C-项目级工作台实施计划.md) · [建设记录](PR-08-Slice-08-G8-08-C-项目级工作台建设记录.md)

## 1. 文档职责与授权边界

本文记录 G8-08-D 的只读代码审查、冻结 API 契约复核、SQL 实施建议、风险和验收门槛。本文不构成代码实施授权。

**本次只读准备没有修改业务代码、数据库结构、Migration、索引、前端交互或 API 契约；没有运行数据库写操作，没有创建 AI 任务或调用 AI Provider。**

实施必须由用户另行明确授权。任何索引 / Migration 变更都必须先有真实 PostgreSQL 查询计划与数据规模证据，不能因本计划而自动实施。

## 2. 目标与冻结范围

将组织项目列表接口从“读取当前组织全部未软删除项目，再在 Python 中切片”调整为“数据库分页 + 数据库 COUNT”，降低组织项目数量增长时的全量实体加载、网络传输和 Python 内存开销。

唯一目标接口：

```http
GET /api/v1/organizations/{org_id}/projects?page=1&page_size=20
```

范围仅限该接口的数据查询路径和对应自动化测试。保持现有 API 响应、权限、排序、项目生命周期语义和前端使用方式。

### 明确不包含

- 不新增聚合 API、路由、请求参数或响应字段。
- 不改变 `page`（默认 1、最小 1）和 `page_size`（默认 20、范围 1～100）。
- 不改变组织级 `project.read` 权限检查及无权限安全语义。
- 不改变项目创建、更新、归档、软删除、恢复、已删除项目列表。
- 不改变前端分页 UI、React Query Key 或 `projectApi.ts` 的请求契约。
- 不新增索引或 Migration，除非性能实测证明必要并获得单独授权。
- 不涉及 G8-08-C 工作台 Summary API、G8-08-E 或全站 UI/UX。
- 不触碰 Prompt、AI Provider、Worker、AITask 状态机、Attempt、TaskEvent、Outbox 或 SSE。

## 3. 当前代码基线审查

### 3.1 API 路由

文件：`backend/app/api/projects.py`

当前 `list_projects`：
- 路径为 `/organizations/{org_id}/projects`。
- 使用 `require_org_permission("project.read")`。
- 参数约束为 `page >= 1`、`1 <= page_size <= 100`，默认值分别为 1 和 20。
- 调用 `ProjectService(session).list(org_id)` 获取全部项目。
- Python 侧计算 `start = (page - 1) * page_size`，再执行列表切片。
- `meta` 返回 `request_id`、`page`、`page_size`、`total=len(projects)`。

### 3.2 Service / Repository

文件：`backend/app/projects/service.py`

`ProjectRepository.list_for_organization` 当前查询：
- `Project.organization_id == organization_id`
- `Project.deleted_at IS NULL`
- `ORDER BY Project.name, Project.id`
- 将所有实体加载到 Python 列表。

`ProjectService.list` 仅转发该全量列表查询；路由随后在 Python 中分页。

### 3.3 数据模型与现有索引

文件：`backend/app/projects/models.py`

当前模型定义：
- 主键 `projects.id`。
- 唯一约束 `(organization_id, id)`。
- 唯一约束 `(organization_id, key)`。
- 普通索引 `ix_projects_org_status(organization_id, status)`。
- 软删除过滤字段 `deleted_at`。

Migration `backend/alembic/versions/0004_projects.py` 创建上述项目表和 `ix_projects_org_status`；Migration `0015_project_restore_state.py` 增加 `deleted_previous_status`，未增加分页索引。

只读审查未证明当前索引足以满足“组织过滤 + 未删除过滤 + name/id 排序”的分页查询，也未证明必须新增索引。**不能仅凭 ORM 索引声明或小样本查询推断索引收益。**

### 3.4 前端调用

文件：`frontend/src/projectApi.ts`
- `listProjects(organizationId, page, pageSize)` 已发送 `page` 与 `page_size`。
- `ApiEnvelope.meta` 已声明 `page`、`page_size`、`total`。

文件：`frontend/src/ProjectsPage.tsx`
- 使用 `["projects", organizationId, page]` 作为列表 Query Key。
- 当前请求固定传入 page size 20。
- 页面根据响应 `meta.total` 和 `meta.page_size` 计算页数。
- 因此 D 的目标是后端查询实现优化；当前没有证据要求修改前端契约或分页交互。

### 3.5 现有自动化测试

主要集成测试文件：`backend/tests/test_projects_files.py`。
其中 `test_project_api_is_tenant_scoped_and_key_is_unique` 覆盖项目列表基本读取、组织权限隔离、软删除后列表隐藏、恢复后重新出现等行为；当前列表测试只创建少量项目，没有覆盖多页、越界页和 COUNT 语义。

`backend/tests/test_project_restore.py` 覆盖软删除 / 恢复 Service 行为，不是分页测试。

## 4. 冻结 API 与数据语义

| 项目 | 必须保持的语义 |
|---|---|
| Endpoint | `GET /api/v1/organizations/{org_id}/projects` |
| Query | `page` 默认 1、最小 1；`page_size` 默认 20、范围 1～100 |
| Data | 当前页项目数组，字段结构继续使用现有 `_project` 投影 |
| Meta | `request_id`、`page`、`page_size`、`total` |
| Scope | 当前 `org_id` 下且 `deleted_at IS NULL` 的项目 |
| Status | active 与 archived 都包含；软删除项目排除 |
| Order | `name ASC, id ASC`，保持确定性排序 |
| Permission | `require_org_permission("project.read")`，保持不变 |
| Empty / overflow | 空组织返回空数组、total=0；超出末页返回空数组但 total 仍为完整匹配数 |

`total` 必须是当前组织全部未软删除项目数量，不是当前页长度。不能只查询 page rows 后用 `len(rows)` 作为 total。

## 5. SQL 实施建议

建议在 Repository 提供明确的分页查询能力，避免全量加载实体。

### 5.1 数据页查询

逻辑 SQL：

```sql
SELECT projects.*
FROM projects
WHERE organization_id = :organization_id
  AND deleted_at IS NULL
ORDER BY name ASC, id ASC
LIMIT :page_size
OFFSET :offset;
```

其中 `offset = (page - 1) * page_size`。使用 SQLAlchemy `select(Project)...limit(page_size).offset(offset)`，保持排序字段及顺序不变。

### 5.2 总数查询

逻辑 SQL：

```sql
SELECT COUNT(*)
FROM projects
WHERE organization_id = :organization_id
  AND deleted_at IS NULL;
```

使用 SQLAlchemy `select(func.count()).select_from(Project)...`，只取标量，不加载项目实体。

### 5.3 Service / Route 责任建议

- Repository 返回当前页实体和独立 total，或提供两个语义明确的方法；不再返回全量列表供路由切片。
- Service 只负责组织查询结果，不引入额外状态过滤。
- Route 继续负责参数验证、Envelope、现有 `_project` 投影与 meta。
- COUNT 与 page query 必须复用完全相同的组织 / 软删除过滤条件，避免总数和页面数据范围不一致。
- 默认 PostgreSQL READ COMMITTED 下，两条 SELECT 之间若恰好有并发新增 / 删除，可能出现短暂的 total 与 page rows 不同时间点现象。当前冻结契约没有跨语句强一致快照要求；若用户要求强一致，必须先单独决策事务隔离 / 单语句方案，不在本次实施中擅自改变全局事务策略。

## 6. 权限、租户与生命周期边界

- 组织授权仍由 `require_org_permission("project.read")` 在查询前完成。
- Repository 查询必须同时限定 `organization_id`，不能仅凭前置依赖而移除 SQL 租户过滤。
- COUNT 与 page rows 必须使用相同 `organization_id` 和 `deleted_at IS NULL` 条件。
- archived 项目继续出现在正常项目列表；项目 status 不应成为列表过滤条件。
- soft-deleted 项目不出现在正常列表；恢复后按既有 name/id 顺序重新参与分页。
- 已删除项目列表 `/projects/deleted` 不属于本次优化范围。
- 不修改组织权限依赖或身份 / Membership 查询。

## 7. 测试与验收矩阵

实施至少应覆盖：

1. 默认参数返回第一页、page=1、page_size=20、total 正确。
2. 显式 page / page_size 生效，跨页记录不重复、不遗漏。
3. 多项目同名时以 id 作为稳定次级排序，翻页结果确定。
4. active 与 archived 项目均计入 total 并正常返回。
5. soft-deleted 项目不进入当前页，也不计入 total；恢复后重新进入列表。
6. 多组织数据隔离：另一个组织项目不能混入 data 或 total。
7. 空组织返回 data=[]、total=0。
8. page 超过最后一页时返回 data=[]，total 保持完整计数。
9. page=0、page_size=0、page_size>100 仍返回 422。
10. 已有项目生命周期与权限集成测试继续通过。

推荐在 `backend/tests/test_projects_files.py` 的现有项目 API 集成测试基础上补充多页场景，或新增独立分页集成测试；优先使用真实 PostgreSQL E2E 测试验证 SQL 行为。不要只用 Python list 模拟分页。

## 8. 性能验证与索引准入

必须区分“消除全量实体加载”与“数据库查询计划已优化”两种结论。

实施前后在相同数据库、相同组织数据规模和相同参数下记录：
- 当前组织未删除项目数量、组织总量、active / archived 分布；
- page 1、典型中间页、末页的查询计划；
- COUNT 查询计划；
- `EXPLAIN (ANALYZE, BUFFERS)` 的扫描行数、Buffers、排序方式和执行时间；
- 是否出现大范围顺序扫描、显著排序开销或随 offset 增长的明显退化。

索引准入规则：
- 先测试仅采用 LIMIT / OFFSET + COUNT 的实现。
- 只有真实代表性数据的 EXPLAIN 证明现有索引无法满足目标，且候选索引有可测量收益时，才形成独立索引提案。
- 新索引必须说明写入成本、存储成本、构建锁风险、Migration 升级 / 回滚策略；未经单独授权不得新增 Migration。
- 当前小样本或本地数据的低毫秒结果不能外推生产规模。

## 9. 文件范围建议

预期业务代码范围：
- `backend/app/projects/service.py`
- `backend/app/api/projects.py`

预期测试范围：
- `backend/tests/test_projects_files.py` 或新增分页专项集成测试文件。

默认不修改：
- `frontend/src/projectApi.ts`
- `frontend/src/ProjectsPage.tsx`
- `backend/app/projects/models.py`
- `backend/alembic/versions/*`
- 身份 / 权限、数据库连接池、其他项目生命周期 API。

若实施审查发现必须扩大范围，应先停止并提出原因，不自行扩大文件范围。

## 10. 风险与回滚

| 风险 | 控制措施 |
|---|---|
| COUNT 与 page rows 过滤条件漂移 | 共享过滤条件构造，测试 total 与返回记录一致 |
| 删除 / 恢复后 total 错误 | 生命周期集成测试覆盖 |
| 组织隔离回归 | COUNT 与 page query 都限定 organization_id，跨组织测试 |
| 同名项目跨页顺序不稳定 | 保留 `name, id` 双字段排序 |
| 深页 OFFSET 成本偏高 | 先按冻结 API 做 offset 分页；实测后再评估是否另立 keyset 设计，不能擅自改 API |
| 未经证据新增索引 | EXPLAIN 门禁 + 单独授权 |
| 误改前端分页契约 | 本次不改前端请求 / 响应形状 |

回滚优先通过回退 Repository / Route 代码恢复原全量列表行为；本计划不包含数据库结构变更，因此默认无 Migration 回滚步骤。

## 11. 实施拆分建议

- **D-00 只读准备**：已完成。核对 A 契约、目标路由、Service / Repository、Project 模型 / 现有索引、前端调用和现有测试。
- **D-01 Repository / Service SQL 分页**：已完成。Repository 使用独立 COUNT 与带 LIMIT/OFFSET 的数据页查询；COUNT 与数据查询共享组织和软删除过滤条件；排序保持 name ASC、id ASC。
- **D-02 API 集成测试与回归**：已完成。新增分页契约集成测试；本机专项测试 4/4 通过，Ruff format、Ruff check、Mypy、Alembic upgrade 与 alembic check 均通过；GitHub Backend CI #2039 通过。
- **D-03 PostgreSQL 查询计划与阶段验收**：功能验收已完成，性能基准暂缓。真实浏览器可验证场景通过；E2E 数据库当前 6 个组织、每个组织 1 个未软删除项目，均为 active。跨页浏览器操作及代表性规模 EXPLAIN 无法由当前数据证明，用户选择不在 E2E 或 Test DB 构造基准数据。故不宣称生产规模性能提升，不提出索引变更。

## 12. 当前结论与下一步

- G8-08-C 已正式完成；G8-08-D 的 D-00 至 D-03 已按冻结范围实施与验收。
- D-01 Repository / Service SQL 分页、D-02 API 集成测试与回归已完成。
- D-03 可执行的功能验收已完成；浏览器跨页场景因 E2E 当前组织未删除项目不足 20 条而未验证。
- 代表性规模 PostgreSQL 查询计划与性能基准按用户选择暂缓；不据小样本推断生产性能，不新增索引或 Migration。
- **结项**：G8-08-D 结项，G8-08 总阶段关闭。未验证项与后续授权边界见第 13 节及《G8-08-D 验收报告与 G8-08 阶段关闭记录》。


## 13. 实施与验收结项补充（2026-12-21）

### 13.1 实施提交与当前基线

- Repository / Service：`b3b154153a5f97a972335c3c4923a86833b87c5e`
- API Route：`c521640d067a113435d6e3f46f17390f67f4e561`
- 分页集成测试：`e853f937be2c9c5a05d37486f38ac6c1d166eee3`
- Ruff 格式修复：`f607bbf50eb248e2875c6ada3164e7a5267962b2`
- 最终验收分支：`refactor/v2.0.0-architecture`
- 最终验收 HEAD：`f607bbf50eb248e2875c6ada3164e7a5267962b2`

### 13.2 本机自动化门禁

- `ruff format --check app/projects/service.py app/api/projects.py tests/test_projects_files.py`：通过，3 files already formatted。
- `ruff check app/projects/service.py app/api/projects.py tests/test_projects_files.py`：通过。
- `mypy app`：通过，69 source files。
- `alembic upgrade head`：通过，迁移至 `0020_test_case_module_inheritance`。
- `alembic check`：通过，No new upgrade operations detected。
- `pytest tests/test_projects_files.py -v`：4 passed（2.63s），包含新增的分页契约测试。
- GitHub Backend CI run #2039：通过。

### 13.3 浏览器验收与数据限制

用户确认真实浏览器验收使用 E2E 环境数据。默认列表、归档/软删除生命周期可验证场景、组织隔离均通过。当前 E2E 数据统计为 6 个组织、每个组织 1 个未软删除项目，均为 active；没有 archived 或 deleted 项目。因此浏览器跨页、归档记录展示和软删除记录隐藏/恢复等场景在本轮浏览器数据中不具备完整样本。用户报告其余可执行浏览器验收通过；跨页浏览器验证明确记录为“数据不足，未验证”，不记为通过。自动化测试已覆盖分页、归档、软删除、恢复、租户隔离、越界页和参数边界。

### 13.4 SQL 性能与索引结论

用户选择不在 Test DB 构造临时性能基准数据。当前 E2E 样本规模不具代表性，因此本轮未执行代表性规模的 page 1 / 中间页 / 末页 / COUNT 的 `EXPLAIN (ANALYZE, BUFFERS)` 对比。结论仅限于代码路径已采用 SQL LIMIT/OFFSET 与独立 COUNT，且相关自动化测试通过；不声称已经量化证明生产规模性能提升。没有新增索引、Migration 或数据库结构变更。

### 13.5 D 阶段结论

D-01、D-02 已完成；D-03 的功能验收完成，性能基准因数据规模不足并经用户选择暂缓。G8-08-D 按当前冻结范围结项，保留上述未验证项作为明确限制。未来如需验证生产规模查询性能，应在独立、经授权的代表性基准环境中开展，不属于本次结项的隐含工作。
