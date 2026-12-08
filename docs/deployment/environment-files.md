# 环境变量文件规范（V2.0.0）

本文是 GameTest AI V2.0.0 本地环境变量文件的唯一索引。Dev、Test、E2E 使用独立配置和数据库身份，但共用同一套 Backend API / Worker 程序。任一时刻只运行所选环境的一套 API（8000）和所需 Worker；切换环境必须停止旧进程后再启动新环境。

## 1. 配置入口

| 用途 | 模板 | 本机私有文件 | 加载入口 | 数据库 / 身份 |
|---|---|---|---|---|
| Dev API / Worker | `backend/.env.dev.example` | `backend/.env.dev` | `backend/run-api.ps1 -Environment dev` / `run-worker.ps1 -Environment dev` | `gametest_ai` / `gametest_dev` |
| Local Provider E2E API / Worker | `.env.local-e2e.example` | 根目录 `.env.local-e2e` | 同一启动脚本传 `-Environment e2e`；脚本将宿主机 PostgreSQL 端口映射组装成连接串 | `gametest_ai_e2e` / `gametest_e2e` |
| Test / pytest | 无模板、无私有 env 文件 | 当前 PowerShell 进程 / CI 注入 | `TEST_DATABASE_URL` | 专用 `*_test` 数据库 |
| Frontend / Vite | `frontend/.env.example` | `frontend/.env.local`（可选） | Vite 加载公开变量 | API 代理固定 `http://127.0.0.1:8000` |
| Legacy V1（归档） | `legacy-v1/.env.example` | 默认不创建 | 仅旧版工程显式加载 | 与 V2 完全无关 |

**不再保留通用 `backend/.env.example`。** 旧模板使用历史账号和 localhost:5432，容易被误认为当前 Dev 配置。Frontend 的 `.env.local` 只允许公开变量，不能放服务端密钥。

## 2. Dev

首次创建：

```powershell
Set-Location D:\MyProject\GameTest-AI
Copy-Item backend/.env.dev.example backend/.env.dev
notepad backend/.env.dev
```

分别在两个 PowerShell 窗口启动：

```powershell
.\backend\run-api.ps1 -Environment dev
```

```powershell
.\backend\run-worker.ps1 -Environment dev
```

Dev 的 `DATABASE_URL` 必须使用 `gametest_dev` 连接 `gametest_ai`；不得使用 Migrator、Owner 或 E2E 凭据，不要设置 `DATABASE_MIGRATION_ROLE`。API 与 Worker 必须共享同一个稳定的 `AI_SECRET_ENCRYPTION_KEY`，不要与 E2E 共用。

## 3. E2E

首次创建：

```powershell
Set-Location D:\MyProject\GameTest-AI
Copy-Item .env.local-e2e.example .env.local-e2e
notepad .env.local-e2e
```

E2E Compose 只负责 PostgreSQL、迁移和 Runtime ACL 初始化，不再启动 API / Worker：

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d --build
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml ps
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml logs --tail=200 postgres migrate runtime-acl
```

迁移与 ACL 初始化成功后，且确认旧版 E2E API / Worker 容器已停止，再分别运行：

```powershell
.\backend\run-api.ps1 -Environment e2e
```

```powershell
.\backend\run-worker.ps1 -Environment e2e
```

统一启动脚本从根目录 `.env.local-e2e` 加载设置，并用 `LOCAL_E2E_POSTGRES_USER`、`LOCAL_E2E_POSTGRES_PASSWORD`、数据库名和端口映射构造宿主机连接串。默认 PostgreSQL 地址为 `127.0.0.1:55432`。API 仍固定监听 `127.0.0.1:8000`；E2E 文件存储与日志放在 `backend/var/` 下，与 Dev 文件目录分离。

真实 Provider 验收脚本：`python scripts/local_provider_e2e.py`。它通过宿主机 Backend 虚拟环境初始化验收用户，通过唯一 API 提交一笔真实 Provider 请求，并检查宿主机 API / Worker 日志脱敏情况。

**旧 Compose 迁移注意：** 移除 Compose 中的 API / Worker 定义不会自动停止旧的 orphan 容器。启动宿主机 E2E Worker 前必须确认旧 E2E Worker 已停止，避免两个 Worker 同时消费同一个数据库。停止旧容器不会删除数据库卷。禁止使用 `down -v`、`volume prune` 或手工删除 named volume。

### Windows PowerShell 5.1 启动与日志排障

Windows PowerShell 5.1 若禁止执行本地脚本，可仅在当前终端进程临时放行（关闭该窗口即失效，不修改用户级或系统级策略）：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
```

