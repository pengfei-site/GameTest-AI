# G8-04 Staging PostgreSQL Roles、Preflight 与 Runtime ACL 建设记录

## 1. 目标与边界

为 VPS + Docker Compose Staging 建立独立于 Dev / E2E 的 PostgreSQL 身份初始化、只读准入、Migration 身份切换与 Runtime 最小权限验收流程。

本切片只实现脚本、Compose ops jobs、配置模板、文档和 CI disposable PostgreSQL 验收；不连接真实 VPS / Staging，不执行真实数据迁移，不读取用户 Secret，不备份或修改现有持久化卷。

本 PR 是 G8-03 的 stacked follow-up，目标 base 为 `feat/g8-03-https-ingress-trusted-proxy`。

## 2. 固定数据库身份

| Role | 登录 | 用途 |
|---|---|---|
| `gametest_bootstrap` | LOGIN SUPERUSER | 仅供受控 ops preflight / provisioning / ACL 操作 |
| `gametest_staging_owner` | NOLOGIN | 数据库、public schema 和 Migration 对象 Owner |
| `gametest_staging_migrator` | LOGIN NOINHERIT | 唯一 Migration 登录身份；通过 PostgreSQL 16 membership 的 INHERIT FALSE / SET TRUE 切换 Owner |
| `gametest_staging_runtime` | LOGIN NOINHERIT | API / Worker 运行身份；无 role membership |

API / Worker 仅使用 Runtime 密码；Migration 仅使用 Migrator 密码，并设置 `DATABASE_MIGRATION_ROLE=gametest_staging_owner`。Bootstrap 凭据不得进入 API / Worker 环境。

## 3. 新增资产

- `backend/scripts/postgres/staging/00_preflight_cluster.sql`、`00_preflight_target.sql`：只读核验 PostgreSQL 16、Bootstrap SUPERUSER、目标 DB owner、目标角色不存在、public schema owner 和空库条件。
- `preflight-staging-database.sh`：串联两段只读检查；目标数据库 / Bootstrap role 固定为 Staging 名称。
- `01_provision_roles_cluster.sql`、`02_configure_database.sql` 与 `provision-staging-roles.sh`：仅用于首次空库；创建 Owner / Migrator / Runtime，设置 INHERIT FALSE / SET TRUE membership，转移数据库 / schema owner，配置 CONNECT / USAGE 与默认函数权限。
- `04_apply_runtime_acl.sql`：从已验收 E2E 权限矩阵派生 Staging 专用脚本，授权精确 33 张业务表；不授予 Alembic version、Sequence 直接 ACL 或函数 EXECUTE。
- `verify_migrator_set_role.sql`、`verify_runtime_login.sql`、`05_verify_catalog.sql` 与 `apply-staging-runtime-acl.sh`：通过新 TCP 登录验证 Migrator SET ROLE、Runtime least privilege 与目录对象基线。
- `docker-compose.staging.yml`：增加 `ops` profile 下的 `db-preflight`、`db-provision`、`migrate`、`runtime-acl` 一次性任务。
- `.env.staging.example`：用 64 位小写十六进制随机值分别配置 Runtime / Migrator 密码；Compose 构造对应 SQLAlchemy DSN，避免 URL 编码双重维护。
- Staging Compose Validation：在 disposable PostgreSQL 16 容器中实际执行 preflight → role provisioning → Alembic upgrade → Runtime ACL / Migrator / Runtime / catalog verification。

## 4. 安全与失败边界

- 首次 preflight 是只读的；拒绝数据库 owner 不匹配、目标角色已存在、public schema 非空或 PostgreSQL 主版本不是 16 的情况。
- `db-provision` 非幂等；只允许全新空库。失败后保留现场，人工审查；不得 DROP DATABASE、删除角色或卷后重试。
- `01_provision_roles_cluster.sql` 与 `02_configure_database.sql` 各自在自身 PostgreSQL 连接内使用 `BEGIN / COMMIT`，避免单阶段中途失败留下部分 DDL；两阶段跨数据库连接，不构成分布式原子事务。若角色阶段已提交而 schema 配置阶段失败，必须保留现场并人工恢复，不得直接重跑。
- 密码由 psql `\\getenv` 从容器环境读取，不放在 psql 命令行参数中。
- ACL apply 只允许 `gametest_ai_staging` 和 `gametest_bootstrap`，拒绝其它数据库或 Bootstrap 名称。
- Bootstrap 仅在 ops job 中使用；API / Worker 的 `DATABASE_URL` 只构造为 Runtime，Migration URL 只构造为 Migrator。
- 不修改 Dev / E2E 脚本或 `gametest-ai-local-e2e-pgdata` 卷。
- 真实 Staging 写操作仍必须等待备份 / 恢复准入和环境负责人批准。

