# PR-05 本地真实 Provider E2E 环境

本环境用于 PR-05 的真实 Provider 验收。Dev / E2E 共用单一 Docker Compose 项目、PostgreSQL 实例、API 容器和 Worker 容器；E2E 使用独立数据库、Runtime 身份、密钥与文件目录。通过环境切换脚本确保任一时刻只有选定环境的 API / Worker 运行。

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

## 2. 启动或切换到 E2E

在仓库根目录执行：

```powershell
.\scripts\switch-environment.ps1 -Environment e2e
```

切换器按顺序执行：检查私有配置和目标身份；拒绝仍运行的旧宿主机 API / Worker；停止当前 Compose API / Worker；等待 PostgreSQL healthy；执行数据库只读预检、Alembic migration 和 E2E Runtime ACL / catalog 验收；最后重建唯一 API / Worker，并检查 API Ready 与 Worker active heartbeat。

API 固定映射到 `127.0.0.1:8000`，容器内通过 `postgres:5432` 连接数据库。Compose 项目名固定为 `gametest-ai-local`，既有 PostgreSQL named volume 固定为 `gametest-ai-local-e2e-pgdata`，Compose 将其声明为 `external: true`，明确复用旧项目创建的现存卷。切换不重建 PostgreSQL、不删除数据库或卷。

## 3. 检查运行态与日志

API Ready：

```powershell
Invoke-WebRequest -Uri "http://127.0.0.1:8000/health/ready" -Method Get
```

Compose 状态与容器日志：

```powershell
docker compose --project-name gametest-ai-local --env-file .env.local-e2e -f docker-compose.local-e2e.yml --profile runtime ps
docker compose --project-name gametest-ai-local --env-file .env.local-e2e -f docker-compose.local-e2e.yml --profile runtime logs --tail=200 api worker
```

API 与 Worker 使用 `gametest_e2e` Runtime 身份、E2E 专属文件目录 `backend/var/files/local-e2e` 和同一把 `AI_SECRET_ENCRYPTION_KEY`。DeepSeek Key 不注入容器环境变量。

## 4. 执行一次真实 DeepSeek E2E

确认统一 API 与 E2E Worker 均已启动后，在仓库根目录执行：

```powershell
python scripts/local_provider_e2e.py
```

脚本使用宿主机 Backend 虚拟环境初始化本地验收用户，并从 Backend 包读取不可变的 Requirement Analysis V2 Prompt / JSON Schema 契约。随后通过唯一 API 完成登录、组织/项目创建、Provider / Model 配置、组织级 V2 Analysis Prompt 与 `default` TestPoint Generation Prompt 创建、需求文档版本创建、V2 Analysis Task 和 TestPoint Generation Task 提交。

本脚本显式提交 `analysis_schema_version=2.0`，不修改全局 Prompt、默认分析版本或历史 V1 数据。TestPoint Prompt 以当前 E2E Organization 的 `generation_profile=default` 注册，不会成为其他组织的默认配置。若 V2 Analysis 产生任何澄清问题，脚本立即停止并要求先由需求责任人作出真实决策；不会自动回答或绕过 `UNRESOLVED_QUESTIONS` 门禁。

自动验收：

1. V2 RequirementAnalysis AITask 进入 `succeeded`，Analysis 的 schema version 为 `2.0`
2. RequirementAnalysis 结果及 source/result SHA-256 与原始文档版本一致
3. V2 Analysis 未产生未处理 Question，Readiness 明确允许生成
4. TestPoint Generation AITask 与 Batch 均进入 `succeeded`
5. Batch 冻结 `context_schema_version=2.0` 与 context SHA-256
6. Validator 结果为 `passed` 或 `passed_with_warnings`，error_count 为 0
7. 至少生成一个 TestPoint，且每条 confirmed business rule 均被生成结果覆盖
8. 两条 Task 的 TaskEvent sequence_no 均严格递增，且各自存在成功终态事件
9. 两条 Task 各有恰好一个成功 AITaskAttempt、全部 OutboxEvent 均为 `dispatched`，各自 IdempotencyRecord 恰好一条
10. Docker API / Worker 容器日志中未出现 DeepSeek API Key

脚本只打印资源 ID、状态和验收结论，不打印密钥或 Provider 原始响应。真实模型调用会产生费用；每次运行预算为两次模型请求（一次 V2 需求分析、一次 TestPoint 生成）。

## 5. 停止 E2E API / Worker

只停止 API / Worker，保留 PostgreSQL、Dev / E2E 数据库和 named volume：

```powershell
.\scripts\switch-environment.ps1 -Environment e2e -StopOnly
```

禁止使用 `docker compose down -v`、`docker volume prune` 或手工删除 `gametest-ai-local-e2e-pgdata`。不要通过 `down` 停止共享 PostgreSQL，因为 Dev 数据库也位于同一实例。

## 安全边界

- API / Worker 只使用 `gametest_e2e` Runtime 身份；迁移只使用 Migrator 并切换到 Owner；Admin / Bootstrap 凭据不得作为应用连接身份。
- E2E 与 Dev 使用不同数据库、Runtime 密码、JWT 密钥、Provider Secret 加密密钥和文件目录。
- DeepSeek API Key 只由宿主机验收脚本读取，通过本机 API 写入加密 Provider Secret；不得写入 API / Worker 环境变量。
- 不要提交 `.env.local-e2e` 或 `backend/var/` 下的本机日志、文件。
- 真实 Provider 成功路径不替代超时、断连、Worker 强杀、租约过期、重复投递和多 Worker 压力验收。

## 历史验收记录

实施记录中已记录 2026-12-03 的一次本地隔离 Compose 环境真实 DeepSeek 正常路径调用。该历史记录证明当时旧运行方式下的一次成功路径，不代表当前统一宿主机 API / Worker 架构已重新验收。新架构通过后，应追加新的日期、分支/HEAD、任务 ID、终态、Attempt、事件顺序、Outbox 终态和日志脱敏结果，不覆盖历史记录。

