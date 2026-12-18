# V2.0 Alembic Migration 使用规范

- Alembic 是数据库 Schema 的唯一变更来源。
- 新数据库从空 PostgreSQL 初始化；不迁移旧 SQLite 数据。
- 迁移由独立命令或部署 Job 执行，API 启动时不自动 upgrade。
- 创建 revision 后必须人工审查表、列、复合 FK、CHECK、部分索引、server_default 和删除策略。
- 共享环境已应用的 migration 不随意改写；修正通过新 revision。
- migration 不调用 AI Provider、外部 API 或旧 SQLite 数据。
- CI 使用 PostgreSQL 16，从空数据库执行 `alembic upgrade head`；后续可增加重复 upgrade no-op 和 autogenerate drift 检查。
- 生产回滚优先采用向前修复；downgrade 主要用于开发和测试。
- 后端 Python 依赖由 `backend/uv.lock` 锁定；通过 `uv sync --locked --all-extras` 安装。

当前仅包含空 foundation revision，不包含业务表 migration。


## Migrator / Owner 角色执行规范（已实现）

> 状态：`alembic/env.py` 已支持可选 `DATABASE_MIGRATION_ROLE`；设置后在迁移连接上执行 `SET ROLE`，迁移完成/失败清理时执行 `RESET ROLE`。PostgreSQL 16.16 CI 已通过真实 bootstrap rename、Migrator 登录 + Owner 切换的 Alembic no-op migration 冒烟测试（[run 47785174751](https://github.com/pengfei-site/GameTest-AI/actions/runs/47785174751)）。离线 SQL 输出路径仍需独立验证。

### 1. 身份边界

- Alembic 使用环境专属 Migrator 登录，不使用 Runtime 或 Admin 凭据。
- 每个数据库的 Owner 为 NOLOGIN；Migrator 仅通过显式成员关系获得 `SET ROLE Owner` 能力，成员关系不自动继承 Owner 权限。
- Migration 创建的表、索引、约束、Trigger Function 等对象必须由对应 Owner 持有。
- Runtime 不得访问或修改 `alembic_version`；版本表归 Owner 所有，迁移连接在切换 Owner 后管理该表。

### 2. 迁移实现要求

现有实现通过 `DATABASE_MIGRATION_ROLE` 配置 Owner 角色名（例如 E2E 的 `gametest_e2e_owner`），角色名由 Settings 限制为安全的 PostgreSQL 标识符。Online 模式先执行并提交 `SET ROLE`，再由 Alembic 管理迁移事务，结束后 `RESET ROLE`；失败时先回滚未完成事务再清理角色上下文。Offline 模式会将 `SET ROLE` 写入生成的 SQL，但仍需独立验证生成结果。不得在 API lifespan 自动执行 `alembic upgrade head`。

迁移需覆盖初始数据 DML：现有 Migration 除 DDL 外还包含 RBAC 等初始化/调整数据的 INSERT / UPDATE / DELETE，因此 Owner 权限不能只按 DDL 设计。Migration 中创建的 Trigger Function 必须在 Owner 身份下创建，避免函数 Owner 留在 Migrator。

### 3. 验收要求

- `session_user` 始终是 Migrator；`SET ROLE` 后 `current_user` 为 Owner；`RESET ROLE` 后恢复 Migrator。
- Migrator 未切换角色时不能在业务 Schema 创建对象；切换后可以执行 Migration 所需 DDL 和初始化 DML。
- Runtime 不能读取或写入 `alembic_version`，不能执行 DDL。
- Migration 失败时事务回滚行为符合 PostgreSQL / Alembic 当前事务模式；不得留下半迁移状态。
- 从空 PostgreSQL 执行 `alembic upgrade head`、重复 upgrade no-op、revision 状态与对象 Owner 检查均通过。

### 4. 当前 E2E 基线

现有 Docker E2E 数据库 revision 为 `0016_auth_refresh_sessions`。迁移前必须备份并验证备份，停止 E2E 写入客户端，先迁移 Database / Schema / 表 / 函数 Owner，再调整 ACL。E2E Bootstrap Superuser 不能被降权，目标是将原角色改名为 `postgres` 并在替代 Runtime 验收后设置 NOLOGIN，再创建新的 `gametest_e2e` Runtime。不得重写已应用的 0001–0016 Migration；权限隔离采用独立运维 SQL，并保留回滚路径。
