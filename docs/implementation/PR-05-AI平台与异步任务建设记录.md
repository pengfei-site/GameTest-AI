# PR-05：AI Platform / Async Tasks 实施记录

- 阶段：G5
- 状态：**进行中，不得关闭**。基础后端功能与主要 CI / 多 Worker 验证已完成；当前进入 **G6 剩余测试点与 MVP 交付推进**。先完成少量后端边界验证，再打通前端 + PostgreSQL + Worker + 真实 Provider 的 MVP Demo 闭环；全局连接容量组合 Soak、生产监控联调、生产密钥轮换/灾备、Provider 生产级验收和 SSE 容量增强按 PR 交付计划后置推进。既有代码与测试证据保留，不重复验收已通过项目，不将延期事项记为完成。
- 目标分支：`refactor/v2.0.0-architecture`
- 启动 HEAD：`636779304ac0cda39954f9db771828471a4aebd7`
- 最新 Backend CI：[#47140339315](https://github.com/pengfei-site/GameTest-AI/actions/runs/47140339315)，success，head_sha=95f7ccc0fcc9b80f447982af450dd68f916de006；45 passed / 2 skipped，包含 PostgreSQL 连接池饱和测试；Docker Worker Recovery E2E 1 passed。连接池专项首次通过记录为 #47136147350
- CPU 高负载 / 故障吞吐 Worker Docker Soak：[#47121838245](https://github.com/pengfei-site/GameTest-AI/actions/runs/47121838245)，success，head_sha=66fb57d9d3680147b9d9f51c6a3de6d032eac617；内存峰值 39.20%，未达到高内存阈值
- CPU / 内存双资源压力 Worker Docker Soak：[#47124097376](https://github.com/pengfei-site/GameTest-AI/actions/runs/47124097376)，success，head_sha=986f151981dd85a77cd4cdd84d25495611b73372；6 Worker × 300 秒，320 MiB / Worker 压力内存，CPU quota 利用率峰值 96.24%、内存峰值 76.81%，600/600 Task 成功、601/601 Outbox dispatched，故障恢复 40.342 秒
- 既有 600 秒多进程基线 Worker Docker Soak：[#47112964974](https://github.com/pengfei-site/GameTest-AI/actions/runs/47112964974)，success；6 个独立 Docker Worker 持续 600 秒、2400 Task 全成功，包含一次活动 Worker SIGKILL 与替换恢复
- 本轮新增 Worker 模型注册、Outbox Lease 崩溃恢复上限、多 Dispatcher 并发领取，以及 Docker Worker 容器强杀/替换、PostgreSQL listener 断线重连、Dispatcher 发布后崩溃与 Outbox lease 到期重发联合验证；历史 CI 与精确 SHA 见第 5 节
- OpenAPI Contract CI：[#47085193961](https://github.com/pengfei-site/GameTest-AI/actions/runs/47085193961)，success，验证 SHA `4e4adc9e56a478551f0ea5a8800fbb77eed283cd`
- Backend CI #47140339315 success，验证 SHA=95f7ccc0fcc9b80f447982af450dd68f916de006；多 Worker 同时故障 Soak #47137774879 的 head_sha=621a76699b3b20f3d30ed877870c84a3f6bdc6a0。两项 workflow 的 SHA 不同：Backend CI 覆盖最新代码/配置提交，Docker Soak 覆盖同时故障测试代码与 workflow；此后本记录还有 docs-only 更新，当前 HEAD 以实时分支查询为准。
- 文档提交与代码验证 SHA 分开记录；最新文档 HEAD 以实时 Git 分支查询为准，不把 docs-only 提交误记为代码 CI 验证
- 2026-12-03 后续实现新增 keyring 装载、批量凭据重加密、Provider 凭据撤销控制面与 0011 migration，以及 Worker 进程心跳、Token 保护的 Prometheus 指标端点与 0012 migration；新增 OS 子进程 SIGKILL 后 Attempt lease 回收、8 Worker 同任务竞争、8 Worker 并行领取、Outbox 重复发布后的 Worker 单次 claim，以及 Docker Worker + PostgreSQL LISTEN/NOTIFY + Dispatcher 崩溃重发联合故障恢复 E2E。Backend CI #47099053124 success，直接验证 SHA `67244d9aff86a784e7c61ed445312c2262f41615`：主测试集 43 passed / 1 skipped，Docker E2E 1 passed in 12.39s。OpenAPI Contract CI #47085193961 success，验证 SHA `4e4adc9e56a478551f0ea5a8800fbb77eed283cd`。本文件后续 docs-only 更新不改变代码验证 SHA；不得将代码 CI 误称为对文档提交本身的 CI 验收。
- 关联决策：ADR-020；PR-04 澄清并发语义见 ADR-019

## 1. 阶段目标

建设 Provider/Model/Prompt 配置、异步 AI Task、Attempt/Event、Outbox、幂等与 Worker；将真实 AI 分析任务接入 PR-04 RequirementAnalysis，并保留需求澄清的既有不变量。

### 1.1 当前交付策略：MVP Demo 优先

当前阶段不再以完成全部生产级增强专项作为启动 MVP 的前置条件。优先交付一条可真实运行、可向用户演示、可重复验证的最小业务闭环；PR-05 仍保持进行中，MVP Demo 达成不等于 PR-05 阶段关闭。

**MVP Demo 目标闭环**
1. 用户完成登录并在租户/项目权限范围内进入业务流程。
2. 用户提交需求内容，系统持久化需求及分析任务，并返回可查询的任务标识。
3. API 将任务可靠写入 PostgreSQL；独立 Worker 领取任务并调用已配置的真实 AI Provider。
4. 用户能够查看任务状态、成功分析结果或明确的失败信息；任务状态与结果在服务重启后仍可从数据库恢复。
5. 对可重试失败保留现有 Attempt / retry 语义；不得通过简化 MVP 破坏幂等、租户隔离或需求澄清 P0 门禁。

**MVP 验收边界**
- 必须验证：目标演示环境的真实 Provider 凭据可用、一次成功分析闭环可完成；至少覆盖 Provider 认证失败或超时等基本错误呈现；API、Worker、PostgreSQL 和前端能按文档启动并完成一次端到端演示。
- 最小部署可先采用单 API + 单 Worker；数据库连接池沿用明确配置并按实例数计算基本预算，不要求先完成多副本全局耗尽 Soak。不得将示例副本数或连接池配置写成已验证的生产容量承诺。
- 可采用健康检查、结构化日志和基础运行说明作为首版运维能力；完整 Prometheus Server / 告警通知联调不是 MVP Demo 的阻塞项。
- SecretStore 必须安全注入当前有效密钥并保证 API / Worker 配置一致；多实例滚动轮换、旧 key 移除和灾备恢复演练属于后续生产增强。
- 现有 SSE 首版可用于演示；断线恢复、长连接回收和高并发容量专项可后置。若演示环境的 SSE 不稳定，可先采用现有任务查询 API 展示状态，不得改变 Worker 通知与 SSE 通道相互独立的架构边界。
- Outbox / Attempt 已有恢复测试继续作为现有可靠性证据；完整 Outbox lease 周期真实等待可后置，但不得把时间推进模拟描述为真实周期验收。
- MVP Demo 只证明指定演示环境中的最小业务闭环，不代表生产容量、安全运营、灾备或 SLA 验收完成。

**范围控制规则**
- 当前只实施阻塞上述闭环的缺口；不因追求更高并发、更完整监控或生产灾备而扩展当前切片。
- 不删除或覆盖既有测试、设计决策和未完成记录；延期事项统一留在第 6 节，并明确标记为“**MVP 后增强**”。
- 每次代码/测试/部署变更仍按既有文档同步纪律更新第 4、5、6、7、8 节及受影响文档；本策略不改变总计划第 12 节的交接要求。

## 2. 已确认决策

1. SecretStore 统一接口；首期应用级 AES-256-GCM；32-byte 主密钥由部署环境注入，不入库、不提交、不记录日志；后续可替换云 Secret Manager。
2. 已发布 Prompt Version 不可变；更新创建新版本。
3. 任务创建时冻结模型/Provider/Prompt 的执行参数快照。
4. TaskEvent append-only、task 维度单调序号；状态变更和事件同事务。
5. Attempt 每次重试独立留痕；Outbox 与任务创建同事务；Dispatcher 至少一次投递。
6. 幂等作用域为 organization + actor + endpoint + key；同键不同请求摘要返回冲突；唯一约束由 IdempotencyRecord 承担，不以 organization + key 对 AITask 单独唯一。
7. Task 状态遵循契约：queued、running、succeeded、partial、failed、cancel_requested、cancelled。
8. Worker 使用 PostgreSQL SKIP LOCKED、lease/heartbeat 与超时回收。
9. PR-04 的 reopen、clarification revision 和分析版本隔离语义不变。

## 3. 实施范围

- AI Provider catalog / organization Provider Config / Model Config
- SecretStore 协议与 AES-GCM adapter
- Prompt Template / immutable Prompt Version
- AITask / Attempt / Event / Outbox / Idempotency
- Worker claim、lease、heartbeat、retry、cancel、dispatcher
- PR-04 AI nullable refs 的外键集成及真实异步需求分析流程
- API、OpenAPI、数据库迁移、单元/集成/并发/契约测试
- 配置、密钥部署、Worker 运行和故障恢复文档

## 4. 已交付

### 4.1 SecretStore

- `backend/app/ai_platform/secrets.py`：`SecretStore` Protocol、`AESGCMSecretStore`、`create_secret_store`。
- AES-256-GCM；每次加密使用随机 96-bit nonce。
- envelope 包含格式版本、key version、nonce、ciphertext/tag。
- 调用方提供 AAD，绑定组织、Provider 配置 ID 和 secret name。
- 只接受 32-byte key；环境变量使用标准 Base64。
- 缺少/非法密钥 fail closed；密文篡改、AAD 不匹配、未知 key version 统一失败，不回退明文。
- Settings 支持通过 `AI_SECRET_ENCRYPTION_KEYRING` 装载多版本 keyring，并由 `AI_SECRET_ENCRYPTION_KEY_VERSION` 指定活动写入版本；保留单密钥兼容路径。生产轮换与旧 key 移除仍需运维演练。
- 配置项：`AI_SECRET_ENCRYPTION_KEY`、`AI_SECRET_ENCRYPTION_KEY_VERSION`。
- 新增 `cryptography>=44,<47` 运行依赖，CI 自动更新 `uv.lock` 和 requirements 导出。

### 4.2 AI 配置模型与迁移

- `backend/app/ai_platform/models.py`：
  - AIProviderCatalog
  - AIProviderConfig
  - AIModelConfig
  - PromptTemplate
  - PromptVersion
- Migration：`backend/alembic/versions/0007_ai_config.py`。
- `backend/alembic/env.py` 已显式导入 AI Platform ORM。
- Provider Config 的 credential 字段只存 SecretStore 加密 envelope，不存明文。
- Model Config 使用 (provider_config_id, organization_id) 复合 FK，阻止跨租户引用。
- Prompt Template 支持系统模板与组织模板，分别使用部分唯一索引。
- Prompt Version 通过 PostgreSQL trigger 禁止 UPDATE/DELETE；修改必须新增版本。
- Catalog 首期 seed 一个 OpenAI-compatible adapter 类型；Provider 网络 Adapter 见 4.5，组织配置 API 见 4.4。



### 4.3 AITask / Attempt / Event / Outbox / Idempotency 与 Worker

- 新增 Migration：`backend/alembic/versions/0008_ai_tasks.py`。
- `backend/app/ai_platform/models.py` 新增：
  - `AITask`：组织/项目范围、业务引用、模型与 Prompt 引用、执行快照、状态、进度、取消字段和 `available_at`。
  - `AITaskAttempt`：每次执行独立记录 worker_id、heartbeat_at、lease_until；数据库部分唯一索引保证每个 task 最多一个 running Attempt。
  - `AITaskEvent`：task 维度 bigint sequence_no 唯一；PostgreSQL trigger 禁止 UPDATE/DELETE。
  - `OutboxEvent`：pending/dispatching/dispatched/failed、attempt_count、next_attempt_at、lease_until。
  - `IdempotencyRecord`：organization + actor_user + endpoint + idempotency_key 四元组唯一。
- Migration 为 RequirementAnalysis 补充 ai_task、prompt_version、model_config 外键；Model Config 使用 organization 复合 FK。
- 新增权限 `ai_task.read/create/cancel`，授权 Owner、Admin、Test Lead。
- `backend/app/ai_platform/task_service.py`：
  - 原子创建 AITask、初始 TaskEvent、OutboxEvent、IdempotencyRecord。
  - 同作用域同 request_hash 返回既有任务；同 key 不同 hash 返回 409。
  - 过期幂等记录可在新请求创建前清理。
  - 任务状态转换锁定 task row，并在同事务追加事件；事件序号由 task row lock 串行化。
  - queued 任务取消时同步抑制尚未投递的 Outbox。
- `backend/app/ai_platform/worker.py`：
  - `OutboxDispatcher` 使用 `FOR UPDATE SKIP LOCKED` 领取 Outbox，提交 lease 后在事务外发布，失败指数退避；最大投递次数耗尽后将任务置为失败。
  - `AITaskWorker` 使用 `FOR UPDATE SKIP LOCKED` 领取 queued task，创建独立 Attempt；提供 heartbeat、finish_attempt 和过期 lease 回收。
  - Attempt 结果处理支持成功、partial、失败、协作式取消和可重试失败。
  - task retry 采用 `available_at` 指数退避；对应 retry Outbox 使用相同 next_attempt_at。
- 新增 `backend/app/api/ai_tasks.py`，提供组织/项目范围任务列表、任务详情、事件列表与取消 API；主应用已注册路由。
- 新增 `backend/tests/test_ai_tasks.py`，覆盖 request hash 稳定性、幂等重复/冲突、事件序号、Worker claim/heartbeat/finish、Outbox 投递与 retry backoff。
- 字段字典已同步 execution_snapshot、available_at、Attempt heartbeat/lease 字段。

### 4.4 Provider / Model / Prompt Service 与 API（第二批初版）

- 新增 `backend/app/ai_platform/config_service.py`：
  - Provider Catalog 查询；组织 Provider Config 列表、创建和更新。
  - Model Config 列表、创建和更新；创建时验证 Provider 属于同一组织且处于 active。
  - Prompt Template 列表（组织模板 + 只读系统模板）、创建模板并原子创建 v1、追加新 Prompt Version。
  - 追加 Prompt Version 时锁定模板行并计算版本号；Prompt Version 仍由 PostgreSQL trigger 强制不可变。
- 新增 `backend/app/api/ai_configuration.py` 并注册路由：
  - `GET /ai/providers/catalog`
  - `GET/POST /organizations/{org_id}/ai/providers`、`PATCH .../ai/providers/{provider_config_id}`
  - `GET/POST /organizations/{org_id}/ai/models`、`PATCH .../ai/models/{model_config_id}`
  - `GET/POST /organizations/{org_id}/prompts`、`GET/POST .../prompts/{prompt_template_id}/versions`
- 新增 Migration `0009_ai_config_permissions`，为 Owner、Admin、Test Lead 分配 `ai_config.read` / `ai_config.manage`。
- Provider credentials 只接受写入；通过 AES-256-GCM SecretStore 加密，AAD 绑定 organization_id、provider_config_id 和 credentials secret 名称。API 只返回 `credential_configured`，不返回密文或明文；无密钥时允许读取 catalog/config，但凭据写入 fail closed。Provider base_url 限制为绝对 HTTP(S) URL，拒绝 URL 内嵌用户名/密码。
- 新增 `backend/tests/test_ai_configuration.py`，覆盖 Service、API 路由注册、凭据不泄露、AAD 绑定、组织数据隔离、跨租户 Model 创建拒绝、Prompt Version 递增和 Provider URL 校验。
- 同步 `docs/openapi-v2.yaml` 的 Provider / Model / Prompt API 契约；第二批 Backend CI 和 OpenAPI Contract CI 已通过，具体证据见第 5 节。

### 4.5 Provider Adapter 与模型执行

- 新增 `backend/app/ai_platform/provider_adapters.py`：`ProviderAdapter` Protocol、`ProviderAdapterRegistry`、`OpenAICompatibleAdapter`，实现 OpenAI Chat Completions 兼容 HTTP 协议。
- Adapter 支持组织 Provider Config 的 base_url、解密后的 API Key、Model Config 的 model_code / parameters 和消息列表；解析 assistant content、token usage、request id、finish reason。
- HTTP 错误分类：401/403 认证失败（不可重试）、429 限流（可重试）、5xx 和网络异常（可重试）、4xx 请求错误及响应结构错误（不可重试）；异常消息不回显 Provider 原始响应体或凭据。
- `AIModelExecutionService` 在事务外执行网络调用；Provider 凭据只在调用期间解密到内存，不进入 TaskEvent、日志或执行快照。
- Provider Config 禁用只阻止新任务选择该配置；已创建任务使用冻结的 Provider endpoint / Model / Prompt 快照继续执行。独立 credential revoke 会阻止后续所有新执行，包括已排队快照；新凭据写入会清除撤销标记。
- `backend/tests/test_provider_adapters.py` 使用 httpx MockTransport 覆盖成功响应、认证失败、限流、服务端错误、客户端错误、网络错误和无效响应。2026-12-03 已完成本地真实 DeepSeek Provider E2E：HTTP 200，RequirementAnalysis / AITask / Attempt 成功，TaskEvent 与结果摘要持久化，Outbox 完成 dispatch；目标 MVP Demo 环境仍需独立验证凭据注入、真实用户链路和基本失败呈现，生产 Provider 故障矩阵仍属后续生产化验收。

### 4.6 RequirementAnalysis 异步执行集成

- `RequirementService.create_analysis_task` 将 queued RequirementAnalysis、AITask、初始 TaskEvent、OutboxEvent 和 IdempotencyRecord 放入同一 PostgreSQL 事务；同一幂等键并发请求返回同一 analysis/task。
- 创建时冻结 document_version_id、source_content_sha256、Provider endpoint、model 参数、Prompt Version 和业务上下文；任务执行不读取后来修改的 Prompt 内容。
- 新增 RequirementAnalysis Task Executor / Result Writer：在数据库事务外调用 Provider Adapter；成功后将结构化结果、analysis SHA-256 和问题记录写入分析快照，并与 Task/Attempt 终态及事件一致提交；失败、重试和取消保持任务/分析状态一致。
- 新增 Migration `0010_req_analysis_finalize`：允许 queued/running 分析首次转换为 succeeded 时一次性写入 result/hash；完成后仍禁止修改/删除。兼容 JSONB literal `null` 与 SQL NULL，模型侧使用 `JSONB(none_as_null=True)`。
- 并发幂等路径在 rollback 后重新加载原 AITask，避免返回已过期 ORM 对象；测试覆盖同一 document version 上的并发创建。
- 测试还验证：Provider Config 禁用后已排队任务仍按快照执行；成功分析快照之后的直接篡改会被 PostgreSQL trigger 拒绝。

### 4.7 常驻 Worker / Dispatcher 与运行保障

- 新增 `backend/app/ai_platform/worker_process.py`，以 `python -m app.ai_platform.worker_process` 启动独立 Worker 进程；处理 SIGTERM/SIGINT，优雅停止领取并完成当前任务。
- Worker 组合 AITask Runtime、Outbox Dispatcher Runtime 和 PostgreSQL LISTEN/NOTIFY listener；通知只用于唤醒，数据库轮询为可靠回退；监听断线自动重连。
- Worker 进程入口显式导入统一 ORM model registry，保证仅启动 Worker 时也注册 AI Task、Identity、Project、Requirement、File 等模型元数据；独立子进程测试验证关键表存在并可执行 Base.metadata.sorted_tables，避免 Worker 启动时因缺失模型注册而失败。
- Outbox 使用 lease、SKIP LOCKED、失败退避和最大投递次数；Attempt 使用 heartbeat/lease，过期任务可恢复或按策略终止。
- Outbox claim 在提交 lease 后才执行发布，不在数据库事务内等待发布；并发 Dispatcher 通过 FOR UPDATE SKIP LOCKED 避开被其他事务锁定的行，并通过活动 lease 阻止重复领取。
- 新增 `docs/deployment/PR-05-worker-runtime.md`，说明运行命令、配置、同镜像部署、横向扩容、日志脱敏、SQL 监控指标、告警和故障恢复。
- 已实现 Worker 进程心跳与 Token 保护的 Prometheus HTTP metrics endpoint；Prometheus Server、scrape 配置、告警规则、通知渠道和生产网络隔离仍需部署联调。

### 4.8 SSE 实时任务事件流

- 新增项目级 `GET /api/v1/projects/{project_id}/tasks/{task_id}/events/stream`，通过项目权限验证后返回 `text/event-stream`。
- SSE `id` 对应 TaskEvent 单调 sequence_no；支持 `Last-Event-ID` 断点续传、事件重放、15 秒 keep-alive comment；任务进入 succeeded / partial / failed / cancelled 后发送剩余事件并关闭。
- 流式响应使用独立短生命周期数据库 Session 轮询事件，不持有 API 请求 Session 或长事务；断连后停止轮询。
- OpenAPI 契约已包含 SSE endpoint 和 Last-Event-ID 参数；测试通过真实 ASGI API 验证 queued/cancelled 事件顺序、序号和终态关闭。

### 4.9 Outbox 最大投递次数与 Dispatcher 并发保护（后续验证补充）

- Outbox 的 attempt_count 统计 Dispatcher 每次成功领取（claim）的次数；即使进程在领取并提交 lease 后、发布前中断，该次领取也计入次数。Lease 过期后重新领取会继续累计，不会因进程崩溃而无限重试。
- Dispatcher 在领取前识别已达到 max_attempts 且仍处于可恢复领取范围的记录，将 Outbox 标记为 failed，清空 lease_until，并写入稳定错误码 MAX_ATTEMPTS_EXCEEDED。
- 若关联 AITask 仍为 queued，则将任务置为 failed，写入通用错误码 OUTBOX_DELIVERY_FAILED 和非敏感错误信息，并在同一事务追加下一个单调 sequence_no 的 task.dispatch_failed TaskEvent。若任务已不再是 queued，不覆盖其既有业务终态。
- 领取查询同时限定 attempt_count < max_attempts；过期 lease 条件显式要求 lease_until IS NOT NULL，避免达到上限的记录再次被领取。
- test_task_creation_idempotency_and_append_only_event_sequence 增加进程中断场景：Publisher 在 claim 后抛出 SystemExit 模拟进程终止；测试强制令 lease 过期并重复领取，验证达到两次上限后第三次不再领取，Outbox / queued AITask / TaskEvent 进入预期终态。该场景属于 PostgreSQL 集成测试中的一个子场景，并非独立 pytest 测试函数。
- 同一集成测试增加双 Dispatcher 并发场景：一阶段通过显式行锁验证另一 Dispatcher 的 SKIP LOCKED 行为；另一阶段让首个 Dispatcher 在 Publisher 中暂停、保持已提交的活动 lease，再让第二个 Dispatcher 尝试领取，验证不会重复发布，最终仅发布一次且 attempt_count=1、lease 清空、Outbox 为 dispatched。该并发场景同样集成在现有测试函数中。
- 上述测试的中文 docstring 已同步描述进程中断、最大次数和并发领取断言；CI 的 pytest 汇总均为 38 项通过。


### 4.10 2026-12-03 SecretStore 轮换与 Provider 凭据撤销实现

#### 4.10.1 代码交付

- `backend/app/core/config.py` 新增 `AI_SECRET_ENCRYPTION_KEYRING`，使用 SecretStr 接收 JSON key-version → Base64 key 映射；`AI_SECRET_ENCRYPTION_KEY_VERSION` 指定活动写入版本。保留 `AI_SECRET_ENCRYPTION_KEY` 单密钥兼容路径。
- `AESGCMSecretStore` 增加 active_key_version、key_version 和 reencrypt；轮换前会验证 envelope 的认证标签，即使 envelope 已使用活动版本也不会跳过认证校验。
- `backend/app/ai_platform/rotation.py` 增加有限批次重加密服务；每批锁定 Provider Config 并独立提交，保持 organization/provider/secret AAD 不变。中断后可重跑，活动版本密文不会重复加密。
- `backend/app/ai_platform/rotate_secrets.py` 增加运维 CLI：`python -m app.ai_platform.rotate_secrets --batch-size 100 --dry-run` 用于预检；去掉 `--dry-run` 执行重加密。输出仅包含记录数量，不输出密钥、明文或密文。
- 新增 Migration `0011_provider_credential_revocation`，在 `ai_provider_configs` 增加 credential_revoked_at、credential_revoked_by、credential_revocation_reason 和部分索引。
- 新增 `POST /api/v1/organizations/{org_id}/ai/providers/{provider_config_id}/credentials/revoke`，受 `ai_config.manage` 保护，记录操作用户、时间和可选原因；重复撤销幂等。
- Provider 正常 disabled 仍只阻止新任务选择；credential revoke 会阻止撤销后开始的所有 Provider 执行，包括旧任务冻结快照。替换 credentials 会清除撤销状态。已经发出的 HTTP 请求无法保证中断；供应商侧旧 API Key 仍须单独撤销。
- `AIModelExecutionService.complete` 和 `complete_snapshot` 均检查撤销状态；新增 PostgreSQL 集成测试覆盖批量重加密、撤销阻断旧快照和凭据替换恢复。

#### 4.10.2 新增验收边界

- 代码实现和 CI 测试不等于生产密钥轮换已完成。
- 生产环境必须先让全部 API / Worker 实例加载完整 keyring，再统一切换活动版本；排空旧版本写入者后执行 dry-run、备份、轮换、二次 dry-run=0 和 Provider E2E。
- 只有数据库中不再存在旧版本 envelope、所有实例已重启、备份恢复演练通过后，才能从运行时 keyring 移除旧 key。
- 若旧 key 缺失、AAD 不匹配或 envelope 损坏，轮换必须 fail closed 并中止当前批次；不得跳过、明文回退或自动销毁密钥。
- 凭据撤销只保证撤销状态提交后新开始的执行被阻止；在途请求可能继续。供应商侧 API Key 撤销、审批流和独立不可变审计日志仍未实现。



### 4.11 Worker 进程可观测性与 Prometheus 指标（2026-12-03）

#### 4.11.1 代码交付

- 新增 Migration `0012_ai_worker_heartbeat`，创建 `ai_worker_heartbeats`，记录 worker_id、status、process_id、started_at、last_seen_at、stopped_at。
- 新增 `backend/app/ai_platform/worker_heartbeat.py`，Worker 进程默认每 10 秒写入一次心跳；心跳写入失败只记录脱敏 worker_id 并继续运行，不因监控写入短暂失败而直接停止任务处理。
- Worker 收到 SIGTERM 后，任务运行时先完成当前任务 drain；独立 heartbeat coroutine 在运行组件退出后才标记 stopped。进程强杀无法写 stopped，由 last_seen_at 超过 45 秒阈值判定 down。
- 新增 `GET /internal/metrics/ai-platform`，不进入公开 OpenAPI；通过 `AI_METRICS_TOKEN` 配置至少 32 字符的 token，并通过 `X-Metrics-Token` Header 校验。
- 指标包括：`gametest_ai_tasks`、`gametest_ai_outbox_events`、`gametest_ai_oldest_queued_task_age_seconds`、`gametest_ai_expired_attempt_leases`、`gametest_ai_revoked_provider_credentials`、`gametest_ai_worker_up`、`gametest_ai_worker_last_seen_timestamp_seconds`。
- 新增 `backend/tests/test_ai_worker_metrics.py`，覆盖 scrape token 拒绝策略、Worker 心跳持久化/优雅停止和 Prometheus 指标渲染。

#### 4.11.2 部署验收边界

- 代码只提供 exporter endpoint 和数据库心跳；Prometheus Server、抓取配置、网络访问控制、告警阈值、通知渠道和仪表盘仍需在部署环境配置。
- 指标当前不包括 Provider 供应商侧费用/限流汇总、SSE 活跃连接/重连计数；后续需结合 Provider 结果事件和 SSE middleware 再扩展。
- Worker heartbeat 反映进程 liveness；Attempt heartbeat / lease 反映任务执行权。两者不得互相替代。
- 监控 endpoint 未配置 token 时返回 404；token 缺失或不匹配返回 403。生产必须配置高熵 token，并限制 scrape 来源网络。



### 4.12 Worker OS 进程强杀与 Attempt Lease 恢复测试（2026-12-03）

- 在 `test_ai_tasks.py` 增加真实 OS 子进程测试：子进程独立连接 PostgreSQL，针对指定 AITask 执行 `AITaskWorker.claim_one`，提交 running Attempt / worker_id / heartbeat_at / lease_until 后输出 task_id 与 attempt_id。
- 父进程确认领取成功后对 Worker 子进程执行 SIGKILL；子进程无法执行 graceful cleanup，模拟进程突然退出。
- 为避免测试等待完整 30 秒 lease，父进程将该 Attempt 的 heartbeat_at 和 lease_until 设置为过去时间，再调用 `recover_expired_leases()`。
- 验证结果：旧 Attempt -> failed，error_code=WORKER_LEASE_EXPIRED；AITask -> queued；追加 task.lease_expired；创建 task.retry.1 pending Outbox，允许后续 Worker 重试。
- 同时 `test_ai_worker_metrics.py` 的 SIGKILL 测试验证进程 heartbeat 保持 active 但 last_seen 变旧，Prometheus 指标按 stale 阈值导出 worker_up=0。
- 这证明 OS 进程被强杀后的数据库恢复路径；不等于 Docker / Kubernetes 容器重启或实际 lease 等待超时。

#### 4.12.1 多 Worker 并发领取补充（2026-12-03）

- 新增 8 个 Worker 同时竞争同一 AITask 的测试，断言只有一个 Worker 能创建 running Attempt，其他 Worker 均未领取成功。
- 新增 8 个 Worker 并行领取 8 个独立 AITask 的测试，断言所有 task_id 唯一覆盖、每个任务仅创建一个 Attempt。
- 两组测试验证 PostgreSQL SKIP LOCKED + task status / active Attempt 约束的并发领取行为；这属于小规模并发正确性测试，不代表高并发吞吐、长时间 soak 或多容器压力验收。



### 4.12.2 Docker Worker 容器、PostgreSQL LISTEN/NOTIFY 联合故障恢复 E2E（2026-12-03）

- 新增 backend/tests/test_worker_docker_recovery.py，由 Backend CI 构建真实后端镜像并通过 Docker Engine 启动生产入口 python -m app.ai_platform.worker_process。
- Worker 的 PostgreSQL listener 连接现在注册 termination callback，并等待 stop_event 与连接终止事件；服务端主动断开时会进入重连循环。每个 Worker 使用独立 application_name，且在 LISTEN 订阅成功后才设置该名称，便于从 pg_stat_activity 确认连接已就绪。
- 测试先启动空闲 Worker 容器，通过 pg_stat_activity 定位 listener backend PID，再调用 pg_terminate_backend 主动终止连接；验证 listener 自动重连并获得新的 backend PID。
- 随后创建 AITask，由真实 Outbox Dispatcher 发出 PostgreSQL NOTIFY；Worker 设置 60 秒 polling interval，仍能通过重连后的 LISTEN 通知被唤醒并领取任务。再发送重复通知，验证数据库中仍只有一个 running Attempt。
- Mock Provider 收到请求后阻塞；测试对 Worker 容器执行 SIGKILL，确认容器退出码为 137。父进程将 Attempt 的 heartbeat_at / lease_until 显式推进到过去时间，再启动使用相同 AI_WORKER_ID 的替代 Worker 容器。
- 验证替代 Worker 自动执行 recover_expired_leases()：旧 Attempt -> failed / WORKER_LEASE_EXPIRED；AITask -> queued；追加 task.lease_expired；创建 task.retry.1 pending Outbox；替代容器 SIGTERM 优雅停止后 heartbeat -> stopped。
- Backend CI [#47094222326](https://github.com/pengfei-site/GameTest-AI/actions/runs/47094222326) success；主测试集 43 passed / 1 skipped；Docker + listener 联合 E2E 1 passed in 10.25s。workflow 触发 SHA 为 5fa0a183b69fe520c8f8cc67f020d0c6b4555fa5，CI 自动格式化后的最终代码提交为 862cc26a41a4eaaeff6f32de8c2a3d33a8af23ae。
- 验证边界：容器强杀、listener 断线/重连、真实 Outbox 通知唤醒和重复通知均已覆盖；lease 过期仍由父进程回拨数据库时间模拟，没有等待完整 30 秒 lease。重复 Outbox publish 后 Dispatcher 崩溃与真实 listener 的组合场景仍需单独验证。

### 4.13 Outbox 重复发布与 Worker 幂等领取验证（2026-12-03）

- 新增故障注入：Dispatcher 第一次 claim Outbox 后调用 Publisher；Publisher 模拟通知已发出并触发 Worker claim，随后抛出 SystemExit，模拟 Dispatcher 在确认 dispatched 前进程崩溃。
- 测试将 Outbox lease_until 设置为过期后再次运行 Dispatcher，第二次 Publisher 再次发布同一 task_id。
- 第二次 Worker claim 因 AITask 已是 running 返回 None；数据库最终只有一个 Attempt，Outbox attempt_count=2 且 status=dispatched。
- 该测试证明 at-least-once 重复发布下 Worker 的状态机领取幂等性；当前仍使用测试 Publisher 触发 claim。真实 PostgreSQL listener 断线/重连、Outbox 通知唤醒和重复通知已由 4.12.2 覆盖；Dispatcher 在发布后崩溃并通过真实 Outbox + listener 重复发布的组合场景仍待完成。
- 对应 CI 验收证据见第 5 节。

### 4.14 架构、数据、API 与运行文档同步交付

#### 4.14.1 统一架构和数据基线

1. ADR-020：补充 PostgreSQL LISTEN/NOTIFY + Polling 首期实现边界；通知仅唤醒，Outbox 与数据库轮询承担可靠性。
2. 整体架构方案：更新 PR-05 异步任务链路、独立 Worker/Dispatcher、PostgreSQL 通知和 SSE 逻辑架构；明确首期不依赖 Redis/Celery。
3. 领域模型：补充 AITask / Attempt / TaskEvent / Outbox / Idempotency 的实际职责、字段和恢复语义。
4. 字段字典：按当前 SQLAlchemy ORM / 0008 Migration 校准 AI Task、Attempt、Event、Outbox、Idempotency 字段、约束和索引。

#### 4.14.2 统一接口和实施设计

5. 核心 API 契约：区分已实现事件名与未来建议事件名；补充 Last-Event-ID、SSE cursor、keep-alive、权限范围和当前未实现的 cursor-expired 边界。
6. ORM/Alembic 实施拆分：修正实际迁移序列（0007_ai_config、0008_ai_tasks、0009_ai_config_permissions、0010_requirement_analysis_finalize、0011_provider_cred_revoke、0012_ai_worker_heartbeat），将 Testing migrations 标记为后续待规划；补充 Worker/Dispatcher 的 SKIP LOCKED、lease、LISTEN/NOTIFY + Polling、进程连接池边界。
7. SecretStore 配置说明：校正 Provider Config / Adapter 已集成的现状，明确 keyring 支持不等于生产轮换流程已交付。
8. 本地 Provider E2E：链接并界定一次本地真实 DeepSeek 成功路径记录；明确不是当前 HEAD 重跑或生产验收。

#### 4.14.3 故障恢复设计闭环

9. Worker Runtime 文档新增故障恢复状态矩阵，分别描述 Outbox、AITask、Attempt、SSE 在通知丢失、Dispatcher/Worker 崩溃、Provider 错误、取消和客户端断线时的状态与恢复动作。
10. 本记录和总计划同步本轮文档状态、CI 证据与未验证范围；PR-05 仍进行中。



### 4.15 Dispatcher 发布后崩溃与重复通知联合 E2E

- `backend/tests/test_worker_docker_recovery.py` 扩展 Docker Worker + PostgreSQL LISTEN/NOTIFY 联合 E2E，使用独立 Dispatcher 容器运行真实 `OutboxDispatcher` 和 `PostgresNotifyPublisher`。
- 第一次 Dispatcher 完成 Outbox claim 并提交 lease，真实执行并提交 `pg_notify` 后立即 `os._exit(86)`；故障点位于通知已提交、Outbox 尚未更新为 `dispatched` 的窗口。测试确认 Outbox 仍为 `dispatching` 且 `attempt_count=1`。
- 真实 Worker listener 收到第一次通知并领取任务；Mock Provider 阻塞执行，数据库确认 AITask 为 running 且只有一个 running Attempt。
- 测试仅将 Outbox `lease_until` 推进到过去时间（不代表完整等待 Outbox lease）；第二个真实 Dispatcher 重新领取并再次提交同一任务通知，随后成功将 Outbox 更新为 `dispatched`。
- 最终断言 Outbox `attempt_count=2` / `dispatched`，任务仍只有一个 Attempt。重复通知被真实 listener 接收，而 Worker 对 running 任务的重复唤醒不创建新 Attempt。
- 随后的 Worker 容器 SIGKILL、Attempt lease 时间推进、同 Worker ID 替代容器恢复流程仍继续执行；因此本测试同时保留了容器替换和 listener 重连覆盖。
- 该场景验证 at-least-once 发布边界与 Worker 数据库幂等领取组合；尚未覆盖真实等待完整 Attempt lease timeout。


### 4.16 完整 Attempt lease timeout 与真实 Worker 自动恢复 E2E

- 在 `backend/tests/test_worker_docker_recovery.py` 中移除对 Attempt `heartbeat_at` / `lease_until` 的时间回拨；测试不再通过 UPDATE 将租约人为改成过去时间。
- 第一个真实 Worker 容器在 Mock Provider 请求阻塞期间被 SIGKILL（Docker exit code 137）。进程终止后，测试读取数据库中的原始 `lease_until`，确认租约尚未过期。
- 立即启动同 Worker ID 的替代 Worker，轮询间隔设为 0.25 秒。测试以 PostgreSQL `now()` 为时钟依据：在 `lease_until > now()` 期间持续断言 AITask 仍为 running、旧 Attempt 仍为 running，且不存在 `task.lease_expired` 事件和 retry Outbox。
- PostgreSQL 确认 `lease_until <= now()` 后，替代 Worker 的真实 `recover_expired_leases()` 恢复循环才可回收旧 Attempt。最终断言旧 Attempt 为 failed / `WORKER_LEASE_EXPIRED`，AITask 回到 queued，创建 `task.retry.1` pending Outbox，追加 `task.lease_expired`，Worker heartbeat 为 active。
- 本次 Docker E2E 实际运行 41.84 秒，覆盖配置的 30 秒 Attempt lease 周期及恢复轮询延迟；不再依赖测试父进程改写 Attempt 时间戳。
- 该 E2E 与 Dispatcher 发布后崩溃/Outbox 重发/真实 LISTEN/NOTIFY 联合故障注入保留在同一测试中；Outbox lease 到期仍通过数据库时间推进模拟，只有 Attempt lease 改为完整真实等待。

### 4.11 多 Worker 高并发压力 / soak 基线（2026-12-03）

- 新增 `backend/tests/test_worker_stress.py::test_multi_worker_concurrent_claim_soak`，使用 12 个独立 `AITaskWorker` 实例和各自独立的 SQLAlchemy Session，在 PostgreSQL 上持续执行 120 轮同步并发领取/完成。
- 共创建并处理 1440 个隔离的 `test_point_generation` Task；每轮通过 claim barrier 确认 12 个 Worker 均已成功 claim，再通过 finish barrier 对齐本轮完成，避免把单 Worker 串行吞吐误当成并发。
- 每个 Task 明确分配给一个 Worker 的 task_id，避免测试数据库中其他测试遗留的同类型 queued Task 污染本轮结果；共享队列 SKIP LOCKED 竞争语义仍由既有 8 Worker 测试覆盖。
- 验证 1440/1440 Task 为 succeeded、1440/1440 Attempt 为 succeeded、12 个 Worker 均实际完成 120 次、每个 Task 恰好一个 Attempt、一条初始 Outbox，以及 TaskEvent 序号严格为 [1, 2, 3]（created / started / succeeded）。
- Backend CI [#47106100841](https://github.com/pengfei-site/GameTest-AI/actions/runs/47106100841) success，直接验证 SHA `bcc32084f4701f72484d6ecaebc2ac99d8af911a`；主测试集 44 passed / 1 skipped；压力阶段 18.04 秒完成 1440 Task，实测 79.84 tasks/s。Ruff format/check、Ruff、mypy、Alembic 空库 upgrade/重复 upgrade/check 和 Docker Worker recovery E2E 均通过。
- **验证边界：** 本测试是同一 pytest 进程内的 12 个 Worker 实例/独立数据库 Session 压力基线，不等同于多 OS 进程或 Docker 副本；测试调用 claim/finish 生命周期，不执行真实 Provider 网络请求。多 OS 进程/多容器持续 Soak 已由下方 4.17 的 6 Worker × 600 秒 Docker Soak 验证；资源饱和、饱和期间吞吐和生产容量仍未验收。


### 4.17 多 OS 进程 / Docker Worker 多副本 10 分钟 Soak（2026-12-03）

- 测试：`backend/tests/test_worker_docker_soak.py::test_multi_process_multi_container_worker_soak`；独立 workflow 为 [Worker Docker Soak #47112964974](https://github.com/pengfei-site/GameTest-AI/actions/runs/47112964974)，精确验证代码 HEAD `89de777f5565b15c3e0da5876c842b9e11e4ae30`，success。
- 使用 6 个独立 Docker Worker 容器，每个容器运行独立 OS Worker 进程；共享 PostgreSQL 16，启动后逐一验证 6 个 Worker heartbeat 与 6 个 PostgreSQL LISTEN 会话就绪。
- 持续 600 秒，以 0.25 秒间隔创建任务（2400 Task，4.00 tasks/s），Mock Provider 每次请求延迟 0.35 秒；中途对一个正在执行 Attempt 的 Worker 容器执行 SIGKILL，并使用相同 Worker ID 启动替代容器。
- Soak 完成 2400/2400 Task succeeded、0 failed、0 queued/running；共 2401 Attempt（2400 succeeded、1 failed，失败 Attempt 对应被强杀任务并由新 Attempt 成功重试）；2401/2401 Outbox dispatched，pending/dispatching=0、failed=0。
- 性能：claim latency P50/P95/P99 = 65/196/247 ms；end-to-end latency P95 = 579 ms；到达率 4.00 tasks/s，成功完成率 3.99 tasks/s；PostgreSQL 连接峰值 25。
- 资源采样 Artifact `worker-docker-soak-47112964974`（120 组 Docker stats、20 组数据库连接样本）：单 Worker 容器 CPU 平均约 2.85%、采样最高 26.38%；单容器内存采样范围约 61.38–69.56 MiB。该轮没有达到资源饱和，不可作为 CPU/内存/连接池饱和容量结论。
- Backend CI [#47112964823](https://github.com/pengfei-site/GameTest-AI/actions/runs/47112964823) 同样精确验证该 HEAD，success；Ruff format/check、Ruff、mypy、Alembic 空库迁移、单元/API smoke 与 Docker Worker recovery E2E 全部通过。
- **验证边界：** 这是真实多 OS 进程、多 Docker 副本的 10 分钟持续负载及单 Worker 强杀/替换恢复证据；Provider 为本地 Mock HTTP 服务，不是生产 Provider。资源饱和、饱和期间吞吐/尾延迟、多个 Worker 同时故障和更长周期生产容量仍未验收。Outbox lease 完整周期仍未真实等待，既有 Outbox lease 到期重发测试仍通过推进数据库时间模拟。
- 同步校准：整体架构重建方案和领域模型数据库设计中关于“独立 OS 进程故障注入 / 多 Worker 压测尚未完成”的概括已更新为 CI Soak 已通过、资源饱和和生产容量仍待验收；字段字典、核心 API 契约、ORM/Alembic 拆分与 ADR-020 的核心数据/状态/投递不变量未因本轮负载验证而改变。

## 5. CI 与验证证据

### SecretStore 切片

- Backend CI：[#46913683962](https://github.com/pengfei-site/GameTest-AI/actions/runs/46913683962)
- 验收提交：`b78ae906b04ac2c919a3908acfb5a7d6615aa404`
- Ruff format/check、mypy、PostgreSQL 16 空库迁移/重复升级/Alembic check 全通过。
- pytest：25 passed。

### AI 配置 ORM / Migration 切片

- Backend CI：[#46914783125](https://github.com/pengfei-site/GameTest-AI/actions/runs/46914783125)
- 验收提交：`4b67086a4f285e2ccca7d7489e29b326d7b2655f`
- Ruff format/check、mypy、PostgreSQL 16 空库迁移、重复 upgrade、Alembic check 全通过。
- pytest：25 passed。
- 该提交后 CI 自动格式化产生提交 `d41c46ca38152bf79ff8ec066bd8885593b49331`，仅格式调整。
- 中间提交 `8f8f30b` 的 CI 因一处 Ruff E501 失败，已修复；最终验收以 #46914783125 为准。

### AITask / Worker 切片 CI

- Backend CI：[#46922151476](https://github.com/pengfei-site/GameTest-AI/actions/runs/46922151476)
- 验收提交：`a4278323f89befc13dcb3e4cd0a2df2c75738c86`
- Ruff format/check、mypy、PostgreSQL 16 空库迁移、重复 upgrade、Alembic check 全通过。
- pytest：27 passed。
- 该 CI 覆盖任务表/迁移、幂等 Service、Worker/Outbox 核心逻辑、任务基础查询/取消 API 与 RBAC；不覆盖其后新增的项目级路由、API 响应对齐、retry backoff 专项测试和 OpenAPI 新增路径。

### 项目级任务 API 与 RBAC CI

- Backend CI：[#46922400019](https://github.com/pengfei-site/GameTest-AI/actions/runs/46922400019)
- 验收提交：`9ad6522ccdb663b333a72986a40dd4f61e76ec63`
- Ruff format/check、mypy、PostgreSQL 16 空库迁移、重复 upgrade、Alembic check 全通过。
- pytest：27 passed。
- 覆盖项目级任务列表、详情、事件查询、取消路由注册，以及任务权限种子和前序 Worker/Outbox 核心实现。

### 最新 HEAD CI 验收（第一批核心代码）

- 先前失败运行：[#46923348066](https://github.com/pengfei-site/GameTest-AI/actions/runs/46923348066)，实际测试提交为 `0efdd4a4ff8444eb718a65544204496534e1b529`，27 passed / 1 failed。失败点是测试直接读取 `app.routes` 中内部路由对象的 `.path` 属性，与 FastAPI 路由实现细节耦合，并非 API 路由未注册。
- 修复提交：[`b606881e3d3fa32e27c788318572d39c6d41701a`](https://github.com/pengfei-site/GameTest-AI/commit/b606881e3d3fa32e27c788318572d39c6d41701a)，测试改为读取 `app.openapi()["paths"]`，仍断言四个项目任务 API 路径。
- Backend CI：[#46925509638](https://github.com/pengfei-site/GameTest-AI/actions/runs/46925509638)，精确运行于 HEAD `b606881e3d3fa32e27c788318572d39c6d41701a`，结论 success；PostgreSQL 16 初始化、依赖锁一致性、Ruff format、Ruff、mypy、Alembic 空库升级/重复升级/check 与 pytest 全部通过，pytest 为 **28 passed**。
- OpenAPI Contract CI：[#46922817912](https://github.com/pengfei-site/GameTest-AI/actions/runs/46922817912)，结论 success。该运行的 SHA 早于当前 HEAD；其后 compare 确认没有修改 `docs/openapi-v2.yaml` 或 OpenAPI workflow，因此合约文件仍有成功验收证据，但该 workflow 并非在 `b606881...` 上重新运行。

### Provider / Model / Prompt Service 与 API（第二批）CI

- 首次 Backend CI：[#46927767569](https://github.com/pengfei-site/GameTest-AI/actions/runs/46927767569)，测试提交 `3c25e9af5a1e9af2be21cc1ed2b8cd904a905fec`；静态检查、mypy、Alembic 均通过，但 pytest 为 30 passed / 2 failed。根因是创建 Prompt Template 后未先 flush，SQLAlchemy 尚未生成 template UUID，导致 Prompt Version 的 `prompt_template_id` 为 null。
- 修复提交：[`de203486c2b6a866f1fef52186e89cd9119000d4`](https://github.com/pengfei-site/GameTest-AI/commit/de203486c2b6a866f1fef52186e89cd9119000d4)，先 flush Prompt Template，再创建并提交 v1；保留同一事务和重复 code 冲突处理。
- Backend CI：[#46927946826](https://github.com/pengfei-site/GameTest-AI/actions/runs/46927946826)，运行于 `de203486c2b6a866f1fef52186e89cd9119000d4`，结论 success；Ruff format/check、mypy、PostgreSQL 16 Alembic 空库迁移及 pytest 全部通过，pytest **32 passed**。
- 首次 OpenAPI Contract CI：[#46926805048](https://github.com/pengfei-site/GameTest-AI/actions/runs/46926805048) 失败，原因是新增 schemas 被插入到 /auth/login 的 requestBody 节点，而非 components.schemas，导致结构校验和 $ref 解析失败。
- 合约修复提交：[`bf6943bcf29518ee7c0167c14f14b5d8a56a403d`](https://github.com/pengfei-site/GameTest-AI/commit/bf6943bcf29518ee7c0167c14f14b5d8a56a403d)，将 Provider / Model / Prompt schemas 移入 components.schemas。
- OpenAPI Contract CI：[#46927978412](https://github.com/pengfei-site/GameTest-AI/actions/runs/46927978412)，运行于 `bf6943bcf29518ee7c0167c14f14b5d8a56a403d`，结论 success。
### 第三批（Provider Adapter / RequirementAnalysis / Worker Runtime / SSE）验收

- 第一次 CI 暴露 Worker 运行时 mypy 问题：asyncpg 无类型 stub，以及将 Pydantic SecretStr 直接传给 listener。修复分别为显式 import-untyped ignore 和 `database_url.get_secret_value()`。
- 并发分析幂等测试暴露 rollback 后返回过期 AITask 的问题；修复为事务回滚后重新加载原 Analysis / AITask。
- 端到端测试暴露 PR-04 旧触发器把 JSONB literal `null` 视为非空结果，阻止 Worker 首次写入。新增 Migration `0010_req_analysis_finalize`，只允许 queued/running → succeeded 的一次性快照最终化；成功后仍保持不可变。
- Backend CI：[#46935679513](https://github.com/pengfei-site/GameTest-AI/actions/runs/46935679513)，运行于 `63d50f823263754b65ae533e67759f0ecaaf945b`，结论 success：Ruff format、Ruff、mypy、PostgreSQL 16 空库升级、重复 upgrade、Alembic check 全通过；pytest **37 passed**。
- OpenAPI Contract CI：[#46934938318](https://github.com/pengfei-site/GameTest-AI/actions/runs/46934938318)，运行于 `552b2ae9f8e87400be912bc3e11cda7a3e7e67a9`，结论 success；其后未修改 OpenAPI 合约文件。
- Backend CI 和 OpenAPI CI 均已增加 `workflow_dispatch` 入口，便于后续手动验收。

### 后续 Worker / Outbox 恢复与并发验证

- **Worker ORM model registry**：Backend CI [#47069377490](https://github.com/pengfei-site/GameTest-AI/actions/runs/47069377490)，运行 SHA `3774f0105207daec8058e2857712b4c635ec3c1c`，结论 success，pytest **38 passed**。覆盖 Ruff format、Ruff、mypy、PostgreSQL 16 Alembic 空库升级及 unit/API smoke tests；新增独立子进程仅导入 worker_process 后检查关键模型表注册和 metadata 排序。
- **Outbox Lease 过期重领最大次数 / 进程中断恢复**：Backend CI [#47074004822](https://github.com/pengfei-site/GameTest-AI/actions/runs/47074004822)，workflow 触发 SHA `5df2032ab05cff118f5dc4228fc71fa9c25d0a68`，结论 success，pytest **38 passed**。CI 自动格式化后的代码提交为 `709dd437acbe8dcf287dce2c56ef2f7f379dd21d`；因此记录区分 workflow 触发 SHA 与格式化后的分支提交，不将二者混为同一 SHA。测试模拟 Dispatcher 在 claim 后进程中断、lease 到期和达到最大领取次数后的失败终态。
- **双 Dispatcher 并发领取**：Backend CI [#47074820267](https://github.com/pengfei-site/GameTest-AI/actions/runs/47074820267)，精确运行于当前分支 HEAD `fb6a9bcf0c6a4a65b847d8b47f35bd85d5602e03`，结论 success，pytest **38 passed**。Ruff format/check、Ruff、mypy、PostgreSQL 16 Alembic 空库升级和 Unit/API smoke tests 全通过；测试覆盖行锁下 SKIP LOCKED 与活动 lease 下的防重复领取。
- 以上三次 CI 均由 GitHub Actions 的 backend job 执行；每次 pytest 均为 38 collected / 38 passed。测试场景是集成在 backend/tests/test_ai_tasks.py 的现有 PostgreSQL 集成测试中，不应误记为新增了多个独立 pytest nodeid。

### 本地真实 Provider E2E 运行记录

- 2026-12-03 在本地 Compose E2E 环境完成一次真实 DeepSeek Provider 调用；POST https://api.deepseek.com/chat/completions 返回 HTTP 200。
- 已提交的单个 RequirementAnalysis 任务最终状态为 succeeded，Attempt 1 为 succeeded；TaskEvent 顺序为 task.queued、task.started、task.succeeded；RequirementAnalysis 成功写入结果与 64 位 SHA-256；对应 Outbox 最终为 dispatched。
- 该结果证明本地测试配置下的一次真实 Provider 请求和正常执行路径可用；不等同于生产环境验收，也不覆盖 Provider 故障注入、生产密钥轮换、灾备或多 Worker 压力测试。
- 此前观察到该 Outbox 的 attempt_count 曾增长至 26，触发了对进程中断后 lease 过期重领是否受最大次数约束的调查；现已通过上述修复和进程中断测试覆盖该缺陷。

### 当前未执行/未验证

- 已完成一次本地真实 DeepSeek 单任务 E2E；尚未完成生产部署配置下的重复 smoke test、真实故障注入和生产验收。Adapter 协议级错误分类仍由 MockTransport 覆盖。
- Prometheus exporter / HTTP metrics endpoint 与 Worker heartbeat 已实现并通过 Backend CI；尚未部署 Prometheus Server、scrape 配置、告警规则和通知渠道。
- 已实现多版本 keyring 装载、批量重加密服务/CLI、Provider credential revoke API 和数据库撤销元数据；生产密钥注入、实际轮换、旧 key 移除、供应商侧撤销和灾备演练仍未执行。
- 已完成 OS 子进程 SIGKILL 后 Attempt lease 回收、Docker Worker 容器强杀/替换恢复、PostgreSQL listener 断线/重连、真实 Outbox 通知唤醒、Dispatcher 在通知提交后崩溃、Outbox lease 到期后由新 Dispatcher 重发，以及重复通知不产生第二个 Attempt 的联合 E2E；8 Worker 并发领取及 Outbox 重复 publish 后 Worker 单次 claim 也已有测试。12 Worker × 1440 Task 同进程压力基线及 6 Docker Worker × 600 秒多进程 Soak 均已通过（#47106100841、#47112964974）；资源饱和/饱和期间吞吐和 SSE 长连接负载测试仍未完成。


### SecretStore 轮换与 Provider 凭据撤销 CI
- 首轮 Backend CI #47084758046 失败：Alembic 默认 `alembic_version.version_num` 为 varchar(32)，原 revision id `0011_provider_credential_revocation` 超长。已缩短 revision id 为 `0011_provider_cred_revoke`，Migration 文件名保持可读。
- 首轮 OpenAPI Contract CI #47083837620 / #47083727264 失败：引用了未定义的 `#/components/responses/Forbidden`。已改为内联 403 description。
- 修复后 OpenAPI Contract CI [#47085193961](https://github.com/pengfei-site/GameTest-AI/actions/runs/47085193961) success，验证 SHA `4e4adc9e56a478551f0ea5a8800fbb77eed283cd`。
- 修复后 Backend CI [#47085324192](https://github.com/pengfei-site/GameTest-AI/actions/runs/47085324192) success，验证 SHA `e12982d10e9aacd32461ec149fab1ef6b41478d8`；Ruff format/check、Ruff、mypy、Alembic 空库升级及测试均通过，pytest **40 passed**。
- Backend CI 验证 SHA 之后仍有文档记录提交；必须将代码验证 SHA 与最终文档 HEAD 分开记录，不能声称上述 workflow 直接验证最终文档 HEAD。

### Worker 心跳与指标端点 CI
- Worker metrics 首轮 CI 因 metrics.py 的 Prometheus HELP 文本超过 Ruff 100 字符行宽限制失败；已缩短帮助文本并重跑。
- Backend CI [#47088177272](https://github.com/pengfei-site/GameTest-AI/actions/runs/47088177272) success，验证代码 SHA `421fcb01123222b67abf2f287d90e806409364fa`；Ruff format/check、Ruff、mypy、Alembic 空库 upgrade head 和 pytest 全部通过，**42 passed**。
- CI 验证包括 0011 Provider credential revocation 与 0012 Worker heartbeat 两个迁移；还通过 OS 子进程真实 claim 后 SIGKILL，父进程将 lease_until 回拨为过期时间，再执行 recover_expired_leases 验证 Attempt failed、Task queued、新 retry Outbox 和 task.lease_expired 事件。
- Backend CI [#47090328503](https://github.com/pengfei-site/GameTest-AI/actions/runs/47090328503) success，验证代码 SHA `3bb55e8f53b541ccfcde52398758f1162d875373`，pytest **43 passed**。
- 当时尚未执行 Docker Worker 容器重启和完整 lease 超时端到端场景；Docker 容器恢复随后已由 #47093206117 / #47094222326 覆盖，Attempt lease 完整 30 秒真实等待随后已由 #47101274521 覆盖。生产 Prometheus Server / 告警联调和多 Worker 压测仍未完成。


### Docker Worker 容器强杀与替换恢复 E2E CI

- Backend CI [#47093206117](https://github.com/pengfei-site/GameTest-AI/actions/runs/47093206117) success，精确运行代码 SHA bd0a900c70ccc6c248a73ec78614d9878deae08d。
- 全量 Backend 检查：Ruff format/check、Ruff、mypy、PostgreSQL 16 Alembic 空库升级/重复升级/Alembic check 均通过；主测试集 43 passed, 1 skipped。
- 独立 Docker E2E：构建 backend 镜像、创建并迁移独立 PostgreSQL 数据库，真实启动 Worker 容器，在 Provider 请求阻塞期间 SIGKILL，再启动同 Worker ID 的替代容器；验证 lease recovery、TaskEvent、retry Outbox 和 graceful stop，1 passed in 4.45s。
- lease 到期由测试父进程推进数据库时间模拟；该 CI 不代表完整 lease 等待或真实 LISTEN/NOTIFY listener 断线/重连 E2E。

### Docker Worker + PostgreSQL LISTEN/NOTIFY 联合故障恢复 E2E CI

- Backend CI [#47094222326](https://github.com/pengfei-site/GameTest-AI/actions/runs/47094222326) success。workflow 触发 SHA 为 5fa0a183b69fe520c8f8cc67f020d0c6b4555fa5；CI 自动格式化后生成最终代码提交 862cc26a41a4eaaeff6f32de8c2a3d33a8af23ae，后续检查和测试在该工作树上完成。
- Ruff format/check、Ruff、mypy、PostgreSQL 16 Alembic 空库升级/重复升级/Alembic check 全通过；主测试集 43 passed / 1 skipped（另有 1 条非阻断 warning）。
- Docker E2E 1 passed in 10.25s：真实容器内 listener backend 被 pg_terminate_backend 终止后自动重连；真实 Outbox Dispatcher 通知唤醒 Worker；重复 NOTIFY 不创建第二个 Attempt；随后 SIGKILL Worker 容器、启动同 Worker ID 的替代容器并恢复过期 Attempt。
- lease 到期由测试父进程推进数据库时间模拟；没有等待完整 lease 周期。真实 Dispatcher 在发布后崩溃、重复 publish 与 listener 的组合 E2E 仍未覆盖。


### Dispatcher 发布后崩溃 + Outbox lease 到期重发 + 真实 listener 联合 E2E

- Backend CI [#47099053124](https://github.com/pengfei-site/GameTest-AI/actions/runs/47099053124) success，精确验证代码 SHA `67244d9aff86a784e7c61ed445312c2262f41615`。
- Ruff format/check、Ruff、mypy、PostgreSQL 16 Alembic 空库升级/重复升级/Alembic check 全通过；主测试集 **43 passed / 1 skipped**。
- Docker Worker + PostgreSQL 联合 E2E **1 passed in 12.39s**。独立 Dispatcher 容器在 PostgreSQL NOTIFY 提交后立即以退出码 86 退出，确保 Outbox 保留 dispatching / attempt_count=1；Outbox lease 到期后第二个真实 Dispatcher 再次发布并标记 dispatched / attempt_count=2；真实 Worker listener 收到重复通知，任务始终只有一个 Attempt。
- 测试仍通过数据库时间推进模拟 Outbox lease 和后续 Attempt lease 过期；不应描述为等待完整 lease timeout。
- 该 CI 直接运行于上述 SHA，无 CI 自动格式化后的额外代码提交；后续文档更新为 docs-only，不改变本次代码验证基准。



### 完整 Attempt lease timeout + Docker Worker 自动恢复 E2E

- Backend CI [#47101274521](https://github.com/pengfei-site/GameTest-AI/actions/runs/47101274521) success；workflow 触发 SHA `11fc2e7a9b89b704ad68b0c6ad949b34addc23a6`。
- CI 的 Ruff format 自动修正一处断言换行并提交纯格式化 commit `3c9fd1768b928696018fb4468fb40be1bdeb4ac3`；随后 Ruff format/check、Ruff、mypy、Alembic 空库 upgrade/重复 upgrade/check、主测试集和 Docker E2E 均在该格式化后的工作树执行。主测试集 **43 passed / 1 skipped**；Docker E2E **1 passed in 41.84s**。
- Docker E2E 真实 SIGKILL Worker 后，不修改 Attempt 的 `heartbeat_at` 或 `lease_until`。替代 Worker 在租约尚未过期时启动，测试持续断言旧 Attempt / AITask 保持 running、没有 lease-expired event 或 retry Outbox；PostgreSQL `now()` 确认租约到期后，Worker 才执行自动回收并创建重试 Outbox。
- 此项验证覆盖完整 30 秒 Attempt lease 周期及恢复轮询延迟。CI 触发 SHA 与自动格式化后的最终代码提交 SHA 分开记录；后续 docs-only 更新不改变代码验证基准。

### OS 进程强杀、多 Worker 并发与 Outbox 重复发布 CI

- Backend CI [#47090878635](https://github.com/pengfei-site/GameTest-AI/actions/runs/47090878635) success，精确验证代码 SHA `bbb33ca465ba68aaa76d63b932231555d1be6e4d`，pytest **43 passed**。
- 该验证覆盖 OS 子进程 claim 后 SIGKILL 与 lease recovery、小规模 8 Worker 同任务竞争/多任务并行领取，以及 Outbox 重复 publish 后 Worker 只创建一个 Attempt。lease 过期由测试回拨时间模拟；Publisher 为测试替身，不代表 Docker 重启、真实 LISTEN/NOTIFY listener E2E 或完整 lease 等待。


### 多 OS 进程 / 多 Docker 副本持续 Soak CI（2026-12-03）

- Worker Docker Soak [#47112964974](https://github.com/pengfei-site/GameTest-AI/actions/runs/47112964974)，success，`head_sha=89de777f5565b15c3e0da5876c842b9e11e4ae30`；Backend CI [#47112964823](https://github.com/pengfei-site/GameTest-AI/actions/runs/47112964823) 同 SHA success。
- Soak Job 实际执行步骤包括 Apply database migrations、Build Worker runtime image、Run sustained multi-process multi-container soak、Upload soak metrics and resource samples。
- Artifact ID `15726935447`，文件 `worker-docker-soak.json`；600 秒窗口内创建 2400 Task，6 个独立 Worker 容器均参与，2400 成功、0 失败、队列清空；运行中 SIGKILL 一个活动 Worker 并替换，1 个旧 Attempt 失败后新 Attempt 成功，最终 2401 Outbox 全部 dispatched。
- P95 claim 196 ms、P99 247 ms、P95 end-to-end 579 ms、DB 连接峰值 25；资源采样最高 CPU 26.38%、单容器内存 69.56 MiB，未形成资源饱和。
- **OpenAPI CI 状态：** 当前 HEAD 没有新的 OpenAPI Contract CI run；最新成功仍为 [#47085193961](https://github.com/pengfei-site/GameTest-AI/actions/runs/47085193961)，验证 SHA `4e4adc9e56a478551f0ea5a8800fbb77eed283cd`。核对发现该 SHA 与当前 HEAD 的 `docs/openapi-v2.yaml` blob SHA 均为 `f060b62856c732cbf5f91b67dd8c3e96f110f813`，契约文件未变化；OpenAPI workflow 仅在该文件或 workflow 文件变化时触发，因此本次测试代码 HEAD 不会自动触发 OpenAPI CI。
- **边界：** Mock Provider、单 Worker 容器故障注入、10 分钟窗口；没有资源饱和、真实 Provider、生产集群或 Outbox lease 完整周期等待证据。

## 5.1 CPU / 内存资源饱和与故障窗口吞吐专项（2026-12-03）

测试实现扩展 backend/tests/test_worker_docker_soak.py：每个 Worker 容器限制 0.75 CPU、512 MiB memory，并在同一 cgroup 内启动独立 CPU 压力进程、分配并触碰 128 MiB 内存。修正版 Workflow 使用 6 个独立 Worker、300 秒持续负载、500 ms Task 到达间隔、350 ms Mock Provider 延迟；每 30 秒采集 Docker stats 和 PostgreSQL 活跃连接数。

中途选择一个真实 running Attempt，对其所属 Worker 容器执行 SIGKILL，移除并以相同 Worker ID 替换；不手动修改 Attempt lease，等待真实 lease 到期、旧 Attempt 回收和新 Attempt 成功。新增健康窗口吞吐、故障窗口吞吐（排除故障任务自身）、故障恢复耗时、CPU 配额利用率、内存峰值及 DB 连接峰值指标。

首轮 Worker Docker Soak #47120572219 failure。功能数据为 6 Worker、600 秒、2400/2400 Task succeeded、2401/2401 Outbox dispatched、故障恢复 36.436 秒、故障窗口吞吐 3.98 tasks/s、P95 end-to-end 0.564 秒、DB 连接峰值 25；但压力子进程启动语句语法错误，内存峰值仅 13.63%，未达到资源压力门槛。因此该次只能作为故障恢复功能基线，不能作为资源饱和通过证据。

修正版 Worker Docker Soak #47121838245 已通过：600/600 Task succeeded、601/601 Outbox dispatched；健康窗口吞吐 1.96 tasks/s、故障窗口吞吐 2.09 tasks/s、故障恢复 42.011 秒、Claim P95/P99 143/188 ms、End-to-end P95 657 ms、DB 连接峰值 25。Docker stats CPU 峰值 71.55%，在 0.75 CPU 配额下约为 95.4% quota utilization；内存峰值 39.20%，尚未达到内存高压目标。该运行证明 CPU 高负载和故障窗口恢复吞吐，但不能宣称 CPU / 内存双饱和通过。

已修正 CPU quota 利用率公式，并把压力内存提升至 320 MiB、内存阈值提升至 70%。Backend CI #47124090370 已通过，验证代码 SHA 4626927ed99ee2a8c5eac6ff7e02ecff87ba1994。由于测试代码提交和 workflow 配置提交分开，#47124090296 使用旧 128 MiB workflow 配置并已失败，内存峰值 39.28%、CPU quota 利用率 93.48%；Task 600/600 succeeded，故障恢复 40.274 秒，故障窗口吞吐 2.09 tasks/s。真正使用 320 MiB 配置的 Worker Docker Soak #47124097376 已通过，head_sha=986f151981dd85a77cd4cdd84d25495611b73372。实测 CPU quota 利用率峰值 96.24%（Docker stats CPU 峰值 72.18%，0.75 CPU quota）、内存峰值 76.81%，均超过 70% 验收阈值；6 Worker 持续 300 秒，600/600 Task succeeded、601/601 Outbox dispatched、0 failed / pending / dispatching，Attempt 601（600 succeeded、1 failed，失败为被强杀 Worker 的原 Attempt），Crash replacement 恢复 40.342 秒，健康窗口吞吐 1.96 tasks/s、故障窗口吞吐 2.11 tasks/s，Claim P95/P99 157/201 ms、E2E P95 626 ms，DB connection peak 25；日志未发现 OOM 关键字。该运行完成 CPU / 内存双资源压力专项验收。
### 数据库连接池获取超时与多 Worker 同时故障专项（2026-12-03）

- Backend CI [#47136147350](https://github.com/pengfei-site/GameTest-AI/actions/runs/47136147350) 首次验证连接池测试 success；最新完整 HEAD 验证 [#47140339315](https://github.com/pengfei-site/GameTest-AI/actions/runs/47140339315) 亦 success，45 passed / 2 skipped，Ruff format/check、Ruff、mypy、Alembic 与单元/API smoke 全通过；Docker Worker Recovery E2E 1 passed。
- 新增 `backend/app/core/config.py` 的 `db_pool_timeout_seconds`（环境变量 `DB_POOL_TIMEOUT_SECONDS`，默认 30 秒），并由 `backend/app/infrastructure/db/session.py` 传给 SQLAlchemy `pool_timeout`。
- 新增 `backend/tests/test_db_connection_pool_saturation.py`：真实 PostgreSQL + SQLAlchemy AsyncEngine，配置 `pool_size=2`、`max_overflow=0`、`pool_timeout=1s`；占满两个连接后第三个获取请求抛出 SQLAlchemy Pool Timeout，释放连接后 `SELECT 1` 成功，清理后 checked-out connections 为 0。该测试验证单个 Engine 的池耗尽、等待超时和释放恢复；不等于 PostgreSQL `max_connections` 全局耗尽，也不代表多 Worker 业务负载下的全局容量验收。
- Worker Docker Soak [#47137774879](https://github.com/pengfei-site/GameTest-AI/actions/runs/47137774879)：success，head_sha `621a76699b3b20f3d30ed877870c84a3f6bdc6a0`；6 个独立 Docker Worker × 300 秒，单次 Docker kill 操作同时强杀 3 个不同 Worker 容器，至少 2 个活动 Attempt 真实 lease-expired 并重试；600/600 Task succeeded、602/602 Outbox dispatched、0 failed/pending/dispatching，6/6 Worker 恢复 active。最长故障任务恢复 39.815 秒，故障窗口吞吐 2.21 tasks/s，Claim P50/P95/P99 91 ms / 2.028 s / 4.216 s，E2E P95 3.72 s。
- 同一 Soak 的 CPU quota 利用率峰值 96.01%、内存峰值 76.68%；数据库连接数峰值 25。DB connection peak 25 是观测值，不是连接池饱和证据。
- 同时故障测试覆盖三容器并发强杀和 Attempt/Task/Outbox 恢复，但与连接池饱和测试为两个独立场景，尚未叠加验证“连接池耗尽期间多 Worker 同时故障”。

## 6. G6 剩余测试点与 PR-05 交付计划

本节是 PR-05 唯一的未完成事项清单，也是 G6 后续实施与交付顺序的唯一依据。第 4 节记录已交付实现，第 5 节记录已有 CI / 测试证据。已通过的基础功能、Attempt 完整 lease timeout、既有多 Worker Soak、CPU / 内存压力、单 Engine 连接池耗尽恢复等不重复列为待办；后续整体工作完成后再统一进行阶段复验，本轮按清单推进，不重新打开已通过项目。

### 6.1 G6 后端剩余边界测试

1. **[G6-Backend] Outbox lease 完整周期真实等待**
   - 已有证据：Dispatcher 发布后崩溃、Outbox lease 到期重发与真实 PostgreSQL listener 联合 E2E（#47099053124）；重复通知不产生重复 Attempt。
   - 尚缺边界：现有 Outbox lease 到期仍通过数据库时间推进模拟，不是等待完整 lease 周期。
   - 验收目标：真实等待 lease 到期；lease 到期前不得被其他 Dispatcher 重复领取，到期后可被替代 Dispatcher 重新领取并完成 dispatch；重复 NOTIFY 不产生重复 Attempt，Outbox / Task 最终状态正确收敛。
   - 验收时记录真实等待时长、Dispatcher 实例、Outbox attempt_count、Task / Attempt / Event 结果。

2. **[G6-Backend] SSE 客户端断线恢复与连接资源回收**
   - 已有证据：SSE endpoint、项目级权限、Last-Event-ID、事件序号、keep-alive、终态关闭和 API 层事件顺序测试已实现。
   - 尚缺边界：真实客户端连接中断后使用 Last-Event-ID 恢复的完整生命周期验证，以及断连后轮询任务、数据库 Session 等资源确实释放。
   - 验收目标：客户端断开后服务端停止轮询并释放 Session；客户端重连后不丢失、不重复消费已确认序号之外的事件；终态连接关闭；验证 SSE 与 Worker LISTEN/NOTIFY 通道仍相互独立。
   - 并发连接容量和长时间稳定性专项单独归入生产化，不作为本轮 G6 后端边界阻塞项。

### 6.2 G6 前端与 MVP Demo 交付

3. **[G6-MVP] 前端核心业务流程与 API 集成**
   - 盘点现有前端页面、路由、认证状态和 API client；只补齐 MVP 闭环缺口，不另起平行前端架构。
   - 完成用户登录、组织 / 项目权限范围内进入需求流程、提交需求、查看任务状态 / 进度 / 结果，以及明确展示失败信息的最小页面。
   - 前端通过现有 API 创建和查询 RequirementAnalysis / AITask；保留任务幂等、租户隔离、需求澄清 P0 门禁和现有状态语义。
   - 验收证据：浏览器实际操作记录、关键 API 请求 / 响应、任务 ID、最终分析结果；不得只以组件测试或 Mock API 代替端到端验收。

4. **[G6-MVP] 最小可复现部署与运行说明**
   - 提供单 API + 单 Worker + PostgreSQL 的启动方式、migration 顺序、必需环境变量、SecretStore 密钥安全注入、健康检查、结构化日志和常见故障排查步骤。
   - 连接池按实际进程数核算基础预算；单副本 Demo 配置不构成多副本生产容量承诺。
   - 验证空环境启动、migration、API / Worker 启动、任务执行期间服务重启后的数据库状态恢复，以及错误配置 / Provider 不可用时的可诊断结果。
   - 将实际使用的启动命令和环境变量样例同步到现有部署文档，不新增重复 runbook。

5. **[G6-MVP] 目标 Demo 环境真实 Provider 端到端验收**
   - 已完成本地真实 DeepSeek E2E；本项不重复该次验证，而是在目标 Demo 环境验证真实凭据安全注入、真实用户请求链路和结果展示。
   - 至少覆盖一次成功分析，以及认证失败或超时等一种基本失败呈现；验证可重试失败遵循独立 Attempt / retry 语义。
   - 记录 Provider 类型、非敏感配置摘要、执行环境、Task / Attempt / Event 结果和失败边界；不得在文档、日志或测试产物中记录真实密钥。
   - MVP 验收只证明指定 Demo 环境中的最小业务闭环，不代表生产 Provider 故障矩阵、SLA 或多 Provider 验收完成。

### 6.3 MVP 后生产化验收（保留，不插入当前 G6 阻塞路径）

6. **[MVP 后增强] PostgreSQL 全局连接容量与组合故障 Soak**
   - 已通过单个 SQLAlchemy Engine 的连接池耗尽、获取超时和释放恢复：pool_size=2、max_overflow=0、pool_timeout=1s（#47136147350；最新 Backend CI #47140339315 success）。
   - 已通过 6 个 Docker Worker 同时强杀 3 个容器的独立 Soak（#47137774879）；该测试 DB connection peak 25 是观测值，不是全局连接耗尽证据。
   - 后续按实际 API / Worker 实例数、每实例 pool_size + max_overflow、独立 LISTEN 连接及 migration / 运维连接计算全局连接预算，核对 PostgreSQL max_connections 与保留余量。
   - 再实施真实全局连接限制 / 耗尽与多 Worker 同时故障组合 Soak，采集连接等待 / 超时、吞吐、Claim / E2E P95/P99、Attempt lease 回收、Outbox 收敛和恢复时间。不得把单池测试或独立 Worker 故障 Soak 当作组合验收。

7. **[MVP 后增强] Prometheus 生产监控联调**
   - 部署 Prometheus Server，配置 scrape token、网络隔离、告警规则和通知渠道。
   - 验证 Worker heartbeat、队列积压、Attempt lease、Outbox dispatch、数据库连接池和 Provider 错误等指标的采集、阈值及通知闭环；补齐尚未导出的生产指标。MVP 首版以健康检查和可诊断日志满足基础运行需要。

8. **[MVP 后增强] SecretStore 生产轮换与灾备**
   - 多实例滚动加载完整 keyring，切换 active key；排空旧版本写入者后执行 dry-run、备份、批量重加密和二次 dry-run=0。
   - 验证旧版本密文归零后再移除旧 key；演练 Provider 控制台旧凭据撤销、数据库备份恢复和轮换中断后的恢复流程。MVP 只要求安全注入并一致使用当前有效密钥，不代表生产轮换 / 灾备已验收。

9. **[MVP 后增强] Provider 生产级故障矩阵**
   - 在目标生产部署环境验证真实 Provider 限流、超时、网络重试、响应解析、凭据撤销及供应商侧 key 撤销后的行为。
   - 本地真实 DeepSeek E2E 和 MVP Demo 成功调用均不能替代生产环境故障矩阵验收。

10. **[MVP 后增强] SSE 并发容量与长时间稳定性**
    - 在目标部署拓扑下验证并发连接容量、长时间连接稳定性、资源占用和服务滚动重启行为。
    - 与 6.1 的客户端断线恢复 / 资源回收功能边界测试分开记录；不得用容量测试替代协议正确性测试。

### 6.4 PR-05 交付计划与推进顺序

| 顺序 | 交付批次 | 主要内容 | 交付判定 |
|---|---|---|---|
| 1 | G6-Backend | Outbox lease 完整周期真实等待；SSE 客户端断线恢复与资源回收 | 两项后端边界测试有可复现结果和证据；不重跑已通过的基础测试集 |
| 2 | G6-MVP-Frontend | 登录 / 权限、需求提交、任务状态与结果展示、失败信息 | 前端真实调用现有 API，核心页面流程可操作 |
| 3 | G6-MVP-Integration | 单 API + 单 Worker + PostgreSQL + 真实 Provider 端到端演示、重启恢复、部署说明 | 目标 Demo 环境完成可复现闭环并记录证据 |
| 4 | Post-MVP-Production | 全局 DB 容量组合 Soak、Prometheus 告警、SecretStore 轮换 / 灾备、Provider 生产矩阵、SSE 容量 | 按生产部署目标逐项验收；不作为 MVP Demo 前置条件 |

**推进规则**
- 当前直接进入顺序 1 的 G6-Backend 测试点；完成后转入 G6-MVP-Frontend 和 G6-MVP-Integration。
- 不在本轮重新验收第 4 / 5 节已经有明确通过证据的基础功能；整体交付完成后再统一对照第 7 节进行阶段复验。
- 每个测试点完成后，只同步其对应的第 4 节（如有实现变化）、第 5 节证据、第 6 节状态及受影响的现有设计 / 部署文档。
- 生产化项目保留在本节，不得删除或标记完成；除非发现其成为 Demo 实际阻塞或用户明确调整优先级，否则不提前插队。
- PR-05 仍保持进行中；MVP Demo 达成不等于 PR-05 关闭。全部阶段门槛满足后，再按总计划第 12 节执行最终验收与关闭。

### 6.5 持续要求：文档一致性与阶段收尾

- **2026-12-04 一致性核验与文档校准已完成（docs-only）**：对照字段字典、整体架构、核心 API / 时序、OpenAPI、ORM / Alembic、SecretStore、Worker Runtime 和生产运行手册。修正字段字典的 Outbox 复合租户 FK、request_hash varchar(64) 与 0012 迁移总览；OpenAPI Task / TaskEvent 响应字段；需求分析异步时序路径及事务边界；整体架构中的 Provider / Prompt 物理表名。ORM、Alembic、SecretStore 和 Worker Runtime 的核心实现语义未要求改动。
- 本轮仅更新上述四份既有设计 / 契约文档及本实施记录；未修改代码、未新增文件、未运行测试。生产运行手册中的真实环境轮换 / 灾备、监控联调和 Provider 验收仍是未完成的运行验收，不因静态一致性核验而标记完成。
- 每次实现和验证结果同步更新第 4、5、6、7、8 节及受影响的设计 / 部署文档；MVP Demo 验收通过只表示 MVP 目标达成，不代表 PR-05 关闭。全部 PR-05 阶段验收门槛满足后，才按总计划第 12 节执行关闭验收。

## 7. 阶段验收门槛

- PostgreSQL 16 空库可升级到 head，重复升级无变化，Alembic check 干净。
- SecretStore 加解密、篡改/错误密钥/缺失密钥 fail closed、多版本 keyring、旧版本读取、批量重加密和 Provider credential revoke 均有代码与 CI 证据；生产多实例轮换、旧 key 移除和灾备恢复仍须真实环境验收。
- Prompt 发布后不可变；任务执行使用创建时冻结的 Provider endpoint、Model 参数和 Prompt Version。
- Provider Config disabled 与 credential revoke 语义分离；撤销阻止撤销后开始的新执行（包括已排队快照），替换凭据显式清除撤销状态；在途 HTTP 请求和供应商侧 key 撤销边界已记录。
- Provider Adapter 覆盖成功、认证、限流、客户端错误、服务端错误、网络异常和无效响应；网络调用不持有数据库事务；真实 Provider 生产验收单独记录。
- Worker 进程 heartbeat 与 Attempt heartbeat/lease 分离；内部 Prometheus endpoint 有强 Token 保护；生产 Prometheus Server、scrape、告警和通知渠道联调通过。
- 同租户隔离、跨租户外键拒绝；配置读写权限符合 RBAC。
- 幂等重复请求返回同一结果；并发同键创建不会产生重复 Analysis / AITask；同 key 不同 payload 返回 409。
- Outbox 与任务原子提交；Dispatcher claim 后中断、lease 最大次数、双 Dispatcher SKIP LOCKED/活动 lease、OS 子进程 SIGKILL、Docker Worker 容器替换恢复、PostgreSQL listener 断线/重连、真实 Outbox 通知唤醒和重复 NOTIFY 不产生重复 Attempt 均已有测试证据。
- **已完成**完整 Attempt lease timeout 等待：Backend CI #47101274521 的 Docker E2E 真实等待 PostgreSQL Attempt lease 到期后才恢复；Outbox lease 到期重发与真实 listener 的组合 E2E 已由 #47099053124 覆盖，但 Outbox lease 本身仍使用时间推进模拟。
- 12 Worker × 120 轮 / 1440 Task 同进程高并发基线已通过 Backend CI #47106100841；6 个独立 Docker Worker / OS 进程持续运行 600 秒、2400 Task、单容器 SIGKILL 替换恢复的 Soak（#47112964974）；CPU/内存双资源高压（#47124097376）；连接池 2/0/1s 的真实池耗尽/超时/释放恢复（Backend CI #47136147350）；6 Worker × 300 秒、同时强杀 3 Worker 的 Soak（#47137774879）。连接池测试仍未覆盖多 Worker 业务负载下的全局连接容量。
- Attempt 重试独立、退避和最大次数生效；TaskEvent 序号唯一且不可修改/删除。
- RequirementAnalysis 只允许首次 queued/running → succeeded 写入结果；最终化后快照不可修改/删除；成功/失败/取消状态一致。
- SSE 支持 Last-Event-ID 续传、单调序号、终态关闭和项目级权限隔离；客户端恢复、资源回收和负载测试通过。
- Ruff、mypy、pytest、Backend CI、OpenAPI CI 通过；生产 Provider、密钥轮换、监控和故障注入的运行验收另行完成。
- 以上门槛全部满足前，PR-05 保持进行中，不得关闭。

## 8. 阶段交接与新聊天启动提示

> 本节是 PR-05 当前唯一的交接记录和新会话入口。阶段交接与实施事实统一维护在本文件，避免把“已交付记录”和“交接记录”拆成两份互相漂移的文档。

### 8.1 当前交接快照

- 本次一致性校准的提交前核对基线：分支 HEAD 为 `9c90d3580d9a49e1ca3bb61d53c81df4b4477782`。此前四份既有文档的 docs-only 提交依次为字段字典 `4a210ba4f1cf68bfac6b33ae0437ab6ebc9790c0`、OpenAPI `a6207f1c4ebc663cfe0c88986f1b7a00c2cccf17`、核心 API / 时序 `f1aa3f112c9ad85817cd639c39f09236fecbd2c9`、整体架构 `9c90d3580d9a49e1ca3bb61d53c81df4b4477782`。本记录随后提交；最终 HEAD 必须以 GitHub 实时分支查询为准。所有提交均为 docs-only，不代表 Backend CI / OpenAPI CI 已对这些文档提交执行。
- 本次调整仅修改现有 PR-05 实施记录与 V2.0 总计划；未修改代码、未启动测试、未新增文档。MVP Demo 是当前优先交付目标；PR-05 仍进行中，MVP 达成不自动关闭 PR-05。

- 项目：GameTest AI V2.0.0
- 仓库：`pengfei-site/GameTest-AI`
- 分支：`refactor/v2.0.0-architecture`
- 阶段：G5 / PR-05 AI Platform & Async Tasks
- 状态：**进行中，不得关闭**；当前优先目标为 MVP Demo 最小端到端闭环，PR-05 生产级增强验收继续保留在第 6 节，不作为 MVP Demo 的默认阻塞项。
- 连接池专项 Backend CI #47136147350 success（head_sha=a76eddbe5fb8e5b3358db838061fea0bfeb1c472；45 passed / 2 skipped；Docker Recovery E2E 1 passed）。同时故障 Soak #47137774879 success（head_sha=621a76699b3b20f3d30ed877870c84a3f6bdc6a0；6 Worker × 300 秒；3 个 Worker 容器同时 SIGKILL；600/600 Task succeeded、602/602 Outbox dispatched；最长恢复 39.815 秒、故障窗口吞吐 2.21 tasks/s）。
- 文档同步后分支 HEAD 为 docs-only 提交；当前高内存 Worker Docker Soak 的 head_sha 是 986f151981dd85a77cd4cdd84d25495611b73372，不等于 docs-only HEAD。必须区分代码验证 SHA 与文档 HEAD，并在新会话重新读取实时状态。
- 最新 Backend CI：[#47140339315](https://github.com/pengfei-site/GameTest-AI/actions/runs/47140339315)，success，head_sha=95f7ccc0fcc9b80f447982af450dd68f916de006，45 passed / 2 skipped，新增连接池饱和测试通过；Docker Worker Recovery E2E 1 passed。
- 已完成 CPU 高负载 / 故障吞吐 Soak：[#47121838245](https://github.com/pengfei-site/GameTest-AI/actions/runs/47121838245)，success，head_sha=66fb57d9d3680147b9d9f51c6a3de6d032eac617；内存峰值 39.20%，未达到高内存阈值。
- CPU / 内存双资源压力 Worker Docker Soak：[#47124097376](https://github.com/pengfei-site/GameTest-AI/actions/runs/47124097376)，success，head_sha=986f151981dd85a77cd4cdd84d25495611b73372；使用 320 MiB 压力内存，CPU quota 利用率峰值 96.24%、内存峰值 76.81%，通过 70% 双资源阈值。
- 三 Worker 同时故障 Soak：[#47137774879](https://github.com/pengfei-site/GameTest-AI/actions/runs/47137774879)，success；6 个独立 Docker Worker × 300 秒，单次注入同时强杀 3 个 Worker 容器；至少 2 个 Attempt 经真实 lease timeout 后创建新 Attempt，600/600 Task succeeded、602/602 Outbox dispatched、最长故障任务恢复 39.815 秒，故障窗口吞吐 2.21 tasks/s。
- 既有 600 秒多进程基线 Worker Docker Soak：[#47112964974](https://github.com/pengfei-site/GameTest-AI/actions/runs/47112964974)，success；6 个独立 Docker Worker / OS 进程持续 600 秒，2400 Task 全成功，单容器强杀/替换恢复成功；2401 Outbox 全部 dispatched，P95 claim 196 ms、P99 247 ms、P95 end-to-end 579 ms，数据库连接峰值 25。该轮资源采样未达到饱和。
- 先前 Attempt lease 真实等待证据仍为 Backend CI [#47101274521](https://github.com/pengfei-site/GameTest-AI/actions/runs/47101274521)，success；Docker E2E 1 passed in 41.84s。OpenAPI Contract CI [#47085193961](https://github.com/pengfei-site/GameTest-AI/actions/runs/47085193961)，success。
- OpenAPI Contract CI 最新成功：[#47085193961](https://github.com/pengfei-site/GameTest-AI/actions/runs/47085193961)，success，验证 SHA `4e4adc9e56a478551f0ea5a8800fbb77eed283cd`；当前 HEAD 的 OpenAPI 文件 blob SHA 与该验证提交一致（`f060b62856c732cbf5f91b67dd8c3e96f110f813`），本次无新 OpenAPI workflow run。
- 重要可信度边界：以上 CI 验证代码 SHA，不代表后续 docs-only HEAD 本身运行过 CI。新会话必须重新读取分支 HEAD、最近提交、文件变更和最新 workflow，不得沿用本节 SHA 作为实时状态。

### 8.2 新聊天启动提示

在同一 Project 中开启新聊天后，复制以下提示：

> 继续 GameTest AI V2.0.0 项目。请先读取当前 Project 历史和 GitHub 仓库 pengfei-site/GameTest-AI，核对分支 refactor/v2.0.0-architecture 的最新 HEAD、最近提交、文件变更、Backend CI 和 OpenAPI CI；不要信任本提示或历史记录中的 SHA，必须重新核对 workflow 的 head_sha 是否等于当前 HEAD。
>
> 当前交付策略已调整为 **MVP Demo 优先**，但工程工作流和文档纪律不变。先阅读 docs/V2.0 实际建设总计划与交付管理规范.md 第 1、3、11、12 节，以及 docs/implementation/PR-05-AI平台与异步任务建设记录.md 第 1～8 节；再核对 ADR-020、整体架构、领域模型、字段字典、核心 API 契约、ORM/Alembic 拆分、SecretStore、local Provider E2E 和 Worker Runtime 文档。PR-05 的实施、唯一待办清单、阶段交接和新聊天提示统一以 PR-05-AI平台与异步任务建设记录.md 为准，不新建重复清单或交接文件。
>
> 当前仍处于 G5 / PR-05，必须保持进行中，不得标记完成。当前首要目标不是继续扩大压力测试，而是盘点并打通 MVP Demo 最小业务闭环：用户登录/权限 → 提交需求 → API 持久化并创建任务 → Worker 调用真实 Provider → 用户读取任务状态和分析结果；同时验证目标 Demo 环境启动、基本失败呈现、重启后数据恢复。先核对前端、API、PostgreSQL migration、Provider 配置、Worker 和部署说明的真实状态，只修复阻塞闭环的缺口，不擅自扩大范围。
>
> 第 6 节是 PR-05 唯一未完成事项清单。第 6 节标记为 [MVP 阻塞] 的事项优先处理；标记为 [MVP 后增强] 的全局数据库连接容量/组合 Soak、Outbox lease 完整周期真实等待、生产 Prometheus 告警联调、SecretStore 生产轮换与灾备、生产 Provider 完整验收、SSE 可靠性与容量测试继续保留，不得删除或虚假标记完成，也不得在 MVP Demo 之前自行插队执行，除非新发现的实际阻塞或用户明确调整优先级。
>
> MVP 不得破坏既有不变量：PostgreSQL 是 AITask、Attempt、TaskEvent、OutboxEvent 的持久化事实来源；AITask.status 是执行状态权威；每次重试创建新 Attempt；TaskEvent append-only；Outbox 与任务创建同事务；Dispatcher 至少一次投递；LISTEN/NOTIFY 只用于唤醒，数据库 polling 是可靠回退；SSE 与 Worker 通知通道相互独立；需求澄清 P0 门禁、租户隔离和幂等语义保持有效。
>
> 每次代码/测试/部署实施前先确定现有文档位置；实施或验证后立即同步第 4、5、6、7、8 节和受影响的现有文档；每次提交后核对代码 diff、文档 diff、GitHub HEAD 和 workflow。第 6 节仍是唯一待办权威清单。不得为 MVP 新建平行的计划/交接文档，不得把延期写成完成。MVP Demo 达成不等于 PR-05 完成；PR-05 关闭仍须满足第 7.2 节及总计划第 12 节。
