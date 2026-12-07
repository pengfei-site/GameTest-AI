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


## Migrator / Owner 角色执行规范（待实施）

> 状态：规范设计已形成；`alembic/env.py` 尚未实现受控 `SET ROLE`，当前数据库也尚未完成角色初始化。

### 1. 身份边界

- Alembic 使用环境专属 Migrator 登录，不使用 Runtime 或 Admin 凭据。
- 每个数据库的 Owner 为 NOLOGIN；Migrator 仅通过显式成员关系获得 `SET ROLE Owner` 能力，成员关系不自动继承 Owner 权限。
- Migration 创建的表、索引、约束、Trigger Function 等对象必须由对应 Owner 持有。
- Runtime 不得访问或修改 `alembic_version`；版本表归 Owner 所有，迁移连接在切换 Owner 后管理该表。

### 2. 迁移实现要求

后续修改 `backend/alembic/env.py` 前必须分别验证 async online、offline SQL 生成、transactional DDL 与失败回滚路径。`SET ROLE` 必须在 migration DDL 执行前、同一数据库连接和事务上下文中生效；连接结束或迁移完成后恢复角色上下文。不得在 API lifespan 自动执行 `alembic upgrade head`。

迁移需覆盖初始数据 DML：现有 Migration 除 DDL 外还包含 RBAC 等初始化/调整数据的 INSERT / UPDATE / DELETE，因此 Owner 权限不能只按 DDL 设计。Migration 中创建的 Trigger Function 必须在 Owner 身份下创建，避免函数 Owner 留在 Migrator。

### 3. 验收要求

- `session_user` 始终是 Migrator；`SET ROLE` 后 `current_user` 为 Owner；`RESET ROLE` 后恢复 Migrator。
- Migrator 未切换角色时不能在业务 Schema 创建对象；切换后可以执行 Migration 所需 DDL 和初始化 DML。
- Runtime 不能读取或写入 `alembic_version`，不能执行 DDL。
- Migration 失败时事务回滚行为符合 PostgreSQL / Alembic 当前事务模式；不得留下半迁移状态。
- 从空 PostgreSQL 执行 `alembic upgrade head`、重复 upgrade no-op、revision 状态与对象 Owner 检查均通过。

### 4. 当前 E2E 基线

现有 Docker E2E 数据库 revision 为 `0016_auth_refresh_sessions`。迁移前必须备份并验证备份，停止 E2E 写入客户端，先迁移 Database / Schema / 表 / 函数 Owner，再调整 ACL。不得重写已应用的 0001–0016 Migration；权限隔离应采用独立运维 SQL 或后续明确的部署迁移策略，并保留回滚路径。
