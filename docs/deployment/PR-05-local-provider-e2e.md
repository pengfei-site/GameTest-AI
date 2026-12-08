# PR-05 本地真实 Provider E2E 环境

本环境用于 PR-05 的真实 Provider 验收。E2E 使用独立 PostgreSQL 数据库和 Runtime 身份，但与 Dev 共用同一套宿主机 API / Worker 程序：API 固定监听 `127.0.0.1:8000`，Worker 通过 `-Environment e2e` 加载 E2E 配置。Compose 不再启动 API 或 Worker。

首次准备 Windows 开发机的 PostgreSQL、Docker Desktop / WSL 2 和代理网络时，请参考 [Windows 本地 PostgreSQL + Docker Compose 环境部署指南](./local-windows-postgresql-docker-setup.md)。环境变量文件规则见 [环境变量文件规范](./environment-files.md)。

## 前置条件

- Docker Engine 与 Docker Compose v2
- Python 3.12+，且已安装 `backend/.venv`
- 一个 DeepSeek API Key（真实请求会产生费用）

## 1. 准备本地环境文件

在仓库根目录执行：

```powershell
Copy-Item .env.local-e2e.example .env.local-e2e
notepad .env.local-e2e
```

至少设置：

- `LOCAL_E2E_POSTGRES_PASSWORD`：E2E Runtime 密码
- `LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD`：仅全新 Docker 数据卷初始化时使用的 Bootstrap 密码
- `LOCAL_E2E_ADMIN_PASSWORD`：独立恢复/维护管理员密码
- `LOCAL_E2E_MIGRATOR_PASSWORD`：Alembic Migrator 密码
- `AUTH_JWT_SECRET`：独立 JWT 签名密钥
- `AI_SECRET_ENCRYPTION_KEY`：Base64 编码且解码后恰好 32 字节的 AES-256 密钥
- `E2E_EMAIL` / `E2E_PASSWORD`：隔离 E2E 数据库中的验收身份
- `DEEPSEEK_API_KEY`：DeepSeek 凭据

不要把真实密钥提交 Git 或粘贴到聊天、Issue、终端命令参数。示例文件中的占位值不能直接用于启动。

## 2. 启动 E2E PostgreSQL、迁移和 ACL

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d --build
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml ps
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml logs --tail=200 postgres migrate runtime-acl
```

Compose 只管理 PostgreSQL、Alembic migration 和一次性 Runtime ACL 初始化：

1. PostgreSQL 健康检查通过；
2. `gametest_e2e_migrator` 登录并以 `gametest_e2e_owner` 执行迁移；
3. `runtime-acl` 应用既有 Runtime ACL，验证 Migrator / Runtime 新连接，锁定 Bootstrap `postgres` LOGIN 并执行目录验证。

数据库默认映射到 `127.0.0.1:55432`。现有 PostgreSQL named volume 保持不变。Compose 不再定义 `api`、`worker` 服务，也不创建第二个 API 端口。

**从旧 Compose 版本迁移时的注意事项：** 旧版 `api` / `worker` 容器可能作为 orphan containers 留在运行状态。不要直接启动新的 E2E Worker，否则会出现两个 Worker 同时消费同一个 E2E 数据库。先检查旧容器状态；确认后再停止旧 API / Worker 容器。停止容器不会删除 PostgreSQL 数据卷。不要使用 `down -v`、`volume prune` 或删除 named volume。

## 3. 启动统一 API 和 Worker

在 PostgreSQL 迁移与 ACL 初始化全部成功后，确认旧 E2E API / Worker 容器已停止。然后打开两个 PowerShell 窗口：

窗口一，启动 API：

```powershell
.\backend\run-api.ps1 -Environment e2e
```

窗口二，启动 Worker：

```powershell
.\backend\run-worker.ps1 -Environment e2e
```

两个脚本都从根目录 `.env.local-e2e` 读取配置，并将 E2E Runtime 用户、密码、数据库名和端口映射组合成宿主机连接串；不会把 Admin / Bootstrap / Migrator 凭据交给 API 或 Worker。API 固定监听 `127.0.0.1:8000`。API 与 Worker 共享 E2E 专属文件目录和同一把 `AI_SECRET_ENCRYPTION_KEY`。

Windows PowerShell 5.1 若提示禁止执行脚本，可在当前 PowerShell 窗口临时执行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force`，关闭窗口后自动失效。启动器会在启动 Python 前切换工作目录到 `backend/`，确保 `uvicorn app.main:app` 与 Worker 的 `app.*` 模块导入不依赖调用者当前目录；进程退出后恢复原目录。启动器也已处理 PowerShell 5.1 原生 stderr 与 `ErrorActionPreference=Stop` 的兼容问题。若 API 启动失败，读取 `backend/var/logs/e2e-api.log` 的最后 100 行；Worker 对应文件为 `backend/var/logs/e2e-worker.log`。不要把 PowerShell 错误格式中的 `+` / `~` 行粘贴到命令行执行。