## 5. 目录验收基线

ACL 验收延续已通过的 PostgreSQL E2E catalog 基线：
- 33 张 ORM 业务表的逐表 SELECT / INSERT / UPDATE / DELETE 精确矩阵。
- Runtime 不得访问 `alembic_version`。
- Migrator 无直接 table / sequence ACL，只有通过 SET ROLE Owner 执行 DDL 的能力。
- 75 个已验证 Foreign Keys。
- 13 个启用业务 Triggers。
- 11 个 public Functions。
- Runtime 不得有 role membership、database CREATE / TEMP、schema CREATE、Sequence 直接 ACL 或函数 EXECUTE。
- PUBLIC 不得保留数据库 / schema / relation / function 执行权限。

## 6. 验证状态

- Staging Compose Validation [#48264612727](https://github.com/pengfei-site/GameTest-AI/actions/runs/48263021061)，代码 HEAD `f08b6eeb57ec6005a1df93f5a56115fc27303bb7`：Success。
- Shell Script Line Endings [ #48264612863](https://github.com/pengfei-site/GameTest-AI/actions/runs/48263021072)：Success。
- CI disposable PostgreSQL 16.16 完整执行 preflight → provisioning → Alembic upgrade（空库升级至 `0016_auth_refresh_sessions`）→ Runtime ACL → Migrator / Runtime fresh TCP 登录 → read-only catalog verifier。
- CI 先故意创建额外用户 Schema、再创建 `public` 函数，分别确认只读 preflight 明确拒绝；清理测试对象后，干净数据库才允许进入 provisioning。
- 日志确认 `STAGING_DATABASE_PREFLIGHT_PASS`、`STAGING_ROLES_CREATED_PASS`、`STAGING_DATABASE_OWNER_CONFIGURED_PASS`、`STAGING_ROLE_PROVISIONING_PASS`、`MIGRATOR_SET_ROLE_PASS`、`RUNTIME_LOGIN_PASS`、`RUNTIME_ACL_CATALOG_PASS`、`STAGING_RUNTIME_ACL_AND_CATALOG_VERIFICATION_PASS` 全部出现。
- Catalog 实测：数据库 / schema Owner 为 `gametest_staging_owner`；Runtime 可 SELECT `users`，不能访问 `alembic_version`，无 DB CREATE / TEMP 和 schema CREATE；34 张 relation（含 Alembic version）、11 个函数、13 个启用业务 Trigger、75 个 validated FK；ACL 矩阵 33 张业务表全部通过。
- 以上是一次性 CI PostgreSQL 16.16 空库验收，不代表真实 VPS / Staging 数据库已初始化或迁移。
- 最新 CI 在 disposable PostgreSQL 16.16 中覆盖角色 provisioning / schema 配置事务边界，并在同一 HEAD 验证 G8-03 IP + Local CA 证书签发与 Web dotfile 拒绝；真实 VPS / Staging 数据库仍未初始化或迁移。
- 未连接真实 Staging、未执行真实 migration、未读取 Secret、未修改 PostgreSQL / 文件 named volumes。

## 7. 后续依赖

1. CI 通过后，再由环境负责人确认真实 Staging 是否为全新空库；若已有对象或数据，必须单独审查，不能运行首次 provisioning。
2. 完成 PostgreSQL 与文件存储备份、隔离恢复演练和独立故障域副本。
3. 取得部署授权后，才执行真实 VPS DB preflight / provisioning / migration / ACL。
4. G8-03 首轮采用 VPS IP + Local CA，不要求域名 / ICP / DNS / ACME；真实 VPS 部署、root.crt 客户端信任安装与公网浏览器验收仍未执行，Slice 03 不得标记完成。
