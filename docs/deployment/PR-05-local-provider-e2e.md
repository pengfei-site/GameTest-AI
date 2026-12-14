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

脚本使用宿主机 Backend 虚拟环境初始化本地验收用户，再通过唯一 API 完成登录、组织/项目创建、Provider / Model 配置、需求文档版本创建和 Requirement Analysis Task 提交。需求分析 Prompt 会要求输出 Generation 1.0 所需的 `business_rules`、`design_intents`、`design_risks` 三类来源数组；本地脚本随后从正式代码资产加载 TestPoint Generation 1.0 Prompt、变量 Schema 和输出 Schema，创建独立的 `test-point-generation-1` Profile。新 Prompt 首次创建保持禁用，脚本仅显式启用本次隔离组织下的独立 Profile，不修改 `default`。

脚本依次提交两次真实模型请求并等待 Worker 完成：

1. Requirement Analysis（Schema 1.0 输入路径，输出包含 Generation 1.0 所需的三类来源数组）
2. TestPoint Generation 1.0（独立 `test-point-generation-1` Profile）

自动验收：

1. 两个 AITask 均进入 `succeeded`
2. RequirementAnalysis 结果及 source/result SHA-256 已持久化
3. TestPoint 任务快照冻结独立 Profile、`output_schema_version=1.0`、System Prompt 版本及 SHA-256
4. TestPoint 批次保留完整 `modules`、`test_points`、`coverage_summary`
5. TestPoint 单点 JSONB、版本历史及批次/详情/版本 API 读回内容一致
6. 两个任务的 TaskEvent sequence_no 严格递增，且存在成功终态事件
7. 每个任务恰好一个成功 AITaskAttempt，对应 OutboxEvent 全部进入 `dispatched`
8. 两个任务各自对应的 IdempotencyRecord 恰好一条
9. Docker API / Worker 容器日志中未出现 DeepSeek API Key

脚本只打印资源 ID、状态和验收结论，不打印密钥或 Provider 原始响应。真实模型调用会产生费用；每次运行预算为两次模型请求。

## 4.1 复用既有需求分析，只验收 TestPoint Generation 1.0

如果 RequirementAnalysis 已经成功，但完整脚本在 TestPoint 阶段之前中断，不要重新运行完整脚本：完整脚本会再次创建组织、项目并提交新的需求分析模型请求。应使用单阶段续跑脚本：

```powershell
python scripts/local_test_point_provider_e2e.py
```

脚本默认指向本轮隔离 E2E 记录；也可以通过 `--organization-id`、`--project-id`、`--analysis-id` 和 `--template-id` 显式指定其他已存在记录。它使用 `.env.local-e2e` 中的 E2E 登录身份和 DeepSeek Key，不初始化或创建用户、组织、项目、Provider、Model、需求文档或 RequirementAnalysis。

提交真实请求前，脚本会只读核验：
1. RequirementAnalysis 及其 AITask 均成功，分析仍为当前版本，Schema 为 1.0，来源数组存在且包含业务规则；
2. 原模型配置仍启用，Provider 状态为 active；
3. 现有独立 Prompt 的模板正文、变量 Schema、输出 Schema 与当前正式代码资产完全一致，且 PromptVersion 为 1；
4. 当前 Analysis 尚无 TestPoint Generation Batch；
5. API 登录、需求分析哈希和 Generation Readiness 均通过。

核验通过后，脚本只启用该组织的 `test-point-generation-1` Profile，创建一个批次并提交**一次**真实模型请求。它继续检查 Worker 终态、Attempt / Outbox / Idempotency、任务快照、TaskEvent、批次集合、单点内容、详情及版本历史 API 读回，并检查 API / Worker 日志没有泄漏 DeepSeek Key。若 Prompt 契约不一致、已有批次或任一前置条件不满足，脚本会停止，不提交模型请求。脚本不会修改 Legacy `default` Profile，也不会重新执行需求分析。

真实模型请求会产生费用。单阶段脚本预算为一次请求；不要在同一 Analysis 上重复运行。若运行中断，先检查是否已经创建批次或任务，再决定后续处理，不要直接重跑。

## 5. 停止 E2E API / Worker

只停止 API / Worker，保留 PostgreSQL、Dev / E2E 数据库和 named volume：

```powershell
.\scripts\switch-environment.ps1 -Environment e2e -StopOnly
```

禁止使用 `docker compose down -v`、`docker volume prune` 或手工删除 `gametest-ai-local-e2e-pgdata`。不要通过 `down` 停止共享 PostgreSQL，因为 Dev 数据库也位于同一实例。

## 真实 Provider JSON 响应失败诊断