检查 API：

```powershell
Invoke-WebRequest -Uri "http://127.0.0.1:8000/health/ready" -Method Get
```

API / Worker 日志分别写入：

- `backend/var/logs/e2e-api.log`
- `backend/var/logs/e2e-worker.log`

这两个文件位于本机运行目录，不提交 Git。

## 4. 执行一次真实 DeepSeek E2E

确认统一 API 与 E2E Worker 均已启动后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

脚本使用宿主机 Backend 虚拟环境初始化本地验收用户，再通过唯一 API 完成登录、组织/项目创建、Provider / Model / Prompt 配置、需求文档版本创建和 Analysis Task 提交。它只提交一个真实模型请求，并等待 Worker 完成。

自动验收：

1. AITask 进入 `succeeded`
2. RequirementAnalysis 结果及 source/result SHA-256 已持久化
3. TaskEvent sequence_no 严格递增，且存在成功终态事件
4. 恰好一个成功 AITaskAttempt
5. 对应 OutboxEvent 全部进入 `dispatched`
6. 对应 IdempotencyRecord 恰好一条
7. 宿主机 API / Worker 日志中未出现 DeepSeek API Key

脚本只打印资源 ID、状态和验收结论，不打印密钥或 Provider 原始响应。真实模型调用会产生费用；每次运行预算为一次模型请求。

## 5. 停止服务

分别在 API、Worker 两个 PowerShell 窗口按 `Ctrl+C`。如需停止 E2E PostgreSQL，执行：

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml stop postgres
```

如需停止整个 E2E Compose 项目但保留数据卷：

```powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml down
```

`down` 不删除数据卷。**禁止使用 `down -v`、`docker volume prune` 或手工删除 E2E named volume**，除非用户明确授权销毁数据。

## 安全边界

- API / Worker 只使用 `gametest_e2e` Runtime 身份；迁移只使用 Migrator 并切换到 Owner；Admin / Bootstrap 凭据不得作为应用连接身份。
- E2E 与 Dev 使用不同数据库、Runtime 密码、JWT 密钥、Provider Secret 加密密钥和文件目录。
- DeepSeek API Key 只由宿主机验收脚本读取，通过本机 API 写入加密 Provider Secret；不得写入 API / Worker 环境变量。
- 不要提交 `.env.local-e2e` 或 `backend/var/` 下的本机日志、文件。
- 真实 Provider 成功路径不替代超时、断连、Worker 强杀、租约过期、重复投递和多 Worker 压力验收。

## 历史验收记录

实施记录中已记录 2026-12-03 的一次本地隔离 Compose 环境真实 DeepSeek 正常路径调用。该历史记录证明当时旧运行方式下的一次成功路径，不代表当前统一宿主机 API / Worker 架构已重新验收。新架构通过后，应追加新的日期、分支/HEAD、任务 ID、终态、Attempt、事件顺序、Outbox 终态和日志脱敏结果，不覆盖历史记录。


## 统一 Docker Compose 运行入口（当前规范）

本节取代本文早期“API / Worker 由宿主机启动”及“停止时分别 Ctrl+C”的说明。Dev / E2E 共用 Compose 项目 `gametest-ai-local-e2e`、PostgreSQL 实例、API 服务与 Worker 服务；通过环境切换脚本一次只运行选定环境的 API / Worker。E2E 数据库、角色、ACL、文件目录和密钥仍独立于 Dev。

启动 / 切换到 E2E：

```powershell
.\scripts\switch-environment.ps1 -Environment e2e
```

API / Worker 日志：

```powershell
docker compose --project-name gametest-ai-local-e2e --env-file .env.local-e2e -f docker-compose.local-e2e.yml --profile runtime logs --tail=200 api worker
```

停止 API / Worker 并保留 PostgreSQL：

```powershell
.\scripts\switch-environment.ps1 -Environment e2e -StopOnly
```

`scripts/local_provider_e2e.py` 的密钥脱敏检查读取 Docker API / Worker 容器日志，不再依赖旧的宿主机 `backend/var/logs/e2e-api.log` / `e2e-worker.log`。真实 Provider 调用仍只执行一次模型请求；DeepSeek Key 只由宿主机验收脚本读取并通过 API 写入加密凭据。

切换失败时 API / Worker 保持停止；不得用 `docker compose down -v`、`docker volume prune` 或删除 `gametest-ai-local-e2e-pgdata` 恢复。已提交代码不等于本机验收 PASS；须实际记录 API Ready、E2E Runtime 数据库身份、Worker heartbeat、Task / Attempt / Outbox / Idempotency 结果和容器日志脱敏结果。
