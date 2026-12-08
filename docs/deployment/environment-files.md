# 环境变量文件规范（V2.0.0）

本文是 GameTest AI V2.0.0 本地环境变量文件的唯一索引。Dev / E2E 共用单一 Docker Compose 项目、同一 PostgreSQL 实例、唯一 API 容器和唯一 Worker 容器；通过私有配置安全切换运行环境。Test / pytest 使用独立测试数据库，不参与 Dev / E2E 运行态切换。

## 1. 配置入口

| 用途 | 私有配置 | 运行入口 | Database / Runtime |
|---|---|---|---|
| Dev | `backend/.env.dev` + 根目录 `.env.local-e2e`（共享 PG 管理凭据） | `scripts/switch-environment.ps1 -Environment dev` | `gametest_ai` / `gametest_dev` |
| Local Provider E2E | 根目录 `.env.local-e2e` | `scripts/switch-environment.ps1 -Environment e2e` | `gametest_ai_e2e` / `gametest_e2e` |
| Test / pytest | 当前 PowerShell 进程或 CI 注入 | `TEST_DATABASE_URL` | 专用 `*_test` 数据库 |
| Frontend / Vite | `frontend/.env.local`（可选） | Vite | API 代理固定 `http://127.0.0.1:8000` |
| Legacy V1（归档） | `legacy-v1/.env.example` | 仅旧版工程 | 与 V2 无关 |

Dev 与 E2E 的数据库、Runtime / Migrator 身份、JWT / AES 密钥和文件目录相互隔离；共用的只是 PostgreSQL 容器与 Docker Compose 项目。Compose 项目名统一为 `gametest-ai-local`（历史项目名 `gametest-ai-local-e2e` 仅用于一次性停机交接），PostgreSQL named volume 保留原名 `gametest-ai-local-e2e-pgdata`，并在 Compose 中声明为 `external: true`：它必须预先存在，生命周期不由当前 Compose 项目管理。首次切换到新项目名时，切换器会先停止旧项目的 API / Worker / PostgreSQL 容器，再由新项目挂载同一个外部卷；旧容器只停止、不删除。不要创建第二个 PostgreSQL 数据实例或替换现有卷。

## 2. Dev 私有配置与启动

首次创建：

```powershell
Copy-Item backend/.env.dev.example backend/.env.dev
notepad backend/.env.dev
```

填写 Dev Runtime `DATABASE_URL`（`gametest_dev@gametest_ai`）、独立 JWT / AES 密钥，以及 `DEV_POSTGRES_MIGRATOR_PASSWORD`。Migrator 密码只供一次性 migration 容器使用，不进入 API / Worker。

启动 / 切换到 Dev：

```powershell
.\scripts\switch-environment.ps1 -Environment dev
```

切换器会执行数据库预检、Alembic、Dev Runtime ACL / catalog 验收，再启动唯一 API / Worker；检查 API `/health/ready` 与 Worker active heartbeat。API 固定映射 `127.0.0.1:8000`，容器内连接数据库使用 `postgres:5432`。Dev 文件存储映射到 `backend/var/files`。

## 3. E2E 私有配置与启动

首次创建：

```powershell
Copy-Item .env.local-e2e.example .env.local-e2e
notepad .env.local-e2e
```

配置共享 PostgreSQL Bootstrap / Admin 凭据、E2E Runtime / Migrator 密码、E2E JWT / AES 密钥、`AI_WORKER_ID`、验收账号及 DeepSeek Key。`AI_WORKER_ID` 必须填写稳定且符合 `^[A-Za-z0-9_.:-]{1,120}# 环境变量文件规范（V2.0.0）

本文是 GameTest AI V2.0.0 本地环境变量文件的唯一索引。Dev / E2E 共用单一 Docker Compose 项目、同一 PostgreSQL 实例、唯一 API 容器和唯一 Worker 容器；通过私有配置安全切换运行环境。Test / pytest 使用独立测试数据库，不参与 Dev / E2E 运行态切换。

## 1. 配置入口

| 用途 | 私有配置 | 运行入口 | Database / Runtime |
|---|---|---|---|
| Dev | `backend/.env.dev` + 根目录 `.env.local-e2e`（共享 PG 管理凭据） | `scripts/switch-environment.ps1 -Environment dev` | `gametest_ai` / `gametest_dev` |
| Local Provider E2E | 根目录 `.env.local-e2e` | `scripts/switch-environment.ps1 -Environment e2e` | `gametest_ai_e2e` / `gametest_e2e` |
| Test / pytest | 当前 PowerShell 进程或 CI 注入 | `TEST_DATABASE_URL` | 专用 `*_test` 数据库 |
| Frontend / Vite | `frontend/.env.local`（可选） | Vite | API 代理固定 `http://127.0.0.1:8000` |
| Legacy V1（归档） | `legacy-v1/.env.example` | 仅旧版工程 | 与 V2 无关 |