TestPoint Executor 在模型正文无法解析为 JSON 时，会将以下结构化诊断写入现有 AITask / AITaskAttempt 错误消息：

- `finish_reason`：Provider 返回的结束原因；缺失时记录为 `unknown`。若值为 `length`，可作为输出达到长度上限的证据。
- `response_chars`：模型正文字符数。
- `json_error_pos`、`json_error_line`、`json_error_column`：JSON 解码器报告的错误位置。

诊断不保存或输出模型原始正文、API Key 或完整请求内容，不新增数据库字段，也不改变任务重试策略。通过 `diagnostic_stage` 区分两个失败层：

- `provider_response_envelope_invalid`：HTTP 成功后，Provider 响应无法解析为兼容的 Chat Completions envelope，或缺少有效的 choices / message / content。
- `model_content_invalid_json`：Adapter 已成功提取 assistant 正文，但正文无法通过 JSON 解码。

两类错误仍使用既有错误码 `PROVIDER_INVALID_RESPONSE`，保持 API / Task 错误码兼容；诊断阶段写入安全错误消息。Executor 阶段另记录 `finish_reason`、响应字符数和 JSON 解析位置。诊断阶段可直接判断失败发生在哪一层，但不能单独证明 Prompt 或模型配置存在问题。

自动化测试分别覆盖 Provider envelope 解析失败与模型正文 JSON 解析失败，并断言异常消息不包含上游响应正文、模型正文或凭据。部署该改动后，只有新发生的失败会带有诊断阶段；既有失败任务不会被回填，也不需要重跑真实模型请求。

## TestPoint Generation 1.0 工程定向验收记录

### 2026-12-14：本地 PostgreSQL 定向测试

在本地 `gametest_ai_test` 数据库、`gametest_test` 测试身份下，执行以下完整定向测试集合：

```powershell
.\.venv\Scripts\python.exe -m pytest `
    tests/test_test_point_executor.py `
    tests/test_test_point_v1_validator.py `
    tests/test_test_point_result_writer.py `
    tests/test_test_point_api_integration.py `
    -q -s
```

结果：**46 passed in 7.85s**。

覆盖范围：
- Executor：Prompt 模板变量替换、冻结上下文、Provider 响应解析、Generation 1.0 分流及安全 JSON 失败诊断；
- Generation 1.0 Validator：来源引用、覆盖关系、冻结上下文完整性、重复/相似测试点处理；
- ResultWriter：批次状态推进、测试点与版本写入、完整集合保存、失败/取消及非法结果拒绝；
- PostgreSQL HTTP 集成：Readiness、Generation 1.0 生成链路、专属 Worker Runtime、Validator 聚合、结果读回及版本化编辑流程。

本轮使用自动化测试中的 Mock Provider，不调用真实 DeepSeek，不产生真实模型请求费用。该结果证明当前定向工程测试集合通过，不代表真实 Provider 输出质量已验收。

### 真实 Provider 问题状态

2026-12-14 的真实 TestPoint Generation 1.0 请求曾返回 `PROVIDER_INVALID_RESPONSE`（模型正文不是合法 JSON）。后续已加入安全诊断字段（见上文“真实 Provider JSON 响应失败诊断”），但尚未通过新的真实请求取得 `finish_reason` 等现场诊断值。因此，JSON 失败的具体原因仍未确定；在明确原因前，不应仅凭推测修改 Prompt 或模型参数，也不应重复调用真实模型。

## 安全边界

- API / Worker 只使用 `gametest_e2e` Runtime 身份；迁移只使用 Migrator 并切换到 Owner；Admin / Bootstrap 凭据不得作为应用连接身份。
- E2E 与 Dev 使用不同数据库、Runtime 密码、JWT 密钥、Provider Secret 加密密钥和文件目录。
- DeepSeek API Key 只由宿主机验收脚本读取，通过本机 API 写入加密 Provider Secret；不得写入 API / Worker 环境变量。
- 不要提交 `.env.local-e2e` 或 `backend/var/` 下的本机日志、文件。
- 真实 Provider 成功路径不替代超时、断连、Worker 强杀、租约过期、重复投递和多 Worker 压力验收。

## 历史验收记录

实施记录中已记录 2026-12-03 的一次本地隔离 Compose 环境真实 DeepSeek 正常路径调用。该历史记录证明当时旧运行方式下的一次成功路径，不代表当前统一宿主机 API / Worker 架构已重新验收。新架构通过后，应追加新的日期、分支/HEAD、任务 ID、终态、Attempt、事件顺序、Outbox 终态和日志脱敏结果，不覆盖历史记录。

