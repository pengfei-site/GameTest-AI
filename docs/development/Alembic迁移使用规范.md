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