Dev 与 E2E 的数据库、Runtime / Migrator 身份、JWT / AES 密钥和文件目录相互隔离；共用的只是 PostgreSQL 容器与 Docker Compose 项目。Compose 项目名统一为 `gametest-ai-local`（历史项目名 `gametest-ai-local-e2e` 仅用于一次性停机交接），PostgreSQL named volume 保留原名 `gametest-ai-local-e2e-pgdata`，并在 Compose 中声明为 `external: true`：它必须预先存在，生命周期不由当前 Compose 项目管理。首次切换到新项目名时，切换器会先停止旧项目的 API / Worker / PostgreSQL 容器，再由新项目挂载同一个外部卷；旧容器只停止、不删除。不要创建第二个 PostgreSQL 数据实例或替换现有卷。

## 2. Dev 私有配置与启动

首次创建：

```powershell
Copy-Item backend/.env.dev.example backend/.env.dev
notepad backend/.env.dev
```

填写 Dev Runtime `DATABASE_URL`（`gametest_dev@gametest_ai`）、独立 JWT / AES 密钥，以及 `DEV_POSTGRES_MIGRATOR_PASSWORD`。Migrator 密码只供一次性 migration 容器使用，不进入 API / Worker。

启动 / 切换到 Dev：

```powershell
.\scripts\switch-environment.ps1 -Environment dev
```

切换器会执行数据库预检、Alembic、Dev Runtime ACL / catalog 验收，再启动唯一 API / Worker；检查 API `/health/ready` 与 Worker active heartbeat。API 固定映射 `127.0.0.1:8000`，容器内连接数据库使用 `postgres:5432`。Dev 文件存储映射到 `backend/var/files`。

## 3. E2E 私有配置与启动

首次创建：

```powershell
Copy-Item .env.local-e2e.example .env.local-e2e
notepad .env.local-e2e
```

 的 Worker 标识；模板默认值为 `local-provider-e2e-worker`。DeepSeek Key 仅由宿主机 `scripts/local_provider_e2e.py` 读取，不注入 API / Worker 容器。

启动 / 切换到 E2E：

```powershell
.\scripts\switch-environment.ps1 -Environment e2e
```

切换器先停止旧 API / Worker，再执行 PostgreSQL healthcheck、只读 DB preflight、Alembic migration、E2E Runtime ACL / catalog 验收，最后启动唯一 API / Worker 并验证 Ready / heartbeat。E2E 文件存储映射到 `backend/var/files/local-e2e`。

只停止 API / Worker、保留 PostgreSQL 与两个数据库：

```powershell
.\scripts\switch-environment.ps1 -Environment e2e -StopOnly
```

旧宿主机启动入口 `backend/run-api.ps1`、`run-worker.ps1`、`run-dev-api.ps1`、`run-dev-worker.ps1` 已正式退役并从仓库删除。API / Worker 统一由 `scripts/switch-environment.ps1` 管理的 Docker Compose Runtime 容器启动。切换器仍会检测通过旧入口启动、尚未退出的宿主机 API / Worker 进程，并拒绝继续；请在原终端按 Ctrl+C 正常停止，不会强制杀进程。

查看 Compose 运行态和日志：

```powershell
docker compose --project-name gametest-ai-local --env-file .env.local-e2e -f docker-compose.local-e2e.yml --profile runtime ps
docker compose --project-name gametest-ai-local --env-file .env.local-e2e -f docker-compose.local-e2e.yml --profile runtime logs --tail=200 api worker
```

