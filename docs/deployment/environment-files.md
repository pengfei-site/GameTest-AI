# 环境变量文件规范（V2.0.0）

本文是 GameTest AI V2.0.0 本地环境变量文件的唯一索引。Dev、Test、E2E 配置入口明确隔离，避免多个通用 .env 文件被误读或交叉覆盖。

## 1. 最终保留的文件

仓库保留四份用途明确的可提交模板：V2 后端 Dev、V2 E2E、Frontend 浏览器公开配置，以及 Legacy V1 归档配置。V2 后端运行时只有 Dev 和 E2E 两份私有配置；Frontend 的 `.env.local` 只存公开变量，Legacy V1 私有配置默认不创建。Test 不使用 env 文件。

| 用途 | 仓库模板 | 本机私有文件 | 加载方式 | 数据库 / 身份 |
|---|---|---|---|---|
| Dev API / Worker | `backend/.env.dev.example` | `backend/.env.dev` | 启动脚本显式设置 `APP_SETTINGS_FILE=.env.dev` | `gametest_ai` / `gametest_dev` |
| Local Provider E2E | `.env.local-e2e.example` | 根目录 `.env.local-e2e` | 统一启动脚本设置 `APP_SETTINGS_FILE`，并由脚本从 PG 端口映射构造连接串 | `gametest_ai_e2e` / `gametest_e2e` |
| Frontend / Vite | `frontend/.env.example` | `frontend/.env.local`（可选） | Vite 按 mode 加载公开变量；API 代理固定到 `127.0.0.1:8000` | `VITE_API_BASE_URL`；不得放服务端密钥 |
| Legacy V1（归档） | `legacy-v1/.env.example` | 默认不创建；仅在明确运行旧版时使用 `legacy-v1/.env` | 旧版 `legacy-v1/config/settings.py` 显式加载 | 旧版 DeepSeek 配置；与 V2 Dev / E2E 完全无关 |
| Test / pytest | 无模板、无私有 env 文件 | 当前 PowerShell 进程变量 / CI 注入 | 显式设置 `TEST_DATABASE_URL` | 专用 `*_test` 数据库 |

**不再保留通用 `backend/.env.example`。** 旧模板使用历史账号和 localhost:5432，容易被误认为当前 Dev 配置，现已从仓库删除。`frontend/.env.example` 和 `legacy-v1/.env.example` 分别属于浏览器公开配置和归档 V1 工程，不是 V2 后端配置。

## 2. Dev：唯一入口是 backend/.env.dev

API 提供独立的存活与就绪探针：`GET /health/live` 仅检查进程响应；`GET /health/ready` 会通过应用当前连接池执行 `SELECT 1`，数据库不可用时返回 HTTP 503。部署编排应使用 Readiness 探针判断是否接收流量，不应将 Liveness 当作数据库可用性证明。



首次创建：

```powershell
Set-Location D:\MyProject\GameTest-AI\backend
Copy-Item .env.dev.example .env.dev
notepad .env.dev
```

两个独立 PowerShell 窗口分别运行（同一套脚本通过参数选择环境）：

```powershell
.\run-dev-api.ps1
```

```powershell
.\run-dev-worker.ps1
```

两个脚本都会将 `APP_SETTINGS_FILE` 临时设置为 `backend/.env.dev` 的绝对路径，并在启动子进程前暂时清除所有与 Backend Settings 对应的继承进程变量，避免旧 PowerShell 会话中的 `DATABASE_URL`、`APP_ENV` 或密钥覆盖文件。子进程退出后，脚本恢复调用前的进程变量和 `APP_SETTINGS_FILE`。可从仓库根目录运行 `.\backend\verify-dev-db.ps1`（验证脚本会自行解析 backend 导入路径），也可进入 backend 目录运行 `.\verify-dev-db.ps1`。Dev 的 `DATABASE_URL` 必须使用 `gametest_dev` 连接 `gametest_ai`；不得使用 Migrator、Owner 或 E2E 凭据，不要设置 `DATABASE_MIGRATION_ROLE`。

API 与 Worker 必须共享同一个稳定的 `AI_SECRET_ENCRYPTION_KEY`。不要每次启动重新生成，也不要与 E2E 环境共用。

