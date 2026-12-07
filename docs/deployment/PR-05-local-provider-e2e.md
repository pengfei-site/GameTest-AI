# PR-05 本地真实 Provider E2E 环境

本环境只用于 PR-05 的真实 Provider 验收。它创建独立 PostgreSQL 数据卷、API、Worker 和文件卷，不连接任何共享或生产数据库，也不修改正式部署配置。

首次在 Windows 开发机上准备 PostgreSQL、Docker Desktop / WSL 2 和代理网络时，请先参考 [Windows 本地 PostgreSQL + Docker Compose 环境部署指南](./local-windows-postgresql-docker-setup.md)。本文继续说明 PR-05 隔离 E2E 环境的配置、启动、迁移和真实 Provider 验收流程。

## 前置条件

本地 Dev / Test / E2E 环境变量文件的唯一命名与加载规则见 [环境变量文件规范](./environment-files.md)。本文中的 E2E 配置固定使用仓库根目录 `.env.local-e2e`，必须通过 Compose `--env-file` 显式加载。

- Docker Engine 与 Docker Compose v2
- 可访问 Docker Hub / GHCR 和 PyPI
- 一个 DeepSeek API Key
- Python 3.12+（只用于运行宿主机验收脚本；脚本本身仅使用标准库）

## 1. 准备本地环境文件

在仓库根目录执行：

```bash
cp .env.local-e2e.example .env.local-e2e
```

编辑 `.env.local-e2e`，至少设置：

- `LOCAL_E2E_POSTGRES_PASSWORD`：应用 Runtime 密码（建议使用 URL-safe 随机值）
- `LOCAL_E2E_POSTGRES_BOOTSTRAP_PASSWORD`：仅用于全新 Docker 数据卷初始化的 Bootstrap 密码
- `LOCAL_E2E_ADMIN_PASSWORD`：独立恢复/维护管理员密码
- `LOCAL_E2E_MIGRATOR_PASSWORD`：Alembic Migrator 密码
- `AUTH_JWT_SECRET`：独立 JWT 签名密钥
- `AI_SECRET_ENCRYPTION_KEY`：Base64 编码且解码后恰好 32 字节的 AES-256 密钥
- `E2E_EMAIL` / `E2E_PASSWORD`：本地临时 E2E 身份；脚本会在隔离数据库中自动创建该身份（若不存在）
- `DEEPSEEK_API_KEY`：DeepSeek 凭据

可用以下命令分别生成数据库密码和随机密钥：

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

不要将真实密钥提交到 Git，也不要把 API Key 粘贴到聊天、Issue 或日志中。示例文件中的占位值不能直接用于启动。

## 2. 启动隔离环境并执行迁移

```bash
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d --build
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml ps
```

Compose 会按顺序等待 PostgreSQL 健康检查，由 `gametest_e2e_migrator` 登录并通过 `DATABASE_MIGRATION_ROLE=gametest_e2e_owner` 执行 `alembic upgrade head`，随后由独立 `runtime-acl` 一次性服务应用 33 表 Runtime ACL、验证 Migrator/Runtime 的新连接、锁定 Bootstrap `postgres` 的 LOGIN 并执行目录验证，全部通过后才启动 API 和 Worker。API / Worker 使用非超级用户 `gametest_e2e`；Admin 和 Bootstrap 凭据不会进入 API / Worker 容器。全新数据卷的角色初始化脚本只在 PostgreSQL 数据目录第一次初始化时执行，不会改动已存在的 named volume。API 只绑定到本机回环地址，默认地址为 `http://127.0.0.1:18000`；PostgreSQL 默认映射到 `127.0.0.1:55432`。

检查 API：

```bash
curl --fail http://127.0.0.1:18000/health/live
```

Windows PowerShell 用户请注意：Windows PowerShell 中的 `curl` 默认是 `Invoke-WebRequest` 的别名，并不是真正的 curl；直接执行上面的 `curl --fail ...` 可能出现参数绑定错误。可任选以下方式检查：