不要使用 `docker compose down -v`、`docker volume prune` 或删除 `gametest-ai-local-e2e-pgdata`。切换失败时 API / Worker 保持停止；数据库迁移不自动回滚，先检查 Alembic revision 和 ACL 状态。

## 4. Test / pytest

集成测试通过 `backend/tests/db_config.py:get_test_database_url()` 读取 `TEST_DATABASE_URL`，并强制校验驱动为 `postgresql+asyncpg`、数据库名以 `_test` 结尾。本机 Test 数据库使用现有 PostgreSQL 容器和现有 named volume，不新增容器或卷。数据库由 `gametest_admin` 所有和管理；专用非超级用户 `gametest_test` 仅获准连接 Test 数据库并在 `public` schema 中执行迁移和测试。

首次创建（从仓库根目录执行；脚本只创建 `gametest_test` 与 `gametest_ai_test`，并会在执行前检查 Dev、E2E 及三份已盘点恢复库。它遇到任何目标对象已存在或前置条件不符都会停止，不会覆盖）：

```powershell
$container = @(
    docker ps `
      --filter "label=com.docker.compose.project=gametest-ai-local" `
      --filter "label=com.docker.compose.service=postgres" `
      --format "{{.Names}}"
)
if ($container.Count -ne 1) {
    throw "Expected exactly one PostgreSQL container; found $($container.Count)."
}
$containerName = $container[0]
docker cp .\backend\scripts\postgres\test\01_provision_test_database.sql "${containerName}:/tmp/01_provision_test_database.sql"
if ($LASTEXITCODE -ne 0) { throw "Failed to copy Test provisioning SQL." }
docker exec -it $containerName psql -X -U gametest_admin -d postgres -f /tmp/01_provision_test_database.sql
if ($LASTEXITCODE -ne 0) { throw "Test database provisioning failed; inspect PostgreSQL before retrying." }
docker exec $containerName rm -f /tmp/01_provision_test_database.sql
```

脚本提示时为 `gametest_test` 输入两次独立密码。密码不会写入仓库或打印到终端日志。构造连接串时，对密码中的特殊字符进行 URL 编码。若脚本在创建角色后中断，不要直接重跑（脚本会因角色已存在而拒绝）；先只读检查角色和数据库状态，再恢复后续步骤。

本机测试在当前 PowerShell 会话设置变量，关闭窗口即可清除，不要写入 Dev 或 E2E 文件：

```powershell
Set-Location .\backend
$env:APP_ENV = "test"
$env:TEST_DATABASE_URL = "postgresql+asyncpg://gametest_test:<URL-encoded-password>@127.0.0.1:55432/gametest_ai_test"
$env:DATABASE_URL = $env:TEST_DATABASE_URL
$env:AUTH_JWT_SECRET = "local-test-only-random-secret"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest
```

不要把 `TEST_DATABASE_URL` 指向 `gametest_ai` 或 `gametest_ai_e2e`。CI 变量由 workflow 注入。本地 Docker Worker Recovery / Soak 的容器网络适配另行验收；本节命令先用于宿主机 pytest 与数据库迁移。

### 本机 Docker Worker Recovery / Soak（Test Runtime）

Recovery 与 Soak 的宿主机 pytest 进程、Docker Worker / Dispatcher 容器必须使用不同的数据库连接地址，但指向同一个独立 Test 数据库：

- 宿主机 TEST_DATABASE_URL / DATABASE_URL：使用 127.0.0.1:55432/gametest_ai_test，供 pytest、SQLAlchemy 验收查询及数据准备使用。
- Worker 容器 AI_WORKER_DOCKER_DATABASE_URL：使用 Compose 服务名 postgres:5432/gametest_ai_test。该连接仅在 Docker Compose 网络内部解析，不能传宿主机 127.0.0.1 地址。
- AI_WORKER_DOCKER_NETWORK：本机设为 gametest-ai-local_default；GitHub Actions Ubuntu 继续设为 host。CI 的 --network host 只适用于 Linux Runner，不要在 Docker Desktop Windows 上照搬。
- Mock Provider 在本机桥接网络下通过 host.docker.internal 回连宿主机；CI host 网络仍使用 127.0.0.1。Docker Desktop 会通过内置 DNS 解析 host.docker.internal；测试 HTTP 服务绑定容器可达的宿主机接口，端口仅为本次测试动态分配。

先从仓库根目录确认当前 Compose 网络，不要重建 Compose 项目或数据库卷：

```powershell
$network = docker network ls --filter "label=com.docker.compose.project=gametest-ai-local" --filter "label=com.docker.compose.network=default" --format "{{.Name}}"
if ($network.Count -ne 1) { throw "Expected exactly one gametest-ai-local default network; found $($network.Count)." }
$network
```

然后在 backend 目录当前 PowerShell 会话中设置 Test 数据库连接。真实密码只从本机安全输入来源填入，不要把连接串提交或粘贴到聊天：

```powershell
Set-Location .\backend
$env:APP_ENV = "test"
$env:TEST_DATABASE_URL = "postgresql+asyncpg://gametest_test:<URL-encoded-password>@127.0.0.1:55432/gametest_ai_test"
$env:DATABASE_URL = $env:TEST_DATABASE_URL
$env:AUTH_JWT_SECRET = "local-test-only-random-secret"
$env:AI_WORKER_DOCKER_NETWORK = $network
# 从宿主机 TEST_DATABASE_URL 派生容器 URL，自动保留同一账号、密码和数据库，
# 只将地址改为 Compose DNS postgres:5432，避免手工复制密码造成认证不一致。
$env:AI_WORKER_DOCKER_DATABASE_URL = & .\.venv\Scripts\python.exe -c "import os; from sqlalchemy.engine import make_url; print(make_url(os.environ['TEST_DATABASE_URL']).set(host='postgres', port=5432).render_as_string(hide_password=False))"
if ($LASTEXITCODE -ne 0 -or -not $env:AI_WORKER_DOCKER_DATABASE_URL) { throw "Failed to derive AI_WORKER_DOCKER_DATABASE_URL from TEST_DATABASE_URL." }
$env:AI_WORKER_DOCKER_TEST_IMAGE = "gametest-ai-worker-local:test"
# 本机 Test Runtime 没有 pg_signal_backend；显式关闭 Listener 会话终止子检查。
$env:AI_WORKER_DOCKER_TEST_CAN_TERMINATE_BACKENDS = "0"
docker build --tag $env:AI_WORKER_DOCKER_TEST_IMAGE --file .\Dockerfile .
```

先执行普通测试，再按需开启专项验收。Recovery 使用真实 Attempt lease 超时；本机最小权限 Test Runtime 不授予集群级数据库会话终止权限，因此只在本机跳过主动终止 PostgreSQL Listener 会话的子检查，CI 使用隔离的临时 PostgreSQL 服务执行该子检查；容器崩溃、Lease 到期、重启接管及 Outbox 重放仍完整执行。过期 Attempt 恢复时，单条任务的业务 ResultWriter 异常通过 savepoint 隔离：该任务保留明确的 `RESULT_PERSISTENCE_FAILED` 状态和 `task.lease_expired` 事件标记，不能回滚其他任务恢复或终止 Worker 进程。 Worker 进程可通过 `AI_WORKER_ORGANIZATION_ID` 限定任务领取、过期 Lease 恢复和 Outbox Dispatcher 的组织范围；Docker Soak 为每次运行创建独立组织，并将该 ID 注入所有 Worker 容器，避免共享 Test 数据库中的历史任务被 Soak Worker 误领取或恢复。正常任务完成阶段的 ResultWriter 同样使用 savepoint 隔离，写入失败时任务保留终态并记录 `RESULT_PERSISTENCE_FAILED` 与 `result_write_failed` 事件字段。Soak 默认 600 秒，可通过 AI_WORKER_DOCKER_SOAK_DURATION_SECONDS 调整为 60–1800 秒，Worker 数量通过 AI_WORKER_DOCKER_SOAK_WORKERS 设置为 2–16。Recovery 与 Soak 都会创建临时 Worker 容器，并在 finally 中清理这些容器；不会删除数据库、Compose 服务、网络或 named volume。

```powershell
# Recovery：真实容器崩溃、Lease 到期、重启接管与 Outbox 重放
$env:AI_WORKER_DOCKER_E2E = "1"
.\.venv\Scripts\python.exe -m pytest tests/test_worker_docker_recovery.py -s

