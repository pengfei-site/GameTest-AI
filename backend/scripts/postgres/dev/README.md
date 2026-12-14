# PostgreSQL Dev database provisioning

本目录用于在现有本地 Docker PostgreSQL 16 实例中建立 Dev 数据库 `gametest_ai`，不负责创建或修改 E2E / Test 数据库。

> **数据库初始化状态：已于 2026-12-08 在本机 PostgreSQL 16.16 实际执行并验收通过。** 详见仓库 `docs/implementation/E2E-PostgreSQL-Role-Isolation实施记录.md` 与部署指南。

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
| 6 | `05_apply_runtime_acl.sql` | gametest_ai | 应用业务表逐表 ACL；AITask 仅允许运行状态列级 UPDATE，execution_snapshot 不可修改 | 是 |
| 7 | `06_verify_catalog.sql` | gametest_ai | 检查角色、Owner、表与列级 ACL、快照不可变触发器、函数、Trigger、FK 和 Alembic revision 0019 | 否 |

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

## 7. Dev API / Worker 本机配置接入

环境变量文件的统一命名、Dev / Test / E2E 边界和旧文件迁移规则见 [环境变量文件规范](../../../../docs/deployment/environment-files.md)。本机只保留 `backend/.env.dev` 作为 Dev API / Worker 私有配置；不要再使用通用 `backend/.env` 或旧的 `backend/.env.example`。

Dev API 与 Worker 以 Windows 宿主机进程运行，连接既有 Docker PostgreSQL 的宿主机映射端口 `127.0.0.1:55432`。本方案不修改 `docker-compose.local-e2e.yml`，不复用 E2E 环境文件，不创建第二个 PostgreSQL 容器。

### 7.1 独立私有配置文件

将 `backend/.env.dev.example` 复制为 `backend/.env.dev`，只在本机填写：

- `DATABASE_URL` 使用数据库 `gametest_ai` 和 Runtime 登录角色 `gametest_dev`；密码若含 URL 保留字符，必须 percent-encoding。
- `AUTH_JWT_SECRET` 与 E2E 密钥独立。
- `AI_SECRET_ENCRYPTION_KEY` 使用 Base64 编码的 32 字节随机密钥；API / Worker 必须共享同一稳定密钥。
- `DEV_POSTGRES_MIGRATOR_PASSWORD` 填写既有 `gametest_dev_migrator` 密码，仅供一次性 migration 容器使用。
- 不设置 `DATABASE_MIGRATION_ROLE` 作为 Runtime 配置；API / Worker 永远使用 `gametest_dev`。

根目录 `.env.local-e2e` 保存共享 PostgreSQL 集群的 Admin / Bootstrap / E2E 凭据。Dev 与 E2E 共用 PostgreSQL 容器和既有 named volume，但数据库、Runtime 身份、Migrator、应用密钥及文件目录保持隔离。

### 7.2 统一 Docker Compose 启动

从仓库根目录执行：

```powershell
.\scripts\switch-environment.ps1 -Environment dev
```

切换器会拒绝仍运行的旧宿主机 API / Worker 进程；停止现有 Compose API / Worker；等待 PostgreSQL healthy；执行只读数据库预检、Alembic migration 和 Dev Runtime ACL / catalog 验收；最后启动唯一 API / Worker 并检查 API Ready 与 Worker active heartbeat。

API 固定映射 `127.0.0.1:8000`，容器内连接 PostgreSQL 使用 `postgres:5432`。Dev 文件存储映射到 `backend/var/files`。切换到 E2E 使用相同脚本并指定 `-Environment e2e`。

只停止 API / Worker、保留 PostgreSQL：

```powershell
.\scripts\switch-environment.ps1 -Environment dev -StopOnly
```

旧 `run-dev-api.ps1` / `run-dev-worker.ps1` 保留为兼容宿主机入口，不用于常规运行态。若仍有旧宿主机进程，切换器会拒绝继续，不会强制结束进程。

### 7.3 数据库身份与业务验收

数据库身份验证脚本 `backend/scripts/dev/verify_dev_db.py` / `backend/verify-dev-db.ps1` 可用于单独只读检查。Dev API 真实业务读写验收仍使用：

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\dev\verify_dev_api_business_rw.py
```

该脚本通过 HTTP API 验证 Dev 数据库读写；不会调用 AI Provider。具体数据保留与软删除行为以脚本说明为准。

### 7.4 验收状态

| Gate | 状态 |
|---|---|
| Dev / E2E 共用 Compose 项目与 PostgreSQL volume | 代码已提交；待本机 Docker 验证 |
| Dev Runtime / Migrator 配置隔离 | 代码已提交；待真实连接验证 |
| Dev API Ready 与 Runtime 数据库身份 | 待本机验收 |
| Dev Worker active heartbeat | 待本机验收 |
| Dev → E2E → Dev 安全切换 | 待本机验收 |

代码提交和 CI 通过不代表本机密钥已配置，也不代表 API / Worker 已成功启动。切换失败时 API / Worker 保持停止；数据库 schema 不自动回滚。禁止 `down -v`、`volume prune` 或删除既有 PostgreSQL volume。