## 3. E2E：唯一入口是仓库根目录 .env.local-e2e

首次创建：

```powershell
Set-Location D:\MyProject\GameTest-AI
Copy-Item .env.local-e2e.example .env.local-e2e
notepad .env.local-e2e
```

Compose 只负责 PostgreSQL、迁移和 Runtime ACL 初始化，不再启动第二套 API / Worker。所有 Compose 命令必须显式指定环境文件：

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d --build
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml ps
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml logs --tail=200 postgres migrate runtime-acl
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml down
```

数据库初始化完成后，在两个 PowerShell 窗口分别运行 ` .\\backend\\run-api.ps1 -Environment e2e` 与 ` .\\backend\\run-worker.ps1 -Environment e2e`。两者都使用固定 API 端口 `8000`，从同一根目录 `.env.local-e2e` 加载 E2E 配置，并连接 `127.0.0.1:55432` 的 E2E 数据库。宿主机验收脚本也从仓库根目录执行。不要把该文件复制到 backend，也不要让 Dev 启动脚本读取它。

## 4. Test：不创建 .env.test

集成测试通过 `backend/tests/db_config.py:get_test_database_url()` 读取 `TEST_DATABASE_URL`，并在运行前强制校验驱动必须为 `postgresql+asyncpg`、数据库名必须以 `_test` 结尾。本机测试时，在当前 PowerShell 窗口设置变量；关闭窗口即可清除，不要把测试连接串写进 Dev 或 E2E 文件。

本机 pytest 会话示例（仅在已创建并准备好本机测试数据库和测试账号后使用；替换为实际测试连接身份）。其中 `TEST_DATABASE_URL` 是集成测试数据库的唯一来源；`DATABASE_URL` 仅供其他显式使用应用 Settings 的测试或 Alembic 命令，不得用它替代测试专用变量：

```powershell
Set-Location .\backend
$env:APP_ENV = "test"
$env:DATABASE_URL = "postgresql+asyncpg://<test-user>:<encoded-password>@127.0.0.1:55432/gametest_ai_test"
$env:TEST_DATABASE_URL = $env:DATABASE_URL
$env:AUTH_JWT_SECRET = "local-test-only-random-secret"
.\.venv\Scripts\python.exe -m pytest
```

不要把 `TEST_DATABASE_URL` 指向 `gametest_ai` 或 `gametest_ai_e2e`。CI 变量由 `.github/workflows/backend-ci.yml` 注入，不需要本机 env 文件。

## 5. Frontend：代理目标必须按 Vite mode 隔离

Frontend 只有一个 Vite 开发服务器。API 代理目标由 Vite mode 决定，不通过切换或覆盖通用 `VITE_API_PROXY_TARGET` 决定：

| Vite mode | 专用变量 | 默认代理目标 |
|---|---|---|
| `development`（默认） | `VITE_API_PROXY_TARGET_DEV` | `http://127.0.0.1:8000`（Dev API） |
| `e2e` | `VITE_API_PROXY_TARGET_E2E` | `http://127.0.0.1:18000`（E2E API） |

`VITE_API_BASE_URL=/api/v1` 只定义浏览器请求路径，不决定后端环境。不要在 `frontend/.env.local` 设置通用的 `VITE_API_PROXY_TARGET`；旧值即使仍存在，也不再被 Vite 配置读取。所有 `VITE_*` 值都会暴露给浏览器，禁止放入数据库连接串、密码、JWT 私钥或 Provider API Key。

本阶段只确立配置规则和安全默认值；一键切换脚本将在环境配置治理验收后单独实现。

## 6. 加载规则与优先级

- `APP_SETTINGS_FILE` 是应用 Settings 环境文件的显式选择器。
- 未设置 `APP_SETTINGS_FILE` 时，Settings 不再自动读取任何名为 `.env` 的文件；只读取当前进程环境变量和代码默认值。
- Pydantic Settings 的默认优先级仍是操作系统进程环境变量高于 env 文件；但 统一的 `run-api.ps1` / `run-worker.ps1` 会在启动子进程前清除 Backend Settings 对应的继承变量，并按 `-Environment dev|e2e` 选择配置，因此这两个入口以 `.env.dev` 为准。直接运行 Python / Alembic 时仍需自行确保进程变量来源明确。
- Docker Compose 不会自动猜测 `.env.local-e2e`；必须始终使用 `--env-file .env.local-e2e`。
- 不要设置全局、永久的 `APP_SETTINGS_FILE`。只由统一 API / Worker 启动脚本在进程内临时设置。