# Soak：先用 2 个容器、60 秒进行本机冒烟
$env:AI_WORKER_DOCKER_SOAK = "1"
$env:AI_WORKER_DOCKER_SOAK_WORKERS = "2"
$env:AI_WORKER_DOCKER_SOAK_DURATION_SECONDS = "60"
$env:AI_WORKER_DOCKER_SOAK_PRESSURE_MEMORY_MB = "320"
.\.venv\Scripts\python.exe -m pytest tests/test_worker_docker_soak.py -s
```

Soak 指标写入 backend/test-results/worker-docker-soak.json。关闭当前 PowerShell 会话即可清除临时变量。不要运行 docker compose down -v、docker volume prune，也不要删除 gametest-ai-local-e2e-pgdata。

**网络验收边界：**本机容器必须使用 gametest-ai-local_default 网络连接现有 postgres 服务；pytest 仍从宿主机端口连接同一 gametest_ai_test。CI workflow 显式固定 AI_WORKER_DOCKER_NETWORK=host 与 CI 专用 DB URL，保持 Ubuntu 行为不变。只有在目标 Windows / Docker Desktop 实际执行并通过后，才能标记为本机 Recovery / Soak 验收完成。

### 统一 Test Runtime 独立启动与验收入口

从仓库根目录执行。该入口只启动既有 Compose 项目的 `postgres` 服务，不启动或切换 Dev / E2E API、Worker；不创建第二个 PostgreSQL 实例，不创建或删除 named volume，也不自动创建、清空或重置数据库。

先在当前 PowerShell 会话设置 Test Runtime 凭据（密码必须 URL 编码；不要写入 `.env.dev` / `.env.local-e2e` 或提交 Git）：

```powershell
$env:TEST_DATABASE_URL = "postgresql+asyncpg://gametest_test:<URL-encoded-password>@127.0.0.1:55432/gametest_ai_test"
$env:AUTH_JWT_SECRET = "local-test-only-random-secret"
.\scripts\test-runtime.ps1
```

默认统一执行顺序：

1. Preflight：检查 Docker、Compose、Backend venv、连接串驱动 / 用户 / 数据库 / 地址；清理继承的 Docker Test 参数，避免旧会话变量污染本次运行。
2. Start Test infrastructure：执行 `docker compose ... up -d postgres`，等待现有 PostgreSQL healthy，并确认唯一的 `gametest-ai-local` default network。
3. Test DB identity / isolation：以真实 `gametest_test` 连接检查当前数据库、PostgreSQL 16、Owner `gametest_admin`、最小角色属性，并确认 Test 角色不能连接 Dev / E2E。
4. Alembic：执行 `alembic upgrade head` 和 `alembic check`。
5. Backend full pytest：执行完整 `python -m pytest`。
6. Docker Worker Recovery：构建独立 Worker 测试镜像，自动将宿主机 Test DB URL 转换为容器网络内的 `postgres:5432`，执行真实容器故障恢复测试。本机保持 `AI_WORKER_DOCKER_TEST_CAN_TERMINATE_BACKENDS=0` 的最小权限边界。
7. Docker multi-container Soak：默认 2 Worker / 60 秒；可显式调整，参数范围为 2–16 Worker、60–1800 秒。

Soak 参数示例：

```powershell
.\scripts\test-runtime.ps1 -SoakWorkers 2 -SoakDurationSeconds 120
```

若只需先完成其他 Gate、暂不运行 Soak：

```powershell
.\scripts\test-runtime.ps1 -SkipSoak
```

`-SkipSoak` 会将该阶段记录为 `not_requested`，整体状态为 `partial`，绝不会把未执行的 Soak 记为通过。任一实际执行阶段失败即停止后续阶段并返回非零退出码；报告会区分 passed / failed / not_requested / not_run，并记录阶段耗时、失败原因、运行环境和 Soak profile。汇总文件固定写入 `backend/test-results/test-runtime-acceptance.json`；Soak 自身指标仍写入 `backend/test-results/worker-docker-soak.json`。

Test DB 必须已经按本节上方的一次性 provisioning 流程创建。若数据库或角色不存在，入口会在身份检查时停止；不得通过自动执行一次性 SQL、DROP / recreate 或清空数据来“修复”。迁移是对专用 Test DB 的真实写操作；若迁移失败，保留现场并先检查 Alembic revision，不自动回滚或删除数据库。入口执行后恢复本 PowerShell 进程原有环境变量；PostgreSQL 容器、Compose 网络和外部 named volume 保持运行 / 保留。

**验收证据边界：**脚本和文档提交只代表入口已建设，不代表本机 Test Runtime 已启动或验收通过。只有在目标 Windows / Docker Desktop 环境实际执行，且报告中所有要求的阶段均为 `passed`，才可登记完整 Test Runtime 验收通过；若使用 `-SkipSoak`，只能登记部分验收。

#### 本机首次完整验收记录（2026-12-08）

目标环境：Windows PowerShell 5.1、Python 3.12.10、Docker Desktop（linux/desktop-linux）、PostgreSQL 16；执行分支 `refactor/v2.0.0-architecture`，入口代码 HEAD：`1158baa8b081dc0a9dc840dfa04df283e71b606f`。

- 统一入口汇总：`passed`，8 个阶段通过、0 失败、0 未请求；报告：`backend/test-results/test-runtime-acceptance.json`。
- 数据库身份：实际连接 `gametest_test@gametest_ai_test`；PostgreSQL 16；Owner 为 `gametest_admin`；Dev / E2E CONNECT 均被拒绝。
- Alembic：`upgrade head` 成功，`alembic check` 返回 `No new upgrade operations detected`。
- Backend 全量测试：162 passed、2 skipped。
- Docker Worker Recovery：4 passed；容器重启接管路径通过。因最小权限 Test 角色未获授 `pg_signal_backend`，`LISTENER_RECONNECT_SUBCHECK_SKIPPED`，主动终止 PostgreSQL Listener 会话的子检查未在本机验证。
- Docker multi-container Soak：3 passed；2 个 Worker、60 秒窗口；创建 242 个任务，242 个任务最终 succeeded，0 个任务 failed；Outbox dispatched 244、failed 0、pending / dispatching 0。包含 2 次 Attempt 故障恢复，观测到 crash recovery 约 37.46 秒。Soak 中有 2 个 Attempt 记录为 failed，但对应任务最终均恢复成功；Attempt 失败数不能误读为任务失败数。
- Soak 资源观测：数据库连接峰值 13；Worker CPU 峰值约 74.94%，CPU quota 利用率峰值约 99.92%；端到端延迟 P95 约 4.38 秒。

本次为真实本机完整执行记录，不是仅由 CI 或静态契约测试推断。Listener 主动终止子检查仍保留为本机权限边界，不纳入本次已通过的覆盖范围。对应代码提交的 Backend CI #48056571572（Backend 与 PowerShell 5.1 parse jobs）均成功。

## 5. Frontend

Frontend 只有一个 Vite 开发服务器，API 代理固定为 `http://127.0.0.1:8000`。Dev / Test / E2E 的区别由 Backend API / Worker 启动时选择配置决定，不通过 Vite mode 或代理目标切换。

