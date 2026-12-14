# AITask 快照不可变性与 Runtime 列级权限收紧实施记录

> 实施切片：AITask Snapshot Immutability / Runtime Column-Level ACL  
> 分支：`refactor/v2.0.0-architecture`  
> 目标迁移：`0019_ai_task_snapshot_immutable`  
> 状态：代码与脚本已提交；Backend CI、E2E Role Isolation、Staging Compose Validation 均通过；真实目标环境执行待安排。

## 1. 目标与边界

本切片修复数据库 ACL 审查报告确认的单一缺口：Runtime 对 `ai_tasks` 的整表 UPDATE 权限覆盖了 `execution_snapshot`，导致任务快照只能依赖应用层约定保持不变。

本切片不重构 AITask，不改变 Worker 的任务状态机，不修改 API 契约，不调整业务快照结构，也不连接或修改任何真实 Dev / E2E / Staging 数据库。为满足不可变约束，测试用例生成服务已将来源 Snapshot ID 预分配，并在 AITask INSERT 前一次性组装完整执行快照和 progress_total；这是内部写入顺序调整，不改变外部业务流程。

## 2. 实施内容

### 2.1 数据库迁移

新增：

- `backend/alembic/versions/0019_ai_task_snapshot_immutable.py`

迁移父版本为 `0018_question_clarify_rev`。

迁移创建：

- 函数 `reject_ai_task_execution_snapshot_mutation()`
- 触发器 `trg_ai_tasks_execution_snapshot_immutable`

当 UPDATE 导致 `execution_snapshot` 内容发生变化时，触发器以 SQLSTATE `55000` 拒绝写入。创建任务时的 INSERT 不受影响；更新任务其他运行字段不触发该保护。

### 2.2 Runtime 列级 UPDATE 白名单

Dev、E2E、Staging 三套 ACL 均撤销 `ai_tasks` 的整表 UPDATE，改为仅授予以下列级 UPDATE：

- `status`
- `progress_current`
- `progress_total`
- `started_at`
- `finished_at`
- `cancel_requested_at`
- `error_code`
- `error_message`

Runtime 仍保留 `ai_tasks` 的 SELECT / INSERT，以支持查询任务和创建带初始快照的任务。

任务身份、组织/项目归属、业务对象引用、模型配置引用、Prompt 版本引用、幂等键、创建信息及 `execution_snapshot` 不在 UPDATE 白名单内。

### 2.3 权限与目录验证

更新文件：

- `backend/scripts/postgres/dev/05_apply_runtime_acl.sql`
- `backend/scripts/postgres/dev/06_verify_catalog.sql`
- `backend/scripts/postgres/e2e/04_apply_runtime_acl.sql`
- `backend/scripts/postgres/e2e/05_verify_catalog.sql`
- `backend/scripts/postgres/e2e/verify_runtime_login.sql`
- `backend/scripts/postgres/staging/04_apply_runtime_acl.sql`
- `backend/scripts/postgres/staging/05_verify_catalog.sql`
- `backend/scripts/postgres/staging/verify_runtime_login.sql`

验证脚本检查：

1. Runtime 不具有 `ai_tasks` 整表 UPDATE。
2. 八个白名单字段均具有列级 UPDATE。
3. 其他 `ai_tasks` 字段没有列级 UPDATE。
4. `execution_snapshot` 明确不可 UPDATE。
5. 不可变触发器存在且启用。
6. E2E / Staging 业务 Trigger 与 Function 库存基线已分别调整为 14 个启用业务触发器、12 个 public 函数。
7. Dev ACL 迁移门禁从旧 revision 0016 更新到 `0019_ai_task_snapshot_immutable`。

Runtime 登录验证脚本使用无匹配行的 UPDATE 语句检查 PostgreSQL 权限解析：允许的运行字段 UPDATE 应通过权限检查；对 `execution_snapshot` 的 UPDATE 应因权限不足而失败。该检查不修改业务数据。

### 2.4 生成链路与测试适配

- `backend/app/test_cases/service.py` 在任务 INSERT 前预分配来源 Snapshot UUID，并将每个快照的 ID、来源测试点 ID、精确来源版本 ID、point_key 和内容哈希一次性写入 AITask.execution_snapshot。
- `progress_total` 在 AITask INSERT 时写入，不再通过后续 UPDATE 补写。
- `backend/app/test_cases/repository.py` 接收预分配 Snapshot ID，确保数据库快照记录 ID 与任务快照中的 ID 一致。
- Worker Runtime 路由测试改为创建任务前生成 task_id，并在初始快照中写入，不再创建后修改快照。

