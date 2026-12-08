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
| `DB_POOL_SIZE` | `5` | 每个 API / Worker 进程 SQLAlchemy 连接池基础连接数 |
| `DB_MAX_OVERFLOW` | `10` | 每个进程允许的临时溢出连接数；`0` 表示不允许溢出 |
| `DB_POOL_TIMEOUT_SECONDS` | `30` | 连接池耗尽时，等待连接归还的最长秒数；超时抛出 SQLAlchemy Pool Timeout |
| `AI_SECRET_ENCRYPTION_KEYRING` | 生产推荐必填 | JSON keyring；包含所有仍需读取的版本及 Base64 32-byte keys |
| `AI_SECRET_ENCRYPTION_KEY` | 可选，兼容旧部署 | 单个 Base64 32-byte AES-256 密钥；keyring 未配置时使用 |
| `AI_SECRET_ENCRYPTION_KEY_VERSION` | `v1` | 当前活动写入版本，API 与 Worker 必须一致 |
| `AI_WORKER_ID` | 自动生成 | 稳定的进程标识，建议部署时显式设置 |
| `AI_WORKER_POLL_INTERVAL_SECONDS` | `1` | 无任务时的轮询间隔 |
| `AI_WORKER_HEARTBEAT_INTERVAL_SECONDS` | `25` | Attempt heartbeat 间隔 |
| `AI_WORKER_LEASE_SECONDS` | `90` | Attempt lease 时长 |
| `AI_WORKER_MAX_ATTEMPTS` | `5` | 单任务最大执行次数 |
| `AI_OUTBOX_POLL_INTERVAL_SECONDS` | `1` | Outbox dispatcher 轮询间隔 |
| `AI_WORKER_PROCESS_HEARTBEAT_INTERVAL_SECONDS` | `10` | Worker 进程级心跳写入间隔 |
| `AI_WORKER_PROCESS_HEARTBEAT_STALE_SECONDS` | `45` | 判定 Worker 心跳过期的阈值 |
| `AI_METRICS_TOKEN` | 必填（启用指标端点时） | 内部 Prometheus scrape token；通过 X-Metrics-Token Header 传递 |

密钥必须由部署 Secret Manager 注入，不写入镜像、代码仓库、日志或任务快照。Provider API Key 由 AES-GCM SecretStore 加密存储；Worker 仅在调用期间解密到内存。部署时先执行 Alembic migration，再启动 API 和 Worker。

Provider Config 的 disabled 状态只阻止新任务选用该配置，不会阻止已排队任务按冻结快照执行。独立 credential revoke 会阻止撤销后新开始的 Provider 执行，包括已排队快照；替换 credentials 会清除撤销标记。撤销不能保证中断已发出的 Provider HTTP 请求，也不代替在供应商控制台撤销泄露的 API Key。

## 数据库连接池容量与超时

每个 API / Worker 进程各自创建一个 SQLAlchemy AsyncEngine 和独立连接池。单进程池的最大连接数为：

`DB_POOL_SIZE + DB_MAX_OVERFLOW`

部署容量预算应按所有 API 实例和 Worker 实例分别求和，并额外计入每个 Worker 的 PostgreSQL LISTEN/NOTIFY listener 连接（listener 使用独立 asyncpg 连接，不占 SQLAlchemy Engine pool），以及 migration、监控、管理和灾备连接。不要把单个进程的 pool size 当作整个服务的数据库连接上限；也不要将 `pg_stat_activity` 观测到的连接峰值当作连接池已经饱和的证据。

`DB_POOL_TIMEOUT_SECONDS` 只约束 SQLAlchemy 从本进程连接池获取连接时的等待时间，不是 SQL 执行超时、PostgreSQL statement_timeout 或 TCP 建连超时。池中连接被占满且在该时限内没有归还时，请求会得到 SQLAlchemy Pool Timeout；归还连接后，后续请求可继续复用连接。