`VITE_API_BASE_URL=/api/v1` 只定义浏览器请求路径。所有 `VITE_*` 值都会暴露给浏览器，禁止放入数据库连接串、密码、JWT 私钥或 Provider API Key。旧的 `VITE_API_PROXY_TARGET`、`VITE_API_PROXY_TARGET_DEV`、`VITE_API_PROXY_TARGET_E2E` 均不再参与代理配置。

## 6. 加载规则与优先级

- `APP_SETTINGS_FILE` 是 Backend Settings 环境文件的显式选择器。
- 未设置 `APP_SETTINGS_FILE` 时，Settings 不自动读取任何名为 `.env` 的文件，只读取当前进程环境变量和代码默认值。
- Pydantic Settings 中进程环境变量优先于 env 文件。旧宿主机启动脚本已退役；环境切换器会隔离继承的 Backend Settings 变量，并为 Compose Runtime 显式构造 Dev / E2E 配置。
- 统一 Compose 使用 `--env-file .env.local-e2e`，Dev 时再叠加 `backend/.env.dev`；环境切换脚本清理继承变量并显式构造容器 Runtime / Migration 连接配置。
- Compose API / Worker 通过显式环境变量映射运行，不依赖 `APP_SETTINGS_FILE`。宿主机不再提供 API / Worker 启动入口。

