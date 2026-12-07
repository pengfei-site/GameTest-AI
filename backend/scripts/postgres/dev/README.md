# PostgreSQL Dev database provisioning

本目录用于在现有本地 Docker PostgreSQL 16 实例中建立 Dev 数据库 `gametest_ai`，不负责创建或修改 E2E / Test 数据库。

> **当前状态：脚本仅完成编写和静态审查，尚未在任何数据库执行。** 创建角色、数据库、设置密码、调整 ACL、执行 Alembic 均属于数据库写操作；必须先完成备份 / 恢复证据核查并取得明确执行授权。

## 1. 固定目标

| 项目 | 值 |
|---|---|
| PostgreSQL 容器 | `gametest-ai-local-e2e-postgres-1` |
| PostgreSQL | 16.x |
| 宿主机端口 | `127.0.0.1:55432` |
| 维护数据库 | `postgres` |
| Dev 数据库 | `gametest_ai` |
| Owner | `gametest_dev_owner`（NOLOGIN） |
| Migrator | `gametest_dev_migrator`（LOGIN / NOINHERIT） |
| Runtime | `gametest_dev`（LOGIN / NOINHERIT） |

不要创建第二个 PostgreSQL 容器，不要创建 `gametest_ai_dev`。本流程不连接、不修改 `gametest_ai_e2e` 的对象或数据；不删除、不重建、不清理 Docker named volume。

## 2. 脚本清单与执行顺序

| 顺序 | 文件 | 连接数据库 | 用途 | 写操作 |
|---:|---|---|---|---|
| 1 | `01_preflight.sql` | postgres | 只读检查管理员、E2E owner、目标名称和角色冲突 | 否 |
| 2 | `02_create_roles.sql` | postgres | 创建三个 Dev 角色及 Migrator → Owner 的 SET ROLE 成员关系 | 是 |
| 3 | `03_create_database.sql` | postgres | 创建 `gametest_ai`，Owner 指定为 dev_owner | 是 |
| 4 | `04_configure_owner_defaults.sql` | gametest_ai | 配置 DB / Schema ACL、Owner 和函数默认权限 | 是 |
| 5 | Alembic upgrade | gametest_ai | 以 Migrator 登录并显式 SET ROLE Owner，创建 schema objects | 是 |
| 6 | `05_apply_runtime_acl.sql` | gametest_ai | 应用 33 张业务表逐表 ACL，收紧函数 PUBLIC EXECUTE | 是 |
| 7 | `06_verify_catalog.sql` | gametest_ai | 检查角色、Owner、表 ACL、函数、Trigger、FK 和 Alembic revision | 否 |

所有 SQL 文件均使用 `psql -X -v ON_ERROR_STOP=1`；任何断言失败都应停止，不得跳过错误继续执行。脚本不设置密码，也不在仓库中保存密码。

## 3. 执行前只读检查

从仓库根目录 PowerShell 执行。容器名须与本机实际容器一致：

```powershell
$container = "gametest-ai-local-e2e-postgres-1"
Get-Content .\backend\scripts\postgres\dev\01_preflight.sql |
  docker exec -i $container psql -X -w -v ON_ERROR_STOP=1 -U gametest_admin -d postgres
if ($LASTEXITCODE -ne 0) { throw "Dev preflight failed; stop." }
```

Preflight 必须报告 `DEV_PREFLIGHT_PASS`。若数据库或角色已存在、E2E owner 不匹配、管理员身份不正确，立即停止并人工盘点；不得将脚本改成覆盖或清理模式。

## 4. 角色和密码准备

角色创建脚本只创建 LOGIN 属性，不写入密码。角色创建完成后，打开交互式 psql 会话：

```powershell
docker exec -it gametest-ai-local-e2e-postgres-1 psql -X -U gametest_admin -d postgres
```

在 psql 提示符中分别执行：

```sql
\\password gametest_dev_migrator
\\password gametest_dev
\\q
```

密码只通过 psql 的交互提示设置，不得放入命令行参数、SQL 文件、聊天记录或 Git。Owner 必须保持 NOLOGIN。设置密码是数据库写操作，应与角色创建阶段一并获得授权。

## 5. 写操作执行命令（仅在单独授权后使用）

先确认已完成可恢复备份，并确认恢复证据有效。以下命令是执行手册，不代表本次已获准或已执行。

```powershell
$container = "gametest-ai-local-e2e-postgres-1"
$dir = ".\backend\scripts\postgres\dev"

Get-Content "$dir\02_create_roles.sql" |
  docker exec -i $container psql -X -w -v ON_ERROR_STOP=1 -U gametest_admin -d postgres
if ($LASTEXITCODE -ne 0) { throw "Role creation failed; stop." }

Get-Content "$dir\03_create_database.sql" |
  docker exec -i $container psql -X -w -v ON_ERROR_STOP=1 -U gametest_admin -d postgres
if ($LASTEXITCODE -ne 0) { throw "Database creation failed; stop." }

Get-Content "$dir\04_configure_owner_defaults.sql" |
  docker exec -i $container psql -X -w -v ON_ERROR_STOP=1 -U gametest_admin -d gametest_ai
if ($LASTEXITCODE -ne 0) { throw "Owner defaults failed; stop." }
```

随后使用 Windows 宿主机连接地址 `127.0.0.1:55432/gametest_ai`，以 `gametest_dev_migrator` 执行 Alembic，并设置：

- `DATABASE_URL=postgresql+asyncpg://gametest_dev_migrator:<secret>@127.0.0.1:55432/gametest_ai`
- `DATABASE_MIGRATION_ROLE=gametest_dev_owner`

迁移结束后确认 Alembic 进程正常退出，再以管理员执行：

```powershell
Get-Content "$dir\05_apply_runtime_acl.sql" |
  docker exec -i $container psql -X -w -v ON_ERROR_STOP=1 -U gametest_admin -d gametest_ai
if ($LASTEXITCODE -ne 0) { throw "Runtime ACL failed; stop." }

Get-Content "$dir\06_verify_catalog.sql" |
  docker exec -i $container psql -X -w -v ON_ERROR_STOP=1 -U gametest_admin -d gametest_ai
if ($LASTEXITCODE -ne 0) { throw "Catalog verification failed; stop." }
```

最后必须分别使用新鲜 TCP 连接验证 Runtime 与 Migrator；不能把管理员 socket 会话或超级用户权限测试当作 Runtime 验收。

## 6. 安全边界和回滚原则

- 不执行 `docker compose down -v`、`docker volume prune`、`docker volume rm` 或删除 PostgreSQL 数据目录。
- 不执行 `DROP DATABASE`、`DROP ROLE`、E2E bootstrap、E2E ACL 或 E2E restore 脚本。
- 若某一步失败，保留现场和错误输出，停止后续步骤；不得自动 DROP / 重建对象。
- 如果迁移已开始，不通过删除 Dev 数据库“回滚”；先评估数据库备份恢复方案及迁移状态。
- `gametest_admin` 是超级用户。ACL 验收 SQL 只能验证目录中的显式 ACL；Runtime 最终权限必须用非超级用户的新鲜 TCP 会话实测。
- Dev / Test / E2E 共享 PostgreSQL 实例和 named volume，逻辑隔离不等于独立集群的资源隔离。