## 7. 安全与旧文件迁移

Git 忽略规则默认忽略所有 `.env` 和 `.env.*` 文件，仅放行以下四份已登记模板：
- `backend/.env.dev.example`
- `.env.local-e2e.example`

在仓库根目录检查私有文件是否被 Git 忽略：

```powershell
git check-ignore -v backend/.env.dev
git check-ignore -v .env.local-e2e
git status --short
```

整理旧配置时，不要直接批量删除或覆盖本机现有 `.env*` 文件。先只列出文件名、大小和修改时间，不打印内容：

```powershell
Get-ChildItem -Force -File -Path . , .\backend -Filter ".env*" |
  Select-Object FullName, Length, LastWriteTime
```

确认用途后再迁移：Dev 配置归并到 `backend/.env.dev`；E2E 配置归并到根目录 `.env.local-e2e`；Test 变量只在测试 PowerShell 会话或 CI 中设置。旧文件确认不再被任何脚本、IDE 或终端使用后，才由开发者自行归档或删除。

不要将任何真实 env 文件上传 GitHub、粘贴到聊天或写入文档。若曾提交真实密钥，应按泄漏处理并轮换，而不是仅删除文件。

## 8. 当前规范

- [x] Dev / E2E 使用统一 API / Worker 启动脚本和显式环境选择器，并隔离继承进程变量。
- [x] E2E Compose 使用根目录私有文件和显式 `--env-file`。
- [x] Frontend 只使用 Vite 公开变量，不承载服务端密钥。
- [x] Frontend API 代理固定到唯一 `127.0.0.1:8000`，不再按 Vite mode 分流。
- [x] Legacy V1 环境模板明确标记为归档用途，不与 V2 配置混用。
- [x] Test 使用独立 `TEST_DATABASE_URL`，不创建额外 env 文件。
- [x] 移除过时的通用 `backend/.env.example`。
- [x] 默认 Settings 不再隐式读取遗留 `.env`。
- [ ] 开发机本地旧文件归并：需在本机列出文件并逐个确认；仓库提交不会自动修改开发机文件。


### Dev API 真实业务数据库读写验收

在 Dev API 已通过 `/health/ready` 后，保持 API 终端运行，另开 PowerShell：

```powershell
Set-Location D:\\MyProject\\GameTest-AI
.\\backend\\.venv\\Scripts\\python.exe .\\backend\\scripts\\dev\\verify_dev_api_business_rw.py
```

脚本通过真实 HTTP API 登录现有 Dev 账号，读取账号的活动组织，在首个活动组织下创建唯一命名的验收项目，执行项目读取、更新及持久化回读，最后通过项目软删除接口清理，并验证删除列表可读。账号密码由终端隐藏输入，不写入文件、命令参数或输出。脚本不会调用 AI Provider，也不会创建组织或修改既有项目。

**数据残留说明：** 项目 API 的每个写操作独立提交事务，无法对完整 HTTP 流程做外层事务回滚。成功验收后会保留一条带 `Dev DB RW Verification` 标记的软删除项目记录，作为验收审计痕迹；不会物理删除记录。若账号没有活动组织，或首个组织不具备 `project.create` 权限，脚本会停止并报告，不会改动既有数据。## 5. Frontend：固定代理到唯一 API

Frontend 只有一个 Vite 开发服务器，API 代理固定为 `http://127.0.0.1:8000`。Dev / E2E 切换只改变 API 和 Worker 进程加载的后端配置，不改变浏览器代理目标；不再配置 `VITE_API_PROXY_TARGET_DEV`、`VITE_API_PROXY_TARGET_E2E` 或通用代理目标。

`VITE_API_BASE_URL=/api/v1` 只定义浏览器请求路径。所有 `VITE_*` 值都会暴露给浏览器，禁止放入数据库连接串、密码、JWT 私钥或 Provider API Key。