## 7. 安全与旧文件迁移

Git 忽略规则默认忽略所有 `.env` 和 `.env.*` 文件，仅放行登记的模板。检查本机私有文件是否被忽略：

```powershell
git check-ignore -v backend/.env.dev
git check-ignore -v .env.local-e2e
git status --short
```

整理旧配置时，不要直接批量删除或覆盖本机现有文件。先只列出文件名、大小和修改时间，不打印内容：

```powershell
Get-ChildItem -Force -File -Path . , .\backend -Filter ".env*" |
  Select-Object FullName, Length, LastWriteTime
```

确认用途后再迁移：Dev 配置归并到 `backend/.env.dev`；E2E 配置归并到根目录 `.env.local-e2e`；Test 变量只在测试 PowerShell 会话或 CI 中设置。旧文件确认不再被脚本、IDE 或终端使用后，才由开发者自行归档或删除。不要将真实 env 文件上传 GitHub、粘贴到聊天或写入文档。

## 8. 治理状态

历史配置选择器治理 HEAD：`5ed75091c2d62539062d273141814449aea71df3`（`refactor/v2.0.0-architecture`）；统一 Compose 改造以当前分支最新提交为准。CI 证据： [Frontend #444](https://github.com/pengfei-site/GameTest-AI/actions/runs/47981460399)、[Backend #1060](https://github.com/pengfei-site/GameTest-AI/actions/runs/47982806838)、[E2E Compose / PowerShell contract #218](https://github.com/pengfei-site/GameTest-AI/actions/runs/47983271695)。这些 CI 不代表开发机当前运行的服务已经切换。

- [x] Dev / E2E 使用单一 Docker Compose 项目和统一环境切换器。
- [x] API 端口固定为 8000，Frontend 固定代理到该端口。
- [x] 单一 Compose 项目定义 PostgreSQL、API、Worker、Migration 与 Runtime ACL 服务。
- [x] Test 使用独立 `TEST_DATABASE_URL`，不创建额外 env 文件。
- [x] Dev / E2E 文件存储目录隔离；容器日志统一由 Docker stdout/stderr 管理。
- [ ] 本机旧宿主机 API / Worker 进程停用：切换器检测到仍运行的进程会拒绝继续。
- [ ] 本机私有 env 文件归并：需逐个确认用途；仓库提交不会自动修改开发机文件。
- [x] 历史配置选择器 CI：Frontend #444、Backend #1060、E2E Compose / Python / PowerShell 合约 #218 均通过。
- [ ] 本机 Dev / E2E 实际数据库身份、API Ready、Worker 心跳和端到端切换验收。

### Dev API 真实业务数据库读写验收

在 Dev API 已通过 `/health/ready` 后，保持 API 终端运行，另开 PowerShell：

```powershell
Set-Location D:\MyProject\GameTest-AI
.\backend\.venv\Scripts\python.exe .\backend\scripts\dev\verify_dev_api_business_rw.py
```

脚本通过真实 HTTP API 登录现有 Dev 账号，读取账号活动组织，在首个活动组织下创建唯一命名的验收项目，执行项目读取、更新及持久化回读，最后通过项目软删除接口清理并验证删除列表。账号密码由终端隐藏输入，不写入文件、命令参数或输出。成功后会保留一条带 `Dev DB RW Verification` 标记的软删除项目记录作为审计痕迹，不会物理删除记录；脚本不会调用 AI Provider，也不会创建组织或修改既有项目。


## 9. 统一 Docker Compose 运行态（当前规范）

本节取代本文早期关于“宿主机启动 API / Worker”及“E2E Compose 不启动 API / Worker”的历史说明。Dev / E2E 共用 Compose 项目 `gametest-ai-local`、唯一 PostgreSQL 16 容器、唯一 API 容器和唯一 Worker 容器；Dev 与 E2E 仍连接不同 Database、Runtime / Migrator 身份、JWT / AES 密钥和文件目录。PostgreSQL named volume 继续固定为 `gametest-ai-local-e2e-pgdata`，且作为 `external: true` 外部资源由运维基础设施管理；项目改名不会改变卷名或卷内数据库。

从仓库根目录切换：

```powershell
.\scripts\switch-environment.ps1 -Environment dev
.\scripts\switch-environment.ps1 -Environment e2e
.\scripts\switch-environment.ps1 -Environment e2e -StopOnly
```

切换器先清理本进程继承的 Compose 变量，再读取私有 env 文件；拒绝仍运行的旧宿主机 API / Worker；停止旧 API / Worker；等待 PostgreSQL healthy；依次执行只读 DB preflight、Alembic migration、Runtime ACL/catalog 验收；最后重建唯一 API / Worker 并检查 API Ready 和 Worker active heartbeat。API 固定映射 `127.0.0.1:8000`，容器网络使用 `postgres:5432`。

Dev 私有配置为 `backend/.env.dev`，根目录 `.env.local-e2e` 提供共享 PostgreSQL 集群的 Admin / Bootstrap / E2E 凭据。Dev 的 `DEV_POSTGRES_MIGRATOR_PASSWORD` 只传给一次性 migration 容器；API / Worker 只拿到 Dev Runtime 连接和应用密钥。E2E 的 DeepSeek Key 仍只由宿主机 `scripts/local_provider_e2e.py` 读取，不进入 API / Worker 环境变量。

旧宿主机 API / Worker 启动脚本已退役。若仍有历史启动的宿主机进程，切换器会通过进程命令行识别并拒绝并行启动；请在原终端按 Ctrl+C 正常停止。停止 Compose 应用只使用 `-StopOnly`；禁止使用 `down -v`、`volume prune` 或删除既有卷。切换失败时 API / Worker 保持停止；数据库迁移不自动回滚。

**状态：**仓库代码与文档已提交不代表开发机验收完成。Dev / E2E 两套数据库身份、API Ready、Worker heartbeat、Dev→E2E→Dev 切换及真实 Provider E2E 均须在目标 Windows / Docker Desktop 环境实际执行并留证。


## 10. POSIX Shell 脚本换行规范

仓库通过根目录 `.gitattributes` 对所有 `.sh` / `.bash` 文件强制设置 `text eol=lf`。该规则优先保证 Windows 开发机即使设置了 `core.autocrlf=true`，Shell 脚本检出到工作区时仍使用 LF。不要依赖个人 Git 全局换行配置，也不要在容器启动前手工转换脚本。

原因：Alpine / Debian 容器通过 `/bin/sh` 执行挂载脚本时，CRLF 可能使 shebang 或 `set -eu` 等命令参数携带回车符，导致脚本在第一条命令处报 `illegal option`，而不是实际数据库错误。

CI 工作流 `.github/workflows/shell-line-endings.yml` 会检查所有被 Git 跟踪的 `.sh` / `.bash` 文件：
- Git 属性必须解析为 `eol=lf`；
- 检出后的文件内容不得包含 CRLF；
- 文件必须包含 LF 换行。

Windows PowerShell 5.1 的 `Invoke-WebRequest` 默认可能弹出网页内容解析安全确认，导致环境切换器在 API Ready 轮询期间反复等待人工输入。切换器对本机健康检查请求使用 `-UseBasicParsing`，避免解析网页内容并消除该交互提示；这不改变 HTTP 状态码验收逻辑，也不关闭系统执行策略。

Worker 心跳验收通过 Worker 容器内的 Python / SQLAlchemy Runtime 连接查询 `ai_worker_heartbeats`，不再依赖 PowerShell 5.1 对容器内 `psql -Atc` 输出的捕获与字符串解析。验收要求目标 `AI_WORKER_ID` 存在状态为 `active`、`stopped_at IS NULL` 且最近 90 秒内更新的记录；查询失败时会保留退出码和诊断输出。切换器的失败处理直接写入标准错误，并在退出前尝试停止 API / Worker，避免 `$ErrorActionPreference = "Stop"` 下再次调用 `Write-Error` 提前打断清理流程。

Windows 开发机拉取包含该规则的提交后，可用以下命令核对：

```powershell
git ls-files --eol backend/scripts/docker/preflight-database.sh
```

预期工作区标记为 `w/lf`，属性标记为 `attr/text eol=lf`（具体显示格式随 Git 版本略有差异）。若旧工作区仍显示 `w/crlf`，先确认已拉取新提交，再通过 Git 对相关文件重新检出；不要使用会重置其他本地修改的全仓库硬重置命令。