### 2.5 自动化测试

更新：

- `backend/tests/test_ai_tasks.py`

新增数据库集成断言：任务创建后，绕过 AITaskService 直接 UPDATE `execution_snapshot` 应由数据库触发器拒绝；事务回滚后重新读取，快照内容仍与创建时一致。

该测试依赖测试数据库已应用 Alembic revision 0019。

## 3. 关键设计说明

- **为什么同时使用列级 ACL 和触发器？** ACL 限制 Runtime 凭据的正常写权限；触发器为更高权限的应用数据库会话提供纵深保护。数据库 Owner / DBA 仍属于受控管理边界。
- **为什么允许 Runtime 更新状态字段？** Worker 需要推进任务状态、进度、时间和错误信息；这些字段不是任务输入快照。
- **为什么不冻结 Provider 明文凭据？** 快照只保存安全配置引用与执行参数；密钥仍由 SecretStore 按执行时安全策略读取。
- **为什么不修改 Worker 代码？** 已审查的任务服务与 Worker 更新字段落在上述白名单内；本切片通过数据库权限约束既有写路径。

## 4. 验收状态

| 验收项 | 状态 | 证据 |
|---|---|---|
| 新增 0019 快照不可变触发器迁移 | 已提交 | Alembic migration |
| Dev Runtime 列级 UPDATE 白名单 | 已提交 | Dev ACL apply / verify |
| E2E Runtime 列级 UPDATE 白名单 | 已提交 | E2E ACL apply / verify / fresh-login probe |
| Staging Runtime 列级 UPDATE 白名单 | 已提交 | Staging ACL apply / verify / fresh-login probe |
| 快照原地 UPDATE 数据库集成测试 | CI 通过 | `backend/tests/test_ai_tasks.py`：任务创建后直接 UPDATE 快照被触发器拒绝，回滚后内容不变 |
| 迁移升级与降级实测 | CI 通过 | [Backend CI Run 49199053715](https://github.com/pengfei-site/GameTest-AI/actions/runs/49199053715)，真实 PostgreSQL 覆盖 0019 upgrade、触发器拒绝写入及 downgrade 清理 |
| E2E PostgreSQL Role Isolation CI | 通过 | [Run 49197968095](https://github.com/pengfei-site/GameTest-AI/actions/runs/49197968095)，对象所有权、Runtime ACL、fresh login 和回滚演练通过 |
| Staging PostgreSQL 角色 / ACL CI 演练 | 通过 | [Run 49199047390](https://github.com/pengfei-site/GameTest-AI/actions/runs/49199047390)，迁移、Runtime ACL、备份和隔离恢复通过 |
| 后端 Unit / API 测试 | 通过 | [Backend CI Run 49199053715](https://github.com/pengfei-site/GameTest-AI/actions/runs/49199053715)：199 passed、2 skipped；Worker 路由与 Docker Worker 恢复 E2E 通过 |

## 5. 执行与安全约束

本轮没有执行任何真实环境数据库迁移、ACL 写脚本、角色变更或真实业务 UPDATE。CI 在一次性 PostgreSQL 容器中执行迁移、角色和 ACL 演练。

在目标环境执行前，必须：

1. 确认备份与恢复证据符合对应环境手册要求。
2. 确认迁移前置版本与当前 Alembic head 一致。
3. 先在隔离 E2E 数据库执行迁移，再应用 E2E Runtime ACL。
4. 使用新鲜 Runtime TCP 登录执行 `verify_runtime_login.sql`。
5. 运行 AITask 数据库集成测试及完整 Worker 任务流回归。
6. E2E 通过后，再按 Dev / Staging 各自的运维 Gate 安排执行；不得把 CI 成功等同于目标数据库已更新。

若列级权限导致 Worker 运行路径出现未授权字段更新，应先定位具体 UPDATE 语句和字段，不得直接恢复整表 UPDATE。

## 6. 后续步骤

1. Backend CI、E2E Role Isolation 和 Staging Compose Validation 已全部通过。
2. 真实 Dev / Staging 目标数据库仍未执行迁移和 ACL；必须按各自运维 Gate、备份和审批流程另行执行。
3. 目标环境执行后，使用对应 Runtime 新鲜连接运行验证脚本，并补充实际数据库验收证据。
