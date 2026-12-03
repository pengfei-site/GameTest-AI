# ADR-020：PR-05 AI Platform 与异步任务执行边界

- 状态：已接受（SecretStore 决策）；其余任务执行约束作为 PR-05 实施基线
- 日期：2026-12-02
- 阶段：PR-05 / G5

## 背景

PR-04 已交付需求文档、版本、分析快照和澄清事件。分析记录中的 `prompt_version_id`、`model_config_id`、`ai_task_id` 暂为 nullable，真实模型调用与任务执行尚未实现。PR-05 需要建立 Provider 配置、Prompt 版本、异步任务生命周期、可靠投递和 Worker 执行能力。

## 决策

### 1. Provider Secret 抽象（用户已明确采纳）

- 业务层只依赖统一 `SecretStore` 协议，不直接读取环境变量或数据库密文。
- 首期实现应用级 AES-256-GCM 适配器。
- 主密钥通过部署环境变量注入，必须解码为恰好 32 bytes；禁止写入数据库、仓库、日志、错误响应或任务事件。
- 每条密文使用随机 96-bit nonce；密文信封保存版本标识、key version、nonce 与 ciphertext/tag，采用固定 AAD 绑定组织、Provider 配置 ID 与 Secret 名称。
- 解密失败统一返回不含密文/密钥材料的安全异常；不回退到明文、不忽略错误。
- 缺失或非法主密钥时，应用在启用加密 SecretStore 的配置路径上 fail closed；不允许静默生成开发密钥。
- SecretStore 支持按 key version 读取，以便密钥轮换；轮换/重加密操作与部署密钥保管流程分离。
- 后续云 Secret Manager 通过新适配器接入，不改变 Provider Service/API 的业务接口。

### 2. 配置与执行快照

- Provider 表示供应商类型/能力；Provider Config 是组织范围内的连接配置；Model Config 是组织范围内模型参数配置。
- Provider 凭据与非敏感连接元数据分离；API 仅返回 secret 是否已配置、更新时间或版本摘要，不返回密文。
- Prompt Template 是逻辑名称；Prompt Version 是不可变内容版本。发布后禁止原位修改，更新必须创建新版本。
- AITask 创建时固定 provider config、model config、prompt version 的引用及必要执行参数快照。后续配置修改不得改变已排队任务的执行语义。
- 配置禁用只影响新任务；已创建任务按创建时快照执行，除非其 Provider 凭据已被安全撤销。

### 3. 任务状态与 Attempt

- Task 状态遵循冻结 API/字段字典：queued、running、succeeded、partial、failed、cancel_requested、cancelled。
- Attempt 独立记录每次执行，重试创建新 Attempt，不覆盖历史；每次任务执行最多一个活动 Attempt。
- 任务状态变更与 TaskEvent 追加在同一数据库事务中完成；事件按 task 维度单调递增序号。
- TaskEvent 只追加，不更新/删除。
- Worker 领取任务使用 PostgreSQL 行锁与 `FOR UPDATE SKIP LOCKED`；通过 lease/heartbeat 和超时回收处理 Worker 崩溃。
- 最大尝试次数、指数退避上限和任务超时由配置快照或受控系统配置决定；不可重试错误直接终结。
- 取消请求对 queued 任务立即生效；running 任务转为 cancel_requested 并进入协作式取消流程，Provider 请求无法中断时在响应后丢弃结果并落为 cancelled。

### 4. Outbox 与投递

- 创建任务、幂等结果和 Outbox 事件在一个数据库事务中原子提交。
- Dispatcher 至少一次投递；重复投递由 Worker 以 task_id 幂等领取。
- Outbox 状态遵循字段字典：pending/dispatching/dispatched/failed、可重试次数、下次投递时间与 lease。
- Outbox 不是任务状态事实来源；AITask 是事实来源，TaskEvent 是不可变审计轨迹。

### 5. 幂等

- 幂等作用域采用 `(organization_id, actor_user_id, endpoint_key, idempotency_key)`，避免不同用户/端点的键空间冲突。
- 同一作用域、同一请求摘要返回首次创建结果；同键不同请求摘要返回 409。AITask 不再使用仅 organization_id + idempotency_key 的唯一约束，幂等唯一性由 idempotency_records 的四元组约束承担。
- 幂等记录与任务创建同事务写入；保留期可配置，清理不得删除仍被活跃任务引用的记录。
- 领域内关联任务仍通过 organization/project 复合约束防止跨租户引用。

### 6. PR-04 需求分析接入

- PR-04 现有结构化分析快照写入路径保留为内部结果持久化能力，不再作为真实 AI 分析的对外执行入口。
- 创建需求分析任务时先创建 queued Analysis 与 AITask/Attempt 初始记录/Outbox；Worker 成功后在事务中写入不可变分析结果和问题快照，并标记 succeeded。
- Worker 失败/取消时同步 Analysis 状态；不得留下伪造的 succeeded 结果。
- Analysis 关联 Prompt Version、Model Config 和唯一 AITask 的 FK 在 PR-05 migration 中补齐。
- 澄清 revision/reopen 语义保持 ADR-019 不变；PR-06 仍负责生成上下文快照的实际执行冻结。

