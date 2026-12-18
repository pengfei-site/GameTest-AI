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

脚本使用宿主机 Backend 虚拟环境初始化本地验收用户，再通过唯一 API 完成登录、组织/项目创建、Provider / Model / Prompt 配置、需求文档版本创建和 Analysis Task 提交。脚本提交一个 Analysis Task；需求分析执行器在响应无法解析或不符合严格 Schema 时会反馈错误并重生成，最多产生 3 次 Provider completion 请求。该上限包括首次生成和最多 2 次修正生成；不应把一个 Task 误认为一次模型调用。E2E 模型配置的 `max_tokens` 为 4096，避免较长结构化分析在 1800 tokens 处被截断。

自动验收：

1. AITask 进入 `succeeded`
2. RequirementAnalysis 结果及 source/result SHA-256 已持久化
3. TaskEvent sequence_no 严格递增，且存在成功终态事件
4. 恰好一个成功 AITaskAttempt（Worker 执行 Attempt；内部 Provider completion 请求最多 3 次）
5. 对应 OutboxEvent 全部进入 `dispatched`
6. 对应 IdempotencyRecord 恰好一条
7. Docker API / Worker 容器日志中未出现 DeepSeek API Key

脚本只打印资源 ID、状态和验收结论，不打印密钥或 Provider 原始响应。真实模型调用会产生费用；每次运行最多发出 3 次 Provider completion 请求。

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



## 6. 需求确认工作区真实 API / PostgreSQL 验收

从 2026-12-18 起，`scripts/local_provider_e2e.py` 在真实 Provider 需求分析成功后，继续对同一隔离 E2E 数据库执行需求确认 API 验收：

1. 本地测试需求明确包含一个待确认策略：补发邀请是否创建新 token，以及原邀请是否失效；专用 E2E Prompt 要求生成一个对应问题。
2. 查询 Questions、Generation Readiness 和空的 Resolution Event 历史；确认未解决问题会阻止测试点生成。
3. 通过真实 API 追加 `resolved` 事件，确认事件 revision 递增、历史读取可见。
4. 使用旧 revision 再次提交，必须收到 `409 CLARIFICATION_REVISION_CONFLICT`，且不能追加第二条事件。
5. 再次查询 Readiness，确认阻断解除、revision 更新。
6. 直接查询隔离 PostgreSQL，确认 `question_resolution_events` 恰好一条记录，`requirement_analyses.clarification_revision` 已持久化为 1。

该脚本需要本地隔离 E2E 环境及真实 DeepSeek 凭据，会产生真实 Provider 调用费用。运行方式仍为：

```powershell
python scripts/local_provider_e2e.py
```

脚本结束时会输出 `document_id`、`analysis_id`、`question_id` 等测试资源 ID。脚本 helper 已纳入 Backend CI：3 项单测验证事件 / revision / 409 / readiness 流程与 PostgreSQL 查询检查，且 `py_compile` 语法检查通过；这不代表真实 DeepSeek Provider 脚本已在用户本地执行。只使用 `.env.local-e2e` 中的隔离测试账号和数据；不要对生产需求写入这类测试决策。该脚本验证真实 API / PostgreSQL 持久化，不替代 React Chromium 浏览器 Mock API smoke，也不替代真实后端连接下的 UI 浏览器验收。

### 6.1 React 真实后端浏览器联调（04-D 最终验收）

在同一隔离 E2E 环境完成上述脚本后，另开终端启动前端：

```powershell
cd frontend
npm ci
npm run dev
```

浏览器访问 Vite 地址并使用 `.env.local-e2e` 中的 E2E 账号登录；进入“需求中心”，按脚本输出的 `project_name`、`document_title` 选择项目与需求文档，选择该版本的最新成功分析修订并打开“需求确认工作区”。

验收步骤：

1. 核对问题文本与来源原文；展开确认历史，确认脚本已持久化的第一条 `resolved` 事件可见。
2. 核对 readiness 已放行且 revision 为 1。
3. 在两个独立浏览器标签页打开同一分析，等待两个标签页都加载 revision 1。
4. 在标签页 A 提交一次 `revised` 确认，确认成功后服务端 revision 变为 2。
5. 在仍持有 revision 1 的标签页 B 提交，必须收到 409 提示；页面应自动刷新为 revision 2，不能静默覆盖 A 的确认。
6. 在标签页 B 核对最新事件，再按需重新提交修订；刷新页面后确认历史与 revision 仍由服务端持久化。
7. 确认 readiness 仍由服务端返回，且“开始生成测试点”入口状态与 readiness 一致。

该验收会在隔离 E2E 数据中追加真实确认事件。禁止在生产环境执行；不要把测试确认文本复制到真实需求。



### 6.2 2026-12-18 真实后端浏览器验收结果

- 用户已在本机隔离 E2E 环境成功执行 `python scripts/local_provider_e2e.py`；真实 DeepSeek 分析、确认事件 / revision 持久化、旧 revision 409、readiness 阻断解除及数据库一致性检查均通过。
- 用户随后明确确认第 6.1 节 React 真实后端双标签页浏览器验收通过：revision 1 → 2、旧 revision 冲突返回 409、另一标签页刷新服务端状态、确认历史刷新恢复，以及 readiness / 生成入口一致性均完成验收。
- **结论**：本地真实 Provider / PostgreSQL / API / Worker 与 React 浏览器联调通过，作为 PR-08 / Slice 04-D 关闭证据。该结果不代表 Staging / VPS 部署验收，也不授权在生产环境执行该脚本。
- **数据保留提醒**：E2E PostgreSQL named volume 与 `backend/var/files/local-e2e` 文件仍保留；不得使用 `docker compose down -v` 清理，除非后续明确决定销毁这套 E2E 数据。