```powershell
# 使用 PowerShell 原生命令
Invoke-WebRequest -Uri "http://127.0.0.1:18000/health/live" -Method Get

# 或明确调用 curl.exe（需已安装）
curl.exe --fail http://127.0.0.1:18000/health/live
```

后续文档中的 `curl` 命令在 Windows PowerShell 下也应使用 `curl.exe`，或改用对应的 PowerShell 命令；不要把 PowerShell 的 `curl` 别名误认为 curl 可执行程序。

## 3. 执行一次真实 DeepSeek E2E

```bash
python scripts/local_provider_e2e.py
```

脚本通过现有 HTTP API 完成登录、组织/项目创建、Provider/Model/Prompt 配置、需求文档版本创建和 Analysis Task 提交。它只提交一个真实模型请求，设置单次 Attempt 上限，并等待 Worker 完成。

自动验收内容：

1. AITask 进入 `succeeded`
2. RequirementAnalysis 结果及 source/result SHA-256 已持久化
3. TaskEvent sequence_no 严格递增，且存在成功终态事件
4. 恰好一个成功 AITaskAttempt
5. 对应 OutboxEvent 全部进入 `dispatched`
6. 对应 IdempotencyRecord 恰好一条
7. API / Worker 容器日志中未出现 DeepSeek API Key

脚本只打印资源 ID、状态和验收结论，不打印密钥或 Provider 原始响应。真实模型调用会产生费用；每次运行预算为一次模型请求。重复运行会创建新的隔离测试资源和新的单次调用。

## 4. 查看日志与停止环境

```bash
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml logs --tail=200 api worker
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml down
```

如需销毁本地数据库和文件数据卷（不可恢复）：

```bash
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml down -v
```

`down` 不删除卷；`down -v` 会删除本地 E2E PostgreSQL 和文件卷。请勿对其他 Compose 项目或正式环境执行带 `-v` 的清理命令。

## 安全边界与限制

- 不要把 `DATABASE_URL` 指向正式或共享数据库。
- API / Worker 只使用 Runtime 凭据；Alembic 只使用 Migrator 凭据并切换到 Owner；Admin / Bootstrap 凭据不得作为应用连接身份。
- 不要提交 `.env.local-e2e`；该文件由仓库忽略规则排除。
- DeepSeek 凭据仅由宿主机脚本读取，并通过本机 API 写入加密 Provider Secret；Worker 执行时解密。Compose 不会把 `DEEPSEEK_API_KEY`、`E2E_EMAIL` 或 `E2E_PASSWORD` 注入 API / Worker 容器；本地测试身份初始化通过标准输入向隔离 API 容器执行。
- 本阶段只做真实 Provider 成功路径验收。超时、断连、Worker 强制退出、租约过期和重复投递等故障注入属于后续阶段。
- 若 Docker 镜像构建、迁移或容器启动失败，先解决环境问题；不要跳过迁移或直接连接其他数据库。

## 验收记录与边界校准（2026-12-03）

实施记录已记录一次本地隔离 Compose 环境中的真实 DeepSeek 正常路径调用：HTTP 200；RequirementAnalysis AITask succeeded；Attempt 1 succeeded；TaskEvent 为 task.queued → task.started → task.succeeded；分析结果与 SHA-256 持久化；Outbox dispatched。详细结论和限制见 docs/implementation/PR-05-AI平台与异步任务建设记录.md 的“本地真实 Provider E2E 运行记录”。

该记录仅证明一次本地真实 Provider 成功路径，不证明本地 E2E 在当前 HEAD 上已重新执行，也不证明生产环境验收完成。每次执行应保留运行日期、分支/HEAD、Compose 镜像或代码版本、Provider（不得记录凭据）、任务 ID、终态、Attempt、事件顺序、Outbox 终态和日志脱敏检查结果。

当前未形成可作为持续集成门禁的真实 Provider E2E（CI 不应依赖真实密钥）；真实请求仍由受控本地/部署环境人工触发。超时、断连、Provider 认证/限流、Worker 强杀、容器重启、凭据撤销/轮换和多 Worker 压力属于额外验收场景，不得由成功路径代替。
