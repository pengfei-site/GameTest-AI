# PR-05 Worker / Dispatcher 运行说明

## 进程职责

API 进程只负责验证权限、冻结执行快照，并在一个 PostgreSQL 事务中写入 RequirementAnalysis、AITask、初始 TaskEvent、OutboxEvent 和 IdempotencyRecord。模型网络请求不在 API 请求或数据库事务中执行。

Worker 与 API 使用同一后端镜像/代码版本，作为独立进程运行：

```bash
cd backend
uv run python -m app.ai_platform.worker_process
```

Worker 进程当前处理 PR-05 的 `requirement_analysis` 任务：领取 queued task、创建 Attempt、按 lease 周期 heartbeat、调用 Provider Adapter、校验 JSON 输出，并在同一事务内更新 RequirementAnalysis、写入问题记录、结束 Attempt、转换 AITask 状态及追加 TaskEvent。

Outbox Dispatcher 独立轮询 pending / lease-expired Outbox，使用 PostgreSQL `pg_notify('gametest_ai_task_ready', ...)` 发出轻量唤醒通知。Worker 通过 PostgreSQL LISTEN 接收唤醒通知，同时保留数据库轮询作为可靠回退，不依赖通知一定送达；监听连接断开时会自动重连。

## 必需配置

API 与 Worker 都需要数据库连接和相同的 SecretStore 解密密钥。Worker 还读取以下配置（环境变量名称由 Settings 字段自动映射为大写）：

| 环境变量 | 默认值 | 说明 |
|---|---:|---|
| `DATABASE_URL` | 必填 | PostgreSQL async URL |
| `AI_SECRET_ENCRYPTION_KEY` | 必填 | Base64 编码的 32-byte AES-256 密钥 |
| `AI_SECRET_ENCRYPTION_KEY_VERSION` | `v1` | 当前密钥版本 |
| `AI_WORKER_ID` | 自动生成 | 稳定的进程标识，建议部署时显式设置 |
| `AI_WORKER_POLL_INTERVAL_SECONDS` | `1` | 无任务时的轮询间隔 |
| `AI_WORKER_HEARTBEAT_INTERVAL_SECONDS` | `25` | Attempt heartbeat 间隔 |
| `AI_WORKER_LEASE_SECONDS` | `90` | Attempt lease 时长 |
| `AI_WORKER_MAX_ATTEMPTS` | `5` | 单任务最大执行次数 |
| `AI_OUTBOX_POLL_INTERVAL_SECONDS` | `1` | Outbox dispatcher 轮询间隔 |

密钥必须由部署 Secret Manager 注入，不写入镜像、代码仓库、日志或任务快照。Provider API Key 由 AES-GCM SecretStore 加密存储；Worker 仅在调用期间解密到内存。部署时先执行 Alembic migration，再启动 API 和 Worker。

Provider Config 的 disabled 状态阻止新任务选用该配置，不会自动撤销已创建任务的冻结执行快照；已排队任务仍可按快照中的 endpoint/model/prompt 执行。凭据在执行时从 SecretStore 读取当前密文，因此生产环境如需立即阻断旧任务，必须通过凭据撤销/轮换流程完成，而不能只依赖禁用 Provider Config。该凭据撤销控制面和自动轮换流程尚未实现。

## 容器 / 进程编排

在容器平台中为 Worker 使用独立 service，命令为：

```bash
uv run python -m app.ai_platform.worker_process
```

建议 API 和 Worker 使用同一镜像 digest、同一 migration 版本、同一数据库和 SecretStore key version。Worker 不应暴露公网 HTTP 端口。可以横向扩容多个 Worker；数据库 `FOR UPDATE SKIP LOCKED` 和 Attempt 部分唯一索引负责并发领取保护。

部署系统应对进程启用自动重启，并向进程发送 SIGTERM 进行优雅停止。Worker 在处理当前任务后退出；若进程被强制终止，Attempt lease 到期后，后续 Worker 会执行过期 lease 回收，并按退避策略重新排队或将任务标记为失败。

## 监控与告警

日志只记录 worker_id、task_id、错误码和进程生命周期信息；禁止记录 Prompt 原文、需求文档内容、Authorization Header、API Key、加密密文或 Provider 原始错误响应。

建议监控以下数据库指标：

```sql
SELECT status, count(*)
FROM ai_tasks
GROUP BY status
ORDER BY status;

SELECT status, count(*)
FROM outbox_events
GROUP BY status
ORDER BY status;

SELECT count(*) AS expired_running_attempts
FROM ai_task_attempts
WHERE status = 'running'
  AND lease_until < now();

SELECT count(*) AS oldest_queued_tasks
FROM ai_tasks
WHERE status = 'queued'
  AND available_at < now() - interval '5 minutes';
```

建议告警：queued backlog 持续增长、最老 queued task 超过业务 SLA、expired running attempts 持续不归零、Outbox failed 数量大于零、Worker heartbeat 长时间未更新、Provider 认证错误或限流错误突增。

## 故障恢复

- **Worker 崩溃 / 节点重启：** Attempt lease 到期；新 Worker 通过 `recover_expired_leases` 关闭旧 Attempt，追加 `task.lease_expired`，并按最大尝试次数决定重新排队或失败。
- **Provider 超时 / 网络错误 / 429 / 5xx：** Adapter 映射为可重试错误；Worker 记录错误码并使用指数退避安排下一次 Attempt。
- **Provider 401 / 403 或请求格式错误：** 作为不可重试失败；检查组织 Provider Config 与凭据轮换，不打印密钥。
- **Outbox 通知丢失：** Worker 继续轮询 PostgreSQL queued task；Outbox dispatcher 对过期 lease 重新投递。
- **任务重复投递：** 任务状态锁、SKIP LOCKED 和 running Attempt 唯一索引阻止同一任务被并发执行；HTTP 创建请求由 IdempotencyRecord 去重。
- **优雅停机：** SIGTERM 设置停止标记；不再领取新任务，当前执行完成后退出。强制终止依靠 lease 恢复。

## 当前边界

本运行入口首期接通 RequirementAnalysis + OpenAI-compatible Chat Completions。尚未接入外部消息代理、Prometheus 指标端点、自动密钥轮换/凭据撤销控制面或多 Provider 专用协议。当前监控依赖结构化日志和 PostgreSQL 查询。生产启用前需配置真实 Provider 凭据，并执行一次端到端调用、故障注入和密钥灾备演练。