已验证的单池饱和测试（Backend CI [#47136147350](https://github.com/pengfei-site/GameTest-AI/actions/runs/47136147350)，45 passed / 2 skipped）使用 `DB_POOL_SIZE=2`、`DB_MAX_OVERFLOW=0`、`DB_POOL_TIMEOUT_SECONDS=1`：持有两个 PostgreSQL 连接后，第三个连接获取请求按预期超时；释放其中一个连接后 `SELECT 1` 成功，测试结束时没有遗留 checked-out connection。

多 Worker 同时故障 Soak [#47137774879](https://github.com/pengfei-site/GameTest-AI/actions/runs/47137774879) 已验证 6 个独立 Worker 中同时强杀 3 个容器时 Task / Attempt / Outbox 的恢复，但它没有同时耗尽 Worker SQLAlchemy 连接池。生产上线前仍需结合实际 API/Worker 副本数、池配置和 PostgreSQL `max_connections` 完成全局连接预算，并另行测试连接池耗尽期间的 Worker 吞吐、尾延迟与故障恢复。

## 多版本 SecretStore 部署与轮换

API 和 Worker 必须部署同一份 `AI_SECRET_ENCRYPTION_KEYRING`，确保所有实例都能读取数据库中仍存在的旧版本密文。keyring 是 JSON 对象，value 为标准 Base64 的 32-byte key；`AI_SECRET_ENCRYPTION_KEY_VERSION` 决定新密文写入的活动版本。旧版单密钥变量仅用于迁移兼容。

建议按以下顺序操作：

1. 先将旧 key + 新 key 的完整 keyring 部署到全部 API / Worker，活动版本暂不切换。
2. 排空旧进程，确认没有旧版配置实例仍可写入凭据。
3. 所有实例统一切换活动版本并滚动重启。
4. 执行 `uv run python -m app.ai_platform.rotate_secrets --batch-size 100 --dry-run`，确认旧密文均可解密并记录待轮换数量。
5. 备份数据库并确认恢复路径后，执行同一命令去掉 `--dry-run`。每批事务提交后可中断、可重跑；损坏或缺少旧 key 的记录会使操作 fail closed。
6. 再执行 dry-run，期望待轮换数量为 0；完成 Provider E2E 与数据库备份恢复核验后，才可从运行时 keyring 移除旧 key。
7. 旧 key 的销毁必须遵循独立密钥保管策略，不得由应用轮换命令自动销毁。

命令仅输出轮换数量，不打印 Provider 明文、密文或 key material。dry-run 会执行解密/重加密验证并回滚数据库，不会修改 envelope。

## Provider Credential 紧急撤销

使用组织管理权限调用：

```http
POST /api/v1/organizations/{org_id}/ai/providers/{provider_config_id}/credentials/revoke
Authorization: Bearer <access-token>
Content-Type: application/json

{"reason":"suspected credential exposure"}
```

撤销状态持久化于 Provider Config，包含时间、操作用户和可选原因。撤销会阻止后续所有 Provider 执行，包括此前已排队任务的冻结快照；Provider disabled 则仍只阻止新任务选择，两者语义不同。重新提交 credentials 会清除撤销标记并恢复可执行状态。

撤销只能阻止撤销状态提交后新开始的执行；已在途 HTTP 请求可能继续完成，供应商侧旧 API Key 也不会因此自动失效。凭据泄露时应同时在供应商控制台撤销旧 Key。当前尚无供应商侧自动撤销 API、审批流或独立审计日志。

## 容器 / 进程编排

在容器平台中为 Worker 使用独立 service，命令为：

```bash
uv run python -m app.ai_platform.worker_process
```

建议 API 和 Worker 使用同一镜像 digest、同一 migration 版本、同一数据库和相同的完整 SecretStore keyring / active key version。Worker 不应暴露公网 HTTP 端口。可以横向扩容多个 Worker；数据库 `FOR UPDATE SKIP LOCKED` 和 Attempt 部分唯一索引负责并发领取保护。

部署系统应对进程启用自动重启，并向进程发送 SIGTERM 进行优雅停止。Worker 在处理当前任务后退出；若进程被强制终止，Attempt lease 到期后，后续 Worker 会执行过期 lease 回收，并按退避策略重新排队或将任务标记为失败。Outbox Dispatcher 在 claim 后被强制终止时，已提交的 Outbox lease 到期后由后续 Dispatcher 恢复领取，领取次数受 max_attempts 上限约束。

## 监控与告警

日志只记录 worker_id、task_id、错误码和进程生命周期信息；禁止记录 Prompt 原文、需求文档内容、Authorization Header、API Key、加密密文或 Provider 原始错误响应。

建议通过 Prometheus 抓取内部指标端点，并结合以下 SQL 手工排障：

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

端点导出 `gametest_ai_tasks`（task_type/status）、`gametest_ai_outbox_events`（status）、`gametest_ai_oldest_queued_task_age_seconds`、`gametest_ai_expired_attempt_leases`、`gametest_ai_revoked_provider_credentials`、`gametest_ai_worker_up` 和 `gametest_ai_worker_last_seen_timestamp_seconds`。Worker 进程级心跳持久化于 `ai_worker_heartbeats`，与 Attempt heartbeat 分开；SIGTERM 时会在当前任务 drain 完成后标记 stopped，强杀时保留最后心跳并由 stale 阈值判定 down。

建议告警：queued backlog 持续增长、最老 queued task 超过业务 SLA、expired running attempts 持续不归零、Outbox failed 数量大于零、Worker up=0、Provider 认证错误或限流错误突增。Prometheus Server、告警规则和通知渠道仍需在部署环境配置。

## Outbox 投递次数、Lease 恢复与并发语义

Outbox Dispatcher 的 attempt_count 以领取次数（claim）计数，而不是仅统计 Publisher 抛出普通异常的次数。Dispatcher 成功领取并提交 dispatching 状态与 lease 后，即使进程在发布前退出，该次领取仍计入次数。lease 到期后重新领取会继续累计。

- 领取条件要求 attempt_count < max_attempts；过期 lease 只在 lease_until IS NOT NULL AND lease_until <= now() 时参与恢复。
- 达到最大领取次数的待恢复记录不再重新领取，而是转为 failed，清空 lease_until，设置 last_error = MAX_ATTEMPTS_EXCEEDED。
- 若关联 AITask 仍为 queued，同一数据库事务将其置为 failed，设置 error_code = OUTBOX_DELIVERY_FAILED，并追加 task.dispatch_failed TaskEvent。若任务已离开 queued，不覆盖任务现有状态。
- 每次 claim 先提交 lease，再在数据库事务之外调用 Publisher；网络/消息发布过程不持有数据库行锁或长事务。
- 多 Dispatcher 使用 FOR UPDATE SKIP LOCKED 领取：已被其他事务锁定的行会被跳过；已提交且未过期的活动 lease 也不会被第二个 Dispatcher 再次领取。发布仍是至少一次语义，消费者/Worker 仍须依赖任务状态、Attempt 唯一约束和业务幂等保护重复投递。

当前 PostgreSQL 集成测试在 backend/tests/test_ai_tasks.py 的 test_task_creation_idempotency_and_append_only_event_sequence 中包含两类验证：
1. 进程中断模拟：Publisher 在 claim 后抛出 SystemExit，模拟进程退出而不经过普通 Exception 重试分支；测试推进 lease 过期并重复领取，验证达到 max_attempts=2 后后续 dispatch 不再领取，Outbox、queued AITask 和 TaskEvent 均进入约定终态。
2. 并发 Dispatcher：先持有 Outbox 行锁验证 SKIP LOCKED，再让第一个 Dispatcher 在发布阶段暂停、第二个 Dispatcher 并发领取，验证活动 lease 阻止重复领取；最终只发布一次，Outbox attempt_count=1、状态为 dispatched 且 lease 清空。

上述两个场景是集成在同一个 pytest 测试函数中的子场景，并非两个独立测试 nodeid。CI 每轮 pytest 汇总为 38 项，不能将子场景数当作 pytest 用例总数。
## 故障恢复

- **Worker 崩溃 / 节点重启：** Attempt lease 到期；新 Worker 通过 `recover_expired_leases` 关闭旧 Attempt，追加 `task.lease_expired`，并按最大尝试次数决定重新排队或失败。
- **Docker Worker 容器强杀与替换：** Backend CI 已真实启动 worker_process 容器，在 Provider 请求阻塞时 SIGKILL，再启动相同 Worker ID 的替代容器；验证 Attempt lease 回收、任务重新排队、retry Outbox 和优雅停止。测试通过父进程推进数据库 lease 时间模拟过期，没有等待完整 lease 周期，见下方 E2E 记录。
- **PostgreSQL LISTEN/NOTIFY listener 断线：** listener 注册 asyncpg termination callback，同时等待连接终止与进程停止事件；服务端主动终止 backend 后进入重连循环。application_name 在 LISTEN 订阅成功后设置，可从 pg_stat_activity 定位已就绪连接。CI 已验证 listener PID 变化、重连后的真实 Outbox NOTIFY 唤醒 Worker，以及重复 NOTIFY 不创建第二个 Attempt。
- **Provider 超时 / 网络错误 / 429 / 5xx：** Adapter 映射为可重试错误；Worker 记录错误码并使用指数退避安排下一次 Attempt。
- **Provider 401 / 403 或请求格式错误：** 作为不可重试失败；检查组织 Provider Config 与凭据轮换，不打印密钥。
- **Outbox 通知丢失：** Worker 继续轮询 PostgreSQL queued task；Outbox dispatcher 对过期 lease 重新投递。lease 过期后的重新领取仍计入 attempt_count，不会重置投递次数。
- **Outbox Dispatcher 在 claim 后崩溃：** claim 已提交的次数保留；lease 到期后可重新领取，达到 max_attempts 后 Outbox 转为 failed，若关联任务仍为 queued 则任务失败并追加 task.dispatch_failed，不再无限重领。
- **多个 Dispatcher 同时运行：** FOR UPDATE SKIP LOCKED 跳过被其他事务锁定的行；已提交的活动 lease 阻止第二个 Dispatcher 再次领取。Publisher 在事务外执行，不能把网络请求放进数据库事务。
- **任务重复投递：** 任务状态锁、SKIP LOCKED 和 running Attempt 唯一索引阻止同一任务被并发执行；HTTP 创建请求由 IdempotencyRecord 去重。
- **优雅停机：** SIGTERM 设置停止标记；不再领取新任务，当前执行完成后退出。强制终止依靠 lease 恢复。

## 当前边界

本运行入口首期接通 RequirementAnalysis + OpenAI-compatible Chat Completions。尚未接入外部消息代理、Prometheus Server/告警规则、供应商侧自动撤销 API 或多 Provider 专用协议。生产启用前需配置真实 Provider 凭据，并执行端到端调用、故障注入和密钥灾备演练。

## 故障恢复状态矩阵（2026-12-03）

下表区分 Outbox 投递状态、AITask 执行状态、Attempt 执行状态和客户端 SSE 状态。它们是独立生命周期，不能用一个“任务失败”概括所有故障。

| 故障 / 触发条件 | OutboxEvent | AITask | AITaskAttempt | 恢复动作 / 证据边界 |
|---|---|---|---|---|
| NOTIFY 丢失或 LISTEN 连接断开 | 保持 pending/dispatching，按自身 lease 规则处理 | queued 不变 | 尚未领取时不存在新 Attempt | Listener 自动重连；Worker DB polling 补偿；Dispatcher 仍独立轮询 Outbox。通知不承担持久化 |
| Dispatcher 在 claim 提交前退出 | claim 未提交，原状态不变 | queued | 不变 | 后续 Dispatcher 正常 claim；不消耗已提交 claim 次数 |
| Dispatcher 在 claim 提交后、Publisher 前退出 | dispatching，保留 attempt_count 与 lease_until | queued | 不变 | lease 到期后重领；该次 claim 已计数 |
| Publisher 可重试错误 | 清 lease，按退避更新 next_attempt_at；达到上限则 failed | queued，等待重投；耗尽时若仍 queued 则 failed | 不变 | 至少一次投递；失败次数上限以 claim 计数，终态写 task.dispatch_failed |
| Publisher 成功 | dispatched，记录 dispatched_at 并清理 lease | queued，等待 Worker claim | 不变 | NOTIFY 仅唤醒 Worker；Worker 也可通过 polling 发现任务 |
| Publisher 提交 NOTIFY 后 Dispatcher 崩溃 | 保持 dispatching，attempt_count 已增加，lease 保留 | listener 可能已唤醒 Worker，状态 queued/running 取决于 claim 时序 | 可能尚无 Attempt，或已有唯一 running Attempt | Outbox lease 到期后新 Dispatcher 至少一次重发；真实 listener 收到重复通知，Worker 依赖任务状态与 Attempt 唯一约束保持幂等；CI #47099053124 已覆盖组合链路 |
| Worker claim 任务后进程崩溃 / 心跳停止 | 通常已 dispatched；不承担 Attempt 恢复 | running 或 cancel_requested，等待 lease 回收 | running，heartbeat/lease 过期 | 新 Worker recover_expired_leases；关闭旧 Attempt，追加 task.lease_expired，按 max_attempts 决定重排或失败 |
| Provider 超时、网络错误、429 / 5xx | 由 Worker 创建 retry Outbox（如适用） | 先回到 queued 并设置 available_at；超过上限转 failed | 当前 Attempt failed | 指数退避；新重试创建新 Attempt；不覆盖历史 |
| Provider 401/403、无效请求或不可重试响应 | 不再安排重试投递（已投递记录保持历史状态） | failed | failed | 记录稳定错误码和脱敏错误信息；不记录 Provider 原始响应或密钥 |
| 用户取消 queued 任务 | 尚未投递的 Outbox 被抑制/取消后续投递 | cancelled | 无活动 Attempt | 同事务完成状态与 task.cancelled 事件；后续 Dispatcher 不应执行该任务 |
| 用户取消 running 任务 | 已投递 Outbox 保留历史事实 | cancel_requested，进入协作式停止 | 当前 Attempt 在安全检查点结束为 cancelled | Provider HTTP 请求可能无法即时中止；结果按取消语义处理，不保证供应商侧停止计费 |
| SSE 客户端断线 / 浏览器关闭 | 不变 | 不变 | 不变 | 任务继续运行；客户端以 Last-Event-ID 重新连接并从持久化 TaskEvent 补读 |
| API 进程重启 | 不变 | 不变 | 不变 | SSE 连接重建；任务与事件从 PostgreSQL 恢复，不依赖 API 内存 |

### 状态矩阵的使用规则

1. Outbox failed 不等同于所有任务均失败：只有关联 AITask 仍为 queued 时，Dispatcher 才同步将任务置为 failed 并追加 task.dispatch_failed；若任务已离开 queued，不覆盖其既有状态。
2. Attempt failed 不必然意味着 AITask failed：可重试错误会结束当前 Attempt、安排新 Attempt 并使任务重新 queued。
3. Attempt lease 到期与 Outbox lease 到期是两个独立回收器：前者恢复执行权，后者恢复投递权。
4. cancel_requested 是请求态，不是终态；SSE 断线不是取消请求。
5. 当前 CI 覆盖 Dispatcher claim 后进程中断模拟、lease 最大次数、SKIP LOCKED 与活动 lease 并发保护；另有 OS 子进程实际 claim 后 SIGKILL，以及 Docker Worker 容器强杀/替换、PostgreSQL listener 断线/重连、真实 Outbox 通知唤醒、Dispatcher 在 NOTIFY 提交后崩溃、Outbox lease 到期重发和 listener 重复通知幂等的联合 E2E（#47099053124）。Attempt lease 完整真实等待和自动回收已由 #47101274521 覆盖；Outbox lease 到期仍通过父进程推进数据库时间模拟，未等待完整 Outbox lease 周期。12 Worker × 120 轮 / 1440 Task 的同进程高并发基线已由 Backend CI #47106100841 验证；6 个独立 Docker Worker / OS 进程持续 600 秒的 Soak 已由 Worker Docker Soak #47112964974 验证（2400 Task 全成功、一个活动 Worker 容器 SIGKILL 后替换恢复）。资源饱和/饱和期间吞吐和生产监控平台联调仍未完成。



## 多 OS 进程 / 多 Docker Worker 600 秒 Soak（2026-12-03）

Worker Docker Soak [#47112964974](https://github.com/pengfei-site/GameTest-AI/actions/runs/47112964974) success，直接验证代码 HEAD `89de777f5565b15c3e0da5876c842b9e11e4ae30`；Backend CI #47112964823 同 SHA success。测试文件为 `backend/tests/test_worker_docker_soak.py::test_multi_process_multi_container_worker_soak`。

- 6 个独立 Docker 容器各运行一个 Worker OS 进程；启动门槛要求 6 个进程 heartbeat active 且 6 个 PostgreSQL LISTEN 会话就绪。
- 600 秒持续到达窗口，共创建 2400 Task（4.00 tasks/s）；Mock Provider 单请求延迟 0.35 秒。
- 中途 SIGKILL 一个正在执行 Attempt 的 Worker 容器，并以相同 Worker ID 启动替代容器；旧 Attempt lease 到期回收，retry Attempt 完成。
- 最终 2400/2400 Task succeeded、0 failed、0 queued/running；2401 Outbox 全部 dispatched；Attempt 共 2401（2400 succeeded、1 failed），符合一次强杀恢复重试。
- Claim latency P95/P99 196/247 ms；端到端 P95 579 ms；DB 连接峰值 25。Artifact `worker-docker-soak-47112964974` 保存 120 组 Docker stats 和 20 组 DB connection samples。
- 资源采样单容器 CPU 平均约 2.85%、最高 26.38%，内存最高约 69.56 MiB；未触发资源饱和，不能据此声明容量上限或饱和期间吞吐已验收。
- **边界：** 该证据覆盖多 OS 进程、多 Docker 副本、持续负载及单 Worker 故障替换；Provider 为 Mock 服务。Outbox lease 完整周期仍未真实等待，生产监控/真实 Provider/SSE 长连接负载仍未完成。

## 完整 Attempt lease timeout 与 Docker Worker 自动恢复 E2E（2026-12-03）

Backend CI [#47101274521](https://github.com/pengfei-site/GameTest-AI/actions/runs/47101274521) success。workflow 触发 SHA `11fc2e7a9b89b704ad68b0c6ad949b34addc23a6`；CI 自动格式化提交 `3c9fd1768b928696018fb4468fb40be1bdeb4ac3` 后，在格式化后的工作树执行检查和测试。Ruff format/check、Ruff、mypy、Alembic 空库 upgrade/重复 upgrade/check 全通过；主测试集 43 passed / 1 skipped；Docker E2E 1 passed in 41.84s。

测试文件：`backend/tests/test_worker_docker_recovery.py`。

1. Worker 正在 Mock Provider 阻塞请求中时，Docker 对容器发送 SIGKILL，确认退出码 137。
2. 不更新、不回拨旧 Attempt 的 `heartbeat_at` 或 `lease_until`；从 PostgreSQL 读取原始 `lease_until`，并确认此时数据库 `now()` 尚未达到租约截止时间。
3. 立即启动相同 Worker ID 的替代容器，poll interval 设为 0.25 秒。测试持续通过 PostgreSQL 比较 `lease_until <= now()`；在尚未到期时，断言 AITask 仍为 running、旧 Attempt 仍为 running、没有 `task.lease_expired` 事件，也没有 retry Outbox。
4. 数据库时钟确认 lease 到期后，等待替代 Worker 的 `recover_expired_leases()` 周期运行，验证旧 Attempt 变为 failed / `WORKER_LEASE_EXPIRED`，AITask 回到 queued，追加 `task.lease_expired`，创建 `task.retry.1` pending Outbox，Worker process heartbeat 为 active。
5. 替代容器随后通过 SIGTERM graceful stop，heartbeat 标记为 stopped。

**验收边界：** Attempt lease 的完整 30 秒配置周期已真实等待，不通过时间回拨模拟；恢复轮询本身存在至多一个恢复间隔的延迟。该测试仍保留同一 E2E 中 Dispatcher 发布后崩溃、Outbox lease 重发、真实 LISTEN/NOTIFY 重复通知及 Worker 幂等领取场景。Outbox lease 到期仍通过推进数据库时间模拟，尚未实际等待完整 Outbox lease 周期。

## OS 进程强杀验证记录（2026-12-03）

Backend CI #47089702582 已通过 OS 子进程级 Worker 崩溃测试：子进程独立连接 PostgreSQL 并 claim 指定 AITask，父进程确认 task_id / attempt_id 后 SIGKILL 子进程；父进程将 Attempt heartbeat_at / lease_until 回拨为过期，再执行 recover_expired_leases。验证 Attempt 进入 failed / WORKER_LEASE_EXPIRED、AITask 回到 queued、追加 task.lease_expired 并创建 task.retry.1 Outbox。

同一 CI 还验证 Worker 进程 heartbeat 在 SIGKILL 后保持最后 active 记录，由 stale 阈值导出 worker_up=0。后续 Docker Worker 容器替换恢复 E2E 已在 #47093206117 / #47094222326 验证；实际等待完整 lease 秒数和多副本高并发恢复仍未完成。

## 多 Worker 并发领取测试（2026-12-03）

Backend CI #47090328503 新增两组 PostgreSQL 并发测试：

1. 8 个 Worker 同时竞争同一个 queued AITask，只有一个 Worker 成功创建 running Attempt，其余均未领取成功。
2. 8 个 Worker 并行领取 8 个独立 AITask，所有 task_id 唯一覆盖，每个任务仅创建一个 Attempt。

该结果验证小规模并发正确性，不代表高吞吐压力、长时间 soak、多容器编排或生产容量验收。

## Outbox 重复发布后的 Worker 幂等领取验证（2026-12-03）

Backend CI #47090878635 在 PostgreSQL 集成测试中通过测试 Publisher 模拟 Dispatcher 已发布通知、但在更新 Outbox dispatched 状态前进程崩溃。Outbox lease 到期后再次发布同一 task_id，Worker 第二次 claim 因任务已处于 running 而返回 None；最终 Outbox attempt_count=2 / dispatched，AITask 仅有一个 Attempt。

该测试验证 at-least-once 重复发布下的数据库领取幂等；真实 listener 断线/重连、Outbox 通知唤醒和重复 NOTIFY 已在 #47094222326 覆盖。两者的组合现已由下方 Docker E2E #47099053124 覆盖。


### Dispatcher 发布后崩溃 + Outbox lease 到期重发 + 真实 listener 联合 E2E（2026-12-03）

Backend CI [#47099053124](https://github.com/pengfei-site/GameTest-AI/actions/runs/47099053124) success，精确验证代码 SHA `67244d9aff86a784e7c61ed445312c2262f41615`；Ruff format/check、Ruff、mypy、Alembic 空库升级/重复升级/check 均通过，主测试集 43 passed / 1 skipped，Docker E2E 1 passed in 12.39s。

测试文件：`backend/tests/test_worker_docker_recovery.py`。

1. 启动生产 Worker 容器，listener 连接真实 PostgreSQL 并完成 LISTEN 订阅；Worker 的 Outbox polling 暂设为 60 秒，避免其内部 Dispatcher 与故障注入进程竞争。
2. 创建 queued AITask，由独立 Dispatcher 容器执行真实 `OutboxDispatcher` + `PostgresNotifyPublisher`。
3. 第一次 Dispatcher 已提交 Outbox dispatching lease，Publisher 将 `pg_notify` 事务提交后，测试 Publisher 立即调用 `os._exit(86)`。因此进程退出发生在通知提交之后、Outbox dispatched 更新之前。断言 Outbox 仍为 dispatching / attempt_count=1。
4. 真实 listener 收到通知并唤醒 Worker；Mock Provider 阻塞请求，数据库确认 AITask running 且只有一个 running Attempt。
5. 测试将 Outbox lease_until 推进到过去时间，第二个独立 Dispatcher 容器重新 claim 并再次提交相同 task_id 的 NOTIFY，随后将 Outbox 标记 dispatched、清空 lease；断言 attempt_count=2、状态 dispatched，任务仍只有一个 Attempt。
6. 第二次通知由同一真实 listener 接收；任务已经 running，重复唤醒不创建第二个 Attempt。
7. 随后继续执行 Worker 容器 SIGKILL、Attempt lease 时间推进、同 Worker ID 替代容器恢复和 graceful stop 验证。

**边界：** Dispatcher 崩溃、Outbox lease 重发和真实 listener 重复通知已在同一 Docker E2E 组合验证；测试通过推进数据库时间模拟 Outbox lease 到期，后续 Worker Attempt lease 也通过推进时间模拟过期，仍未实际等待完整 lease timeout。


## Docker Worker + PostgreSQL LISTEN/NOTIFY 联合故障恢复 E2E（2026-12-03）

首次 Docker 容器强杀/替换恢复测试由 Backend CI [#47093206117](https://github.com/pengfei-site/GameTest-AI/actions/runs/47093206117) 通过（1 passed in 4.45s）。随后 Backend CI [#47094222326](https://github.com/pengfei-site/GameTest-AI/actions/runs/47094222326) 将 PostgreSQL listener 故障注入纳入同一 Docker E2E（1 passed in 10.25s）。

测试文件：backend/tests/test_worker_docker_recovery.py。

测试步骤：

1. 构建后端镜像，并在独立 PostgreSQL 数据库中应用全部 Alembic migrations。
2. 启动生产入口 app.ai_platform.worker_process；Worker 暂无任务，使用 60 秒 polling interval 等待通知。
3. 从 pg_stat_activity 定位 listener backend PID，调用 pg_terminate_backend 主动终止连接；listener 检测 termination event，等待重连，并在新连接完成 LISTEN 订阅后设置 application_name。测试确认新的 backend PID 已出现。
4. 创建 queued RequirementAnalysis AITask，由独立 Dispatcher 容器发布 PostgreSQL NOTIFY；第一次发布提交后立即强杀 Dispatcher，真实 Worker listener 收到通知并领取任务。
5. Mock Provider 收到请求后阻塞；对 Worker 容器执行 SIGKILL，确认 Docker exit code 为 137。
6. 父进程将 Attempt heartbeat_at / lease_until 推进到过去时间，模拟 lease 已过期。
7. 启动使用相同 AI_WORKER_ID 的替代容器，验证 recover_expired_leases 自动将旧 Attempt 标记为 failed / WORKER_LEASE_EXPIRED，将 AITask 重新置为 queued，追加 task.lease_expired 并创建 task.retry.1 pending Outbox。
8. 对替代容器执行 SIGTERM，验证进程心跳最终标记为 stopped。

**边界：** 该测试真实覆盖 Docker 容器强杀/替换、PostgreSQL listener server-side termination/重连、Dispatcher 在 NOTIFY 提交后崩溃、Outbox lease 到期重发、真实 listener 收到重复 NOTIFY 且 Worker 不创建第二个 Attempt。此历史 CI 版本通过数据库时间推进模拟 Outbox 和 Attempt lease 过期；Attempt lease 的真实完整等待已由后续 CI #47101274521 覆盖，Outbox lease 仍未真实等待完整周期。

## 多 Worker 高并发压力 / soak 基线（2026-12-03）

测试文件：`backend/tests/test_worker_stress.py`。

- 12 个独立 `AITaskWorker` 实例，各自使用独立数据库 Session。
- 120 轮同步并发 claim / finish，每轮 12 个 Worker 均完成领取后才允许进入 finish；全部 Worker 完成本轮后进入下一轮。
- 总计 1440 个 Task；每个 Worker 完成 120 个 Task。
- 断言全部 Task / Attempt 均为 succeeded；每个 Task 恰好一个 Attempt、一个初始 Outbox，TaskEvent sequence_no 为 1、2、3，且 12 个 Worker 均参与。
- 测试任务按 task_id 显式分配，避免同一测试数据库中其他用例遗留的同类型 queued Task 混入统计；同一 Task 被多个 Worker 竞争的 SKIP LOCKED 正确性仍由既有 8 Worker 并发测试覆盖。

**CI 证据：** Backend CI [#47106100841](https://github.com/pengfei-site/GameTest-AI/actions/runs/47106100841)，success，直接验证代码 SHA `bcc32084f4701f72484d6ecaebc2ac99d8af911a`。主测试集 44 passed / 1 skipped；压力阶段 18.04 秒完成 1440 Task，吞吐 79.84 tasks/s。Ruff format/check、Ruff、mypy、Alembic upgrade/重复 upgrade/check 和 Docker Worker recovery E2E 均通过。

**边界：** 这是同一 pytest 进程内的 12 个 Worker 实例并发压力基线，不是 12 个独立 OS 进程或 Docker 容器；claim/finish 测试不执行真实 Provider 网络请求。多进程/多容器长时间 soak 与 CPU/内存资源饱和、故障期间吞吐已由 #47112964974 和 #47124097376 验证；数据库连接池饱和、生产容量和生产监控平台仍需单独验收。


## CPU / 内存资源饱和与故障期间吞吐专项（2026-12-03）

测试实现位于 `backend/tests/test_worker_docker_soak.py`，由 `worker-docker-soak.yml` 的 push 路径触发：

- 6 个独立 Docker Worker / OS 进程，共享 PostgreSQL。
- 每个 Worker 容器限制 0.75 CPU、512 MiB memory / swap；在同一容器 cgroup 内启动独立 CPU 压力进程，并分配及触碰 320 MiB 内存，避免只对宿主机施压。
- 持续负载 300 秒，任务到达间隔 500 ms，Mock Provider 延迟 350 ms；周期性采集 Docker stats 和 PostgreSQL 活跃连接数。
- 中途选择一个真实 running Attempt，对其所属 Worker 容器执行 SIGKILL，移除并以相同 Worker ID 替换；不手动修改 Attempt lease，等待真实 lease 到期、旧 Attempt 回收和新 Attempt 成功。
- 输出健康窗口吞吐、故障窗口吞吐（排除故障任务自身）、故障恢复耗时、claim / end-to-end P50/P95/P99、CPU quota 利用率、memory 峰值、DB 连接峰值及任务 / Attempt / Outbox 终态。

首轮 Worker Docker Soak #47120572219 因压力子进程命令语法错误而未形成资源饱和证据；虽然任务和 Outbox 功能链路成功，但内存峰值仅 13.63%，仅保留为故障恢复功能基线。修正压力进程后，#47121838245 达到 CPU 高负载目标（CPU quota 利用率约 95.4%），但内存峰值仅 39.20%。随后修正 CPU quota 利用率公式，并将内存压力提高至 320 MiB、内存阈值提高至 70%；#47124090296 使用旧 128 MiB workflow 配置，未达到内存阈值，不作为高内存验收证据。

**最终验收：** Worker Docker Soak [#47124097376](https://github.com/pengfei-site/GameTest-AI/actions/runs/47124097376) success，head_sha=`986f151981dd85a77cd4cdd84d25495611b73372`。6 Worker × 300 秒，CPU quota 利用率峰值 96.24%（Docker stats CPU 峰值 72.18%，每容器 0.75 CPU），内存峰值 76.81%（320 MiB pressure allocation / 512 MiB limit），均超过 70% 验收阈值。600/600 Task succeeded、601/601 Outbox dispatched、0 failed / pending / dispatching；Attempt 601（600 succeeded、1 failed，失败 Attempt 对应被强杀 Worker，后续新 Attempt 成功）；Worker 容器强杀替换恢复 40.342 秒。健康窗口吞吐 1.96 tasks/s，故障窗口吞吐 2.11 tasks/s；Claim P50/P95/P99 为 74/157/201 ms，E2E P95 为 626 ms；DB connection peak 25。日志未检出 OOM / out-of-memory / memory cgroup 关键字。Backend CI [#47124090370](https://github.com/pengfei-site/GameTest-AI/actions/runs/47124090370) 同样 success，代码 SHA=`4626927ed99ee2a8c5eac6ff7e02ecff87ba1994`。

**结论与边界：** CPU / 内存双资源高压及资源压力期间单 Worker 故障恢复吞吐专项通过。该结论不代表数据库连接池已饱和（本次峰值 25），也不代表生产容量、真实 Provider 或生产监控平台验收完成。


## Windows 双 Worker 同时强杀与持续负载 Soak（2026-12-08）

用户本地 Windows Docker 环境执行 `backend/tests/test_worker_docker_soak.py::test_multi_process_multi_container_worker_soak`，命令为 `python -m pytest tests/test_worker_docker_soak.py -s`；结果 **3 passed in 75.14s**。该次运行使用 2 个独立 Worker Docker 容器、60 秒持续到达窗口、0.75 CPU / 512 MiB 容器限制及每 Worker 320 MiB 内存压力。

- 任务到达速率 4.03 tasks/s；创建 242 个 Task，242/242 succeeded，0 failed，最终 queued/running 为 0。
- 两个 Worker 容器在 Provider 请求同时阻塞时被强杀；注入记录包含 2 个不同 Worker ID 和 2 个不同 Attempt ID。Attempt failed 2、succeeded 242、total 244；Lease expired events 2。替代 Worker 成功启动并接管恢复，最长恢复时间 37.816 秒。
- Outbox 244/244 dispatched，0 failed，pending/dispatching 为 0；Provider requests 244；Worker heartbeat active 2 / total 2；PostgreSQL 连接峰值 13。
- 完成速率 3.50 tasks/s；健康窗口吞吐 3.87 tasks/s，故障窗口吞吐（排除恢复任务）3.20 tasks/s；Claim latency P50/P95/P99 为 1.007 / 3.717 / 3.995 秒，端到端 P95 为 4.153 秒。
- CPU 峰值 75.15%（0.75 CPU 配额利用率 100.2%）；内存峰值 80.21%（512 MiB 限制）。该次结果是 Windows 双容器 / 60 秒 profile，不与 CI 的 6 Worker / 300 秒 profile 混为一组指标。

**GitHub CI 交叉验证：** Worker Docker Soak [#48047603054](https://github.com/pengfei-site/GameTest-AI/actions/runs/48047603054) success，执行 head SHA `c015ade2c8b42083ab2c95893830418efa5af62c`；Backend CI [#48047602997](https://github.com/pengfei-site/GameTest-AI/actions/runs/48047602997) 与 Shell Script Line Endings [#48047603225](https://github.com/pengfei-site/GameTest-AI/actions/runs/48047603225) 同为 success。Worker Docker Soak 的数据库迁移、Worker 镜像构建、持续多容器 Soak、指标 Artifact 上传和容器清理步骤全部成功。CI 使用 workflow 默认 6 Worker / 300 秒配置；此处只记录 workflow 通过，不将本地 Windows 的指标套用到 CI。

**结论与边界：** 本地 Windows 双 Worker 同时强杀、Attempt Lease 恢复、替代 Worker 接管、任务最终成功和 Outbox drain 均通过；对应 Linux CI 多容器 Soak 也通过。该证据不代表 PostgreSQL 全局 max_connections 耗尽与 Worker 故障的组合场景已通过，也不代表真实 Provider、生产监控或生产容量验收完成。PR-05 第 6 节中全局连接容量组合 Soak 等遗留边界保持不变。
