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


## PostgreSQL 登录角色与运行时权限边界

> 状态：E2E PostgreSQL 16.16 的 Owner/Migrator、数据库/对象所有权及首轮 Runtime ACL 已在本地部分实施；bootstrap 角色替换尚待本地执行。替换身份的前向/回滚、真实 bootstrap gametest_e2e → postgres 改名、Alembic SET ROLE 和 Runtime 独立登录冒烟测试已通过 PostgreSQL 16.16 CI（[run 47785174751](https://github.com/pengfei-site/GameTest-AI/actions/runs/47785174751)）。

### 1. 角色职责

- **Owner（NOLOGIN）**：每个数据库独立的对象所有者，负责 Schema、表、函数及迁移对象的所有权；禁止直接登录。
- **Migrator（LOGIN）**：只用于 Alembic / 部署迁移。通过显式成员关系 `SET ROLE <环境>_owner` 获得 DDL 能力；成员关系关闭自动 INHERIT，允许 SET ROLE。
- **Runtime（LOGIN）**：API 与 Worker 共用该环境身份，只获得业务 SQL 实际需要的最小权限；不得拥有对象，不得创建 Schema / 表 / 函数、数据库或角色。
- **Admin**：独立集群管理身份，用于角色、数据库和授权管理；不得作为 API、Worker 或 Alembic 常规连接身份。

角色按 Dev / Test / E2E 分开：`gametest_dev_owner` / `gametest_dev_migrator` / `gametest_dev`、`gametest_test_owner` / `gametest_test_migrator` / `gametest_test`、`gametest_e2e_owner` / `gametest_e2e_migrator` / `gametest_e2e`。API 与 Worker 在同一环境共用 Runtime 角色。E2E 原始 `gametest_e2e` 是受 PostgreSQL 保护的 Bootstrap Superuser，不能移除其 SUPERUSER 属性；批准方案是将原角色改名为 `postgres` 并在替代 Runtime 验收后设置 NOLOGIN，再创建新的非超级用户 `gametest_e2e` 承担 Runtime。

### 2. Runtime 表权限矩阵

权限缩写：R=SELECT、C=INSERT、U=UPDATE、D=DELETE。未列出的权限均不授予 Runtime。

| 表 | Runtime | 表 | Runtime |
|---|---|---|---|
| users | R | user_sessions | R/C/U |
| organizations | R/C | memberships | R/C |
| roles | R | permissions | R |
| role_permissions | R | projects | R/C/U |
| requirement_documents | R/C | requirement_document_versions | R/C |
| requirement_analyses | R/C/U | requirement_questions | R/C |
| question_resolution_events | R/C | ai_provider_catalog | R |
| ai_provider_configs | R/C/U | ai_model_configs | R/C/U |
| prompt_templates | R/C/U | prompt_versions | R/C |
| ai_tasks | R/C/U | ai_task_attempts | R/C/U |
| ai_task_events | R/C | outbox_events | R/C/U |
| idempotency_records | R/C/D | ai_worker_heartbeats | R/C/U |
| stored_files | R/C/U | test_point_generation_batches | R/C/U |
| test_points | R/C/U | test_point_versions | R/C |
| test_case_generation_batches | R/C/U | test_point_snapshots | R/C |
| test_case_generation_items | R/C/U | test_cases | R/C/U |
| test_case_versions | R/C | | |

以上为基于当前服务层与 Worker 写路径审计形成的 E2E Runtime 权限目标，不代表已在数据库授予。`alembic_version` 不授予 Runtime。`stored_files` 的物理清理、CLI `create-user`、凭据轮换等维护操作不应扩大日常 Runtime 权限，应使用单独受控维护入口/身份。

### 3. ACL 边界

- Runtime 只需要目标数据库 CONNECT、`public` Schema USAGE；无 Schema CREATE、TEMPORARY、TRUNCATE、REFERENCES、TRIGGER 或 DDL 权限。
- Runtime 不拥有任何数据库对象；`alembic_version` 仅由 Owner / Migrator 管理。
- Append-only 表仅授予 R/C；不可变性 Trigger 继续作为数据库保护层，但不能替代 ACL。
- 当前 11 个 Trigger Function 均为 `SECURITY DEFINER=false`。目标是撤销 PUBLIC EXECUTE，Runtime 不获得函数直接 EXECUTE；Trigger 触发执行不应被误认为需要 Runtime 直接调用函数。
- 每个 Owner 的默认权限应撤销新建函数对 PUBLIC 的默认 EXECUTE，并撤销 PUBLIC 对新表/序列的默认权限。新增业务表仍需显式更新 Runtime 权限矩阵。

### 4. 连接配置约束

API / Worker 的 `DATABASE_URL` 使用 Runtime 登录身份；Alembic 使用 Migrator 登录身份，并通过可选配置 `DATABASE_MIGRATION_ROLE` 在同一连接上执行 `SET ROLE` 到 Owner，迁移结束后 `RESET ROLE`。本地 E2E 设置 `DATABASE_MIGRATION_ROLE=gametest_e2e_owner`；常规开发环境不设置该项时保持原连接行为。Admin 凭据不得进入 API / Worker / 普通开发运行环境。连接池按进程生命周期创建和释放，保持本文既有 Session / Unit of Work 事务边界规范。

### 5. E2E 当前审计事实

Docker E2E 数据库 `gametest_ai_e2e` 的原始基线为 34 张普通表（33 张业务表 + `alembic_version`）、revision `0016_auth_refresh_sessions`、11 个函数；原始 `gametest_e2e` 是 Bootstrap SUPERUSER。当前本地已将数据库、public Schema、34 张表和 11 个函数转给 `gametest_e2e_owner`，并已应用首轮 ACL（PUBLIC 数据库/Schema/表/函数权限撤销，33 表 Runtime 矩阵授予旧 Bootstrap 对应的角色 OID）。由于角色改名尚未本地执行，当前 `gametest_e2e` 名称仍指向旧 Bootstrap SUPERUSER；后续将其改名为 `postgres`，创建新 Runtime `gametest_e2e` 并重新应用 ACL。