统一 API / Worker 启动器会先切换到 `backend/` 作为工作目录（因此从仓库根目录或其他目录调用均可正确导入 `app.*`），并针对 PowerShell 5.1 的原生程序 stderr 行为设置局部错误处理，确保 Python Traceback 经 `Tee-Object` 写入 `backend/var/logs/`。若启动失败，先读取对应日志尾部；不要把 PowerShell 错误输出（含 `+`、`~` 行）重新粘贴为命令：

```powershell
Get-Content .\\backend\\var\\logs\\e2e-api.log -Tail 100
Get-Content .\\backend\\var\\logs\\e2e-worker.log -Tail 100
```

若日志文件仍不存在，先检查 `backend/var/logs` 是否创建及启动器本地版本，不要据此推断数据库损坏。

## 4. Test / pytest

集成测试通过 `backend/tests/db_config.py:get_test_database_url()` 读取 `TEST_DATABASE_URL`，并强制校验驱动为 `postgresql+asyncpg`、数据库名以 `_test` 结尾。本机测试时在当前 PowerShell 会话设置变量，关闭窗口即可清除，不要写入 Dev 或 E2E 文件。

```powershell
Set-Location .\backend
$env:APP_ENV = "test"
$env:DATABASE_URL = "postgresql+asyncpg://<test-user>:<encoded-password>@127.0.0.1:55432/gametest_ai_test"
$env:TEST_DATABASE_URL = $env:DATABASE_URL
$env:AUTH_JWT_SECRET = "local-test-only-random-secret"
.\.venv\Scripts\python.exe -m pytest
```

不要把 `TEST_DATABASE_URL` 指向 `gametest_ai` 或 `gametest_ai_e2e`。CI 变量由 workflow 注入。

## 5. Frontend

Frontend 只有一个 Vite 开发服务器，API 代理固定为 `http://127.0.0.1:8000`。Dev / Test / E2E 的区别由 Backend API / Worker 启动时选择配置决定，不通过 Vite mode 或代理目标切换。

`VITE_API_BASE_URL=/api/v1` 只定义浏览器请求路径。所有 `VITE_*` 值都会暴露给浏览器，禁止放入数据库连接串、密码、JWT 私钥或 Provider API Key。旧的 `VITE_API_PROXY_TARGET`、`VITE_API_PROXY_TARGET_DEV`、`VITE_API_PROXY_TARGET_E2E` 均不再参与代理配置。

## 6. 加载规则与优先级

- `APP_SETTINGS_FILE` 是 Backend Settings 环境文件的显式选择器。
- 未设置 `APP_SETTINGS_FILE` 时，Settings 不自动读取任何名为 `.env` 的文件，只读取当前进程环境变量和代码默认值。
- Pydantic Settings 中进程环境变量优先于 env 文件。统一的 `run-api.ps1` / `run-worker.ps1` 会隔离继承的 Backend Settings 变量，并显式选择 `.env.dev` 或根目录 `.env.local-e2e`。
- 统一 Compose 使用 `--env-file .env.local-e2e`，Dev 时再叠加 `backend/.env.dev`；环境切换脚本清理继承变量并显式构造容器 Runtime / Migration 连接配置。
- Compose API / Worker 通过显式环境变量映射运行，不依赖 `APP_SETTINGS_FILE`。旧宿主机启动脚本仅作兼容入口。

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