## 6. 加载规则与优先级

- `APP_SETTINGS_FILE` 是应用 Settings 环境文件的显式选择器。
- 未设置 `APP_SETTINGS_FILE` 时，Settings 不再自动读取任何名为 `.env` 的文件；只读取当前进程环境变量和代码默认值。
- Pydantic Settings 的默认优先级仍是操作系统进程环境变量高于 env 文件；但 Dev API / Worker 启动脚本会在启动子进程前清除 Backend Settings 对应的继承变量，因此这两个入口以 `.env.dev` 为准。直接运行 Python / Alembic 时仍需自行确保进程变量来源明确。
- Docker Compose 不会自动猜测 `.env.local-e2e`；必须始终使用 `--env-file .env.local-e2e`。
- 不要设置全局、永久的 `APP_SETTINGS_FILE`。只由 Dev 启动脚本在进程内临时设置。

## 7. 安全与旧文件迁移

Git 忽略规则默认忽略所有 `.env` 和 `.env.*` 文件，仅放行以下四份已登记模板：
- `backend/.env.dev.example`
- `.env.local-e2e.example`

在仓库根目录检查私有文件是否被 Git 忽略：

```powershell
git check-ignore -v backend/.env.dev
git check-ignore -v .env.local-e2e
git status --short
```

整理旧配置时，不要直接批量删除或覆盖本机现有 `.env*` 文件。先只列出文件名、大小和修改时间，不打印内容：

```powershell
Get-ChildItem -Force -File -Path . , .\backend -Filter ".env*" |
  Select-Object FullName, Length, LastWriteTime
```

确认用途后再迁移：Dev 配置归并到 `backend/.env.dev`；E2E 配置归并到根目录 `.env.local-e2e`；Test 变量只在测试 PowerShell 会话或 CI 中设置。旧文件确认不再被任何脚本、IDE 或终端使用后，才由开发者自行归档或删除。

不要将任何真实 env 文件上传 GitHub、粘贴到聊天或写入文档。若曾提交真实密钥，应按泄漏处理并轮换，而不是仅删除文件。

## 8. 当前规范

- [x] Dev 私有配置模板与启动脚本使用显式选择器，并隔离继承进程变量。
- [x] E2E Compose 使用根目录私有文件和显式 `--env-file`。
- [x] Frontend 只使用 Vite 公开变量，不承载服务端密钥。
- [x] Frontend Dev / E2E 代理目标按 Vite mode 独立选择，不再读取通用 `VITE_API_PROXY_TARGET`。
- [x] Legacy V1 环境模板明确标记为归档用途，不与 V2 配置混用。
- [x] Test 使用独立 `TEST_DATABASE_URL`，不创建额外 env 文件。
- [x] 移除过时的通用 `backend/.env.example`。
- [x] 默认 Settings 不再隐式读取遗留 `.env`。
- [ ] 开发机本地旧文件归并：需在本机列出文件并逐个确认；仓库提交不会自动修改开发机文件。


### Dev API 真实业务数据库读写验收

在 Dev API 已通过 `/health/ready` 后，保持 API 终端运行，另开 PowerShell：

```powershell
Set-Location D:\\MyProject\\GameTest-AI
.\\backend\\.venv\\Scripts\\python.exe .\\backend\\scripts\\dev\\verify_dev_api_business_rw.py
```

脚本通过真实 HTTP API 登录现有 Dev 账号，读取账号的活动组织，在首个活动组织下创建唯一命名的验收项目，执行项目读取、更新及持久化回读，最后通过项目软删除接口清理，并验证删除列表可读。账号密码由终端隐藏输入，不写入文件、命令参数或输出。脚本不会调用 AI Provider，也不会创建组织或修改既有项目。

**数据残留说明：** 项目 API 的每个写操作独立提交事务，无法对完整 HTTP 流程做外层事务回滚。成功验收后会保留一条带 `Dev DB RW Verification` 标记的软删除项目记录，作为验收审计痕迹；不会物理删除记录。若账号没有活动组织，或首个组织不具备 `project.create` 权限，脚本会停止并报告，不会改动既有数据。
