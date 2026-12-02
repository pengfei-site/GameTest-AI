# V2.0 数据库连接与 Session 规范

- 数据库使用 PostgreSQL 16+，应用统一采用 SQLAlchemy 2 AsyncEngine / AsyncSession。
- Engine 在应用 lifespan 创建，在 lifespan 退出时 dispose。
- 每个 HTTP 请求或 Worker 任务使用独立 AsyncSession；禁止跨请求、跨任务或跨进程共享 Session。
- Session dependency 只负责创建和关闭 Session，不自动 commit。
- Application Service / Unit of Work 拥有事务边界；Repository 只执行 scoped 查询和持久化操作，不调用 commit。
- Provider HTTP 请求、对象存储操作、Broker publish 不应持有数据库长事务。
- Celery Prefork 场景下，连接池必须在子进程初始化，禁止父进程创建的 DB connection pool 跨进程复用。

当前代码提供基础 Engine / session factory；事务边界、Worker 生命周期和 PostgreSQL 集成测试将在对应 PR 中补齐。
