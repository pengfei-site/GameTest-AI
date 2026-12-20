# PR-08 Slice 08 / G8-08-C 项目级工作台建设记录

- 仓库：`pengfei-site/GameTest-AI`；分支：`refactor/v2.0.0-architecture`
- 状态：**C-00 完成；C-01 后端 Schema / 聚合 API 已正式关闭；C-02～C-05 待推进**
- 设计契约：[G8-08-A](PR-08-Slice-08-G8-08-A-工作台基础设计与数据契约.md)
- 实施计划：[G8-08-C](PR-08-Slice-08-G8-08-C-项目级工作台实施计划.md)
- 上位规范：[V2.0 总计划](../V2.0%20实际建设总计划与交付管理规范.md)

## 0. 阶段控制台

- C-00 冻结的 API、权限、统计口径和路由契约继续有效。
- C-01 只交付后端 Schema / 只读聚合 API；不包含 C-02 的完整数据、安全、性能验收，也不包含前端工作台。
- 用户明确授权 C-01 实施；未创建新分支，直接在 `refactor/v2.0.0-architecture` 实施。
- 未修改数据库结构、Migration、Prompt、AI Provider、Worker、任务状态机、SSE 协议或既有业务写 API。
- 未创建 AI 任务、未调用 AI Provider。

## 1. C-01 实施范围

- 新增 `backend/app/workbench/__init__.py`、`schemas.py`、`service.py`。
- 在 `backend/app/api/projects.py` 注册 `GET /api/v1/projects/{project_id}/workbench/summary`。
- 新增 `backend/tests/test_workbench_summary.py`。
- Schema 定义项目、需求、测试点、测试用例、AI 任务和 Envelope 响应结构；状态字典完整，缺失状态补零。
- API 复用项目 `project.read` 授权检查；对 `requirement.read`、`test_point.read`、`test_case.read`、`ai_task.read` 独立检查权限。
- Service 使用只读聚合 SQL 读取真实业务数据；无区域权限返回 `{"available": false}`；项目归档状态允许读取；排除软删除项目。
- 需求最新版本查询限定未删除文档，避免软删除文档影响最新版本统计。
- AI 任务仅聚合项目级 AITask 当前持久化状态；不读取 Attempt、TaskEvent、Outbox，不解析 result_resource，不建立 SSE。

## 2. 代码与自动化证据

- 实施提交：`a6519195f00d5754f55a51ed72bb610365367df3`。
- GitHub Backend CI：Run ID `50640794903`，用户确认最终通过。
- 用户本机执行后端门禁，全部通过：
  - `python -m ruff format --check app tests`
  - `python -m ruff check app tests`
  - `python -m mypy app`：69 source files，no issues found。
  - `python -m pytest tests/test_workbench_summary.py -q`：3 passed。
- OpenAPI 检查：Summary 路径已注册，方法为 GET。FastAPI 顶层 `app.routes` 未扁平列出该路径，但 OpenAPI 路由注册结果为 True；该现象与当前延迟解析 IncludedRouter 行为一致，不构成失败。
- E2E 环境切换成功：数据库 preflight、Alembic migration、runtime ACL / catalog verification、API / Worker 启动和 Worker heartbeat 均通过。环境启动不替代真实 API 权限验收。

## 3. 真实 API 验收证据

- 未携带认证访问 `/api/v1/me` 与 Summary 路径，均返回 HTTP 401，错误码 `UNAUTHENTICATED`。
- 浏览器登录会话恢复 `POST /api/v1/auth/refresh`：HTTP 200。
- 浏览器组织列表 `GET /api/v1/me/organizations`：HTTP 200。
- 组织项目列表 `GET /api/v1/organizations/{organization_id}/projects?page=1&page_size=20`：HTTP 200。
- 真实项目：`测试项目`，Key `TEST-PROJECT-01`，项目 ID `4d2b38be-adf4-401b-b8f5-ea0f356a852f`，状态 `active`。
- 真实 Summary API 成功返回 `{data, meta}` Envelope，包含 `project`、`requirements`、`test_points`、`test_cases`、`ai_tasks`、`generated_at` 和 `meta.request_id`。
- 本次样本数据：需求文档 2 份、待确认问题 6 项、active 测试点 118、active Case 236、AI 任务 succeeded 17 / failed 7。以上是验收时实际返回值，不是固定业务预期值。

## 4. 权限验收边界与遗留项

| 项目 | 结果 | 说明 |
|---|---|---|
| 已认证且有 `project.read` | 已通过 | 真实项目 Summary 返回成功 |
| 未认证访问 | 已通过 | `/api/v1/me` 与 Summary 均返回 401 / UNAUTHENTICATED |
| 无 `project.read` 真实账号 | 暂缓验证 | 当前没有可用的真实无权限账号；不创建额外账号，不把假项目 ID 当作权限验证 |
| 四个业务区域独立权限 | 自动化测试通过；真实账号 / 浏览器暂缓 | 专项测试验证独立权限传递；真实逐区域权限隔离仍未由浏览器账号验证 |

两项真实权限场景明确标记为未验证，不等同于通过。当前环境缺少合适账号，不作为 C-01 关闭阻塞项；后续如获得适用测试账号，可补充验收。

## 5. C-01 关闭结论

**C-01 正式关闭。** 代码实现、GitHub Backend CI、用户本机后端门禁、OpenAPI 注册、未认证拦截、登录会话恢复、组织 / 项目列表读取和真实项目 Summary API 读取均通过。

关闭范围不扩展为 C-02 的统计口径、租户隔离、归档 / 软删除、空数据、N+1 和 SQL 查询计划完整验收；这些仍属于 C-02。

## 6. 下一步唯一入口

进入 **G8-08-C-02：后端数据与安全验收**。先复核真实数据统计口径、组织与项目隔离、区域权限数据不泄露、归档 / 软删除、空数据和查询复杂度；按计划执行真实 PostgreSQL EXPLAIN (ANALYZE, BUFFERS)。不新增索引 Migration，除非实测证明必要并另行取得授权。

## 7. 新会话启动指令

继续项目先读 `docs/implementation/README.md`、V2.0 总计划、G8-08-A 契约、G8-08-C 实施计划与本建设记录；重新核对目标分支 HEAD、工作区和 CI。G8-08-B 已关闭，G8-08-C-01 已关闭；下一步唯一入口为 C-02 后端数据与安全验收。C-01 两项真实权限场景因缺少测试账号暂缓，不能标记为通过。不得创建新分支、擅自合并、改变冻结范围、创建 AI 任务或调用 Provider。