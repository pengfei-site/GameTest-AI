# V2.0 数据库连接与 Session 规范

- 数据库使用 PostgreSQL 16+，应用统一采用 SQLAlchemy 2 AsyncEngine / AsyncSession。
- Engine 在应用 lifespan 创建，在 lifespan 退出时 dispose。
- 每个 HTTP 请求或 Worker 任务使用独立 AsyncSession；禁止跨请求、跨任务或跨进程共享 Session。
- FastAPI 的 `get_session` dependency 负责创建和关闭 Session；请求执行期间抛出异常时显式 rollback。
- Session dependency 不自动 commit。Application Service / Unit of Work 拥有事务边界；Repository 只执行 scoped 查询和持久化操作，不调用 commit。
- Provider HTTP 请求、对象存储操作、Broker publish 不应持有数据库长事务。
- Celery Prefork 场景下，连接池必须在子进程初始化，禁止父进程创建的 DB connection pool 跨进程复用。
- PostgreSQL 集成测试应使用专用测试数据库；不得指向生产环境。

当前代码提供 Engine / session factory、请求级 Session dependency 和异常回滚；更完整的 Unit of Work 将在首个业务事务 PR 中实现。
