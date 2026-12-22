# AI 配置中心 JA-05-B 数据库快照不可变保护结项记录

**记录日期：** 2026-12-23  
**目标分支：** `refactor/v2.0.0-architecture`  
**PR：** [#37 — test(JA-05): enforce immutable AI task execution snapshots](https://github.com/pengfei-site/GameTest-AI/pull/37)  
**Merge Commit：** `59ee88d9e59087ccdda587c893da2d41941ed0ab`  
**结论：** JA-05-B 自动化验收通过；JA-05-A 真实历史数据核查暂缓，JA-05 整体仍为部分通过。

## 1. 交付范围

本切片为 `ai_tasks.execution_snapshot` 增加数据库层字段不可变保护，防止普通运行时更新路径在任务创建后改变执行快照。保护只针对该字段值变化，不阻断 Worker 对任务其他状态字段的正常维护。

## 2. 数据库行为

- Migration：`backend/alembic/versions/0023_ai_task_execution_snapshot_immutable.py`。
- Trigger 仅针对 `UPDATE OF execution_snapshot`；当 `OLD.execution_snapshot IS DISTINCT FROM NEW.execution_snapshot` 时拒绝，SQLSTATE `55000`。
- INSERT 时允许写入初始快照。
- 将快照更新为相同值的 no-op UPDATE 允许。
- Worker 对 status、progress、时间戳、错误信息等其他字段的正常更新允许。
- 不禁止整个 `ai_tasks` 表 UPDATE，也不改变 Prompt Version 原有不可变 Trigger。

## 3. 自动化证据

PostgreSQL 自动化覆盖：

- ORM 更新不同快照值被拒绝。
- SQLAlchemy Core 更新不同快照值被拒绝。
- 拒绝时 SQLSTATE 为 `55000`，事务可回滚。
- 相同快照值 no-op UPDATE 允许。
- Worker 更新状态 / 进度 / 时间 / 错误等其他字段成功。
- E2E SQL 验证 Runtime 身份与表 Owner 的普通 UPDATE 均被 Trigger 阻止。
- Runtime 与 Migration 身份分离；Runtime 非表 Owner / Superuser，且没有 DDL 管理权限。
- Migration 空库升级、DB-14 非空 PostgreSQL migration matrix、Staging Catalog 和 Worker restart recovery 均随 PR CI 验证。

## 4. PR 合并与主线 CI

- PR #37 已使用 Merge Commit 合并。
- Merge Commit：`59ee88d9e59087ccdda587c893da2d41941ed0ab`。
- 合并后主线 HEAD 已核实与 Merge Commit 一致。
- 合并后主线 CI 4/4 全部 `completed / success`：
  - Backend CI（run `51201235725`）
  - PostgreSQL 16.16 E2E Role Isolation Drill（run `51201235541`）
  - Staging Compose Validation（run `51201235211`）
  - Shell Script Line Endings（run `51201235352`）

上述 CI 结果证明 PR #37 Merge Commit 对应的自动化工作流通过；本结项文档同步为 docs-only，不另行运行代码 CI。

## 5. 安全限制

Trigger 可阻止普通 Runtime 及表 Owner 的普通 UPDATE 修改快照，但不能描述为对具备 DDL 管理权限的数据库 Owner / Superuser 的绝对防绕过保证。必须继续严格控制高权限迁移身份；Runtime 不得拥有 DDL 权限、Trigger 管理权限或禁用保护的能力。

本切片没有修改历史任务数据，没有执行真实历史数据查询，没有部署，没有调用真实 Provider，没有启用 AI Review，也没有开启任何配置写入 Gate。

## 6. JA-05-A 暂缓与 JA-05 总体状态

JA-05-A 真实历史数据只读核查仍未执行。此前本地 E2E PostgreSQL 只读权限探查显示当前 `gametest_e2e` 身份具备 INSERT / UPDATE 权限，不符合既定只读核查前置条件。用户已决定账号验收另行安排，因此：

- 不创建新账号、不调整现有权限、不绕过权限边界。
- 在数据库账号、角色权限和只读边界单独验收完成前，不执行历史数据查询。
- 不读取或导出 Secret、密文、凭据引用或完整 Prompt 正文。
- 不把未执行的历史数据核查记为通过。

**最终状态：JA-05-B 自动化验收通过；JA-05-A 暂缓 / 未验证；JA-05 整体部分通过。**

