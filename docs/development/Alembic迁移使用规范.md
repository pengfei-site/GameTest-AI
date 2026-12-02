# V2.0 Alembic Migration 使用规范

- Alembic 是数据库 Schema 的唯一变更来源。
- 新数据库从空 PostgreSQL 初始化；不迁移旧 SQLite 数据。
- 迁移由独立命令或部署 Job 执行，API 启动时不自动 upgrade。
- 创建 revision 后必须人工审查表、列、复合 FK、CHECK、部分索引、server_default 和删除策略。
- 共享环境已应用的 migration 不随意改写；修正通过新 revision。
- migration 不调用 AI Provider、外部 API 或旧 SQLite 数据。
- CI 应从空 PostgreSQL 执行 `alembic upgrade head`，并验证重复 upgrade 为 no-op。
- 生产回滚优先采用向前修复；downgrade 主要用于开发和测试。

当前仅包含空 foundation revision，尚无业务表 migration；执行结果待 CI 实际运行后补充。