- [x] Dev / E2E 使用同一套 API / Worker 启动入口和显式环境选择器。
- [x] API 端口固定为 8000，Frontend 固定代理到该端口。
- [x] E2E Compose 不再定义 API / Worker 服务。
- [x] Test 使用独立 `TEST_DATABASE_URL`，不创建额外 env 文件。
- [x] Dev / E2E 文件存储目录隔离；容器日志统一由 Docker stdout/stderr 管理。
- [ ] 本机旧宿主机 API / Worker 进程停用：切换器检测到仍运行的进程会拒绝继续。
- [ ] 本机私有 env 文件归并：需逐个确认用途；仓库提交不会自动修改开发机文件。
- [x] CI 验证：Frontend #444、Backend #1060、E2E Compose / Python / PowerShell 合约 #218 均通过。
- [ ] 本机 Dev / E2E 实际数据库身份、API Ready、Worker 心跳和端到端切换验收。

### Dev API 真实业务数据库读写验收

在 Dev API 已通过 `/health/ready` 后，保持 API 终端运行，另开 PowerShell：

```powershell
Set-Location D:\MyProject\GameTest-AI
.\backend\.venv\Scripts\python.exe .\backend\scripts\dev\verify_dev_api_business_rw.py
```

脚本通过真实 HTTP API 登录现有 Dev 账号，读取账号活动组织，在首个活动组织下创建唯一命名的验收项目，执行项目读取、更新及持久化回读，最后通过项目软删除接口清理并验证删除列表。账号密码由终端隐藏输入，不写入文件、命令参数或输出。成功后会保留一条带 `Dev DB RW Verification` 标记的软删除项目记录作为审计痕迹，不会物理删除记录；脚本不会调用 AI Provider，也不会创建组织或修改既有项目。


## 9. 统一 Docker Compose 运行态（当前规范）

本节取代本文早期关于“宿主机启动 API / Worker”及“E2E Compose 不启动 API / Worker”的历史说明。Dev / E2E 共用 Compose 项目 `gametest-ai-local-e2e`、唯一 PostgreSQL 16 容器、唯一 API 容器和唯一 Worker 容器；Dev 与 E2E 仍连接不同 Database、Runtime / Migrator 身份、JWT / AES 密钥和文件目录。PostgreSQL named volume 固定为 `gametest-ai-local-e2e-pgdata`。

从仓库根目录切换：

```powershell
.\scripts\switch-environment.ps1 -Environment dev
.\scripts\switch-environment.ps1 -Environment e2e
.\scripts\switch-environment.ps1 -Environment e2e -StopOnly
```

切换器先清理本进程继承的 Compose 变量，再读取私有 env 文件；拒绝仍运行的旧宿主机 API / Worker；停止旧 API / Worker；等待 PostgreSQL healthy；依次执行只读 DB preflight、Alembic migration、Runtime ACL/catalog 验收；最后重建唯一 API / Worker 并检查 API Ready 和 Worker active heartbeat。API 固定映射 `127.0.0.1:8000`，容器网络使用 `postgres:5432`。

Dev 私有配置为 `backend/.env.dev`，根目录 `.env.local-e2e` 提供共享 PostgreSQL 集群的 Admin / Bootstrap / E2E 凭据。Dev 的 `DEV_POSTGRES_MIGRATOR_PASSWORD` 只传给一次性 migration 容器；API / Worker 只拿到 Dev Runtime 连接和应用密钥。E2E 的 DeepSeek Key 仍只由宿主机 `scripts/local_provider_e2e.py` 读取，不进入 API / Worker 环境变量。

旧 `backend/run-api.ps1`、`run-worker.ps1`、`run-dev-api.ps1`、`run-dev-worker.ps1` 仅作为兼容的宿主机入口，不用于日常运行态。切换器发现它们启动的进程时会拒绝继续，不会强制杀进程。停止应用只使用 `-StopOnly`；禁止使用 `down -v`、`volume prune` 或删除既有卷。切换失败时 API / Worker 保持停止；数据库迁移不自动回滚。

**状态：**仓库代码与文档已提交不代表开发机验收完成。Dev / E2E 两套数据库身份、API Ready、Worker heartbeat、Dev→E2E→Dev 切换及真实 Provider E2E 均须在目标 Windows / Docker Desktop 环境实际执行并留证。