## 影响

- 新增 AI Provider、Provider Config、Model Config、Prompt Template、Prompt Version、AITask、AITask Attempt、AITask Event、Outbox、Idempotency 等表和迁移。
- 新增 SecretStore、Provider adapter、任务调度/dispatcher/worker 模块及运维配置。
- 更新 OpenAPI、字段字典、领域模型、API 时序、Worker 运维文档和 CI。
- 新增密钥加解密、密钥错误、任务状态机、事件追加、租户隔离、幂等冲突、重复投递、重试、lease 回收和 Outbox 原子性测试。

## 安全与回滚

- 任何 Secret 均不得写入日志、TaskEvent、异常文本、测试快照或 OpenAPI 示例。
- 密钥丢失意味着对应密文不可恢复；部署必须备份/托管主密钥并制定轮换演练。
- Migration 采用向前兼容的新增表/外键；先创建 AI 表，再为 PR-04 引用增加 FK。回滚代码前不得删除已被任务引用的配置或 Prompt Version。
- 不迁移旧 SQLite，不引入 Reviewer/审核状态，不修改 release/v2.0.0。


### 7. 首期 PostgreSQL LISTEN/NOTIFY + Polling 实现边界（2026-12-03 实施校准）

- 首期不引入 Redis/Celery 作为任务投递的必要依赖。PostgreSQL 是 AITask、TaskEvent、OutboxEvent 的持久化事实来源；Outbox 行是待投递工作的可靠记录。
- Dispatcher 通过数据库轮询领取 pending 或 lease 已过期的 OutboxEvent，使用事务内行锁与 `FOR UPDATE SKIP LOCKED` 完成 claim，并在提交 lease 后、数据库事务之外执行 Publisher。
- 首期 Publisher 使用 PostgreSQL `pg_notify('gametest_ai_task_ready', ...)` 发出轻量唤醒信号。通知 payload 只用于提示 Worker 有工作可检查，不承载任务正文、凭据或权威状态，也不作为可靠消息队列。
- Worker 使用专用 PostgreSQL LISTEN 连接接收通知；通知到达后提前唤醒任务检查循环。Worker 同时保留按 `AI_WORKER_POLL_INTERVAL_SECONDS` 进行的数据库轮询，因此通知丢失、监听断线或数据库连接重建不会导致任务永久丢失。
- LISTEN/NOTIFY 是低延迟优化，不是持久化、确认、重放或 exactly-once 机制。任务执行仍以 AITask 状态、Attempt 活动唯一约束、lease/heartbeat 和 TaskEvent 为准；重复通知/重复投递必须安全。
- Dispatcher 自身通过 `AI_OUTBOX_POLL_INTERVAL_SECONDS` 轮询 Outbox；Worker 的 LISTEN 监听不替代 Dispatcher 轮询，也不负责 Outbox 状态推进。
- 连接断开后 listener 自动重连；重连后仍由 Worker 的数据库轮询补齐监听期间错过的唤醒。进程中断后的恢复依靠 Outbox lease 到期重领及 Attempt lease 到期回收。
- PostgreSQL channel 名称、通知 payload 格式属于内部基础设施实现，不构成公开 API 契约。首期仅面向当前 PostgreSQL 部署；未来如引入 Redis、Celery 或外部消息代理，必须通过 ADR 评估，不得改变 Outbox 原子提交与消费者幂等语义。

本节是首期已实现边界；生产环境独立进程强杀/容器重启、多 Worker 压力、生产监控和告警仍按 PR-05 验收记录列为待验证事项。

## 2026-12-03 SecretStore 轮换与凭据撤销实现边界补充

本节是 ADR-020 已接受决策的实现细化，不改变首期 AES-256-GCM / AAD / fail-closed 基线：

- `AI_SECRET_ENCRYPTION_KEYRING` 使用 JSON key-version → Base64 32-byte key 映射；`AI_SECRET_ENCRYPTION_KEY_VERSION` 决定活动写入版本。旧版 `AI_SECRET_ENCRYPTION_KEY` 保留兼容。
- API 与 Worker 必须持有同一组仍需读取的 key versions。切换活动版本前先部署完整 keyring 并排空旧写入进程。
- `python -m app.ai_platform.rotate_secrets` 以批次重加密 Provider credential envelope，保持原 AAD；dry-run 验证可解密性且不提交数据库变更。旧 key 只有在数据库无旧 envelope、所有实例完成滚动和备份恢复验证后才能从运行时 keyring 移除。
- Provider Config disabled 与凭据撤销是不同操作。新增 `credential_revoked_at / credential_revoked_by / credential_revocation_reason` 与 `POST .../credentials/revoke`，撤销阻止之后开始的所有执行，包括已排队任务快照；替换凭据会显式清除撤销状态。
- 撤销无法保证中断已发出的 Provider HTTP 请求，也不替代在供应商控制台撤销泄露的 API Key。供应商侧自动撤销、审批流和独立不可变审计日志不属于本次实现范围。
- 代码和集成测试通过仅证明实现路径，不证明生产密钥轮换、旧 key 销毁或灾备演练完成。
