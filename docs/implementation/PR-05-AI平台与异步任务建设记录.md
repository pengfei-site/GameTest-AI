# PR-05：AI Platform / Async Tasks 实施记录

- 阶段：G5
- 状态：进行中（SecretStore 与 AI 配置 ORM/Migration 第一批交付已完成）
- 目标分支：`refactor/v2.0.0-architecture`
- 启动 HEAD：`636779304ac0cda39954f9db771828471a4aebd7`
- 最新代码验收提交：`4b67086a4f285e2ccca7d7489e29b326d7b2655f`
- 最新文档提交（本记录更新前）：`c14c6c93c8859897b3fd3f27982777ace1ea2b71`
- 关联决策：ADR-020；PR-04 澄清并发语义见 ADR-019

## 1. 阶段目标

建设 Provider/Model/Prompt 配置、异步 AI Task、Attempt/Event、Outbox、幂等与 Worker；将真实 AI 分析任务接入 PR-04 RequirementAnalysis，并保留需求澄清的既有不变量。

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
- 支持构造多版本 keyring；Settings 工厂首期仅装载 active key。完整轮换运维流程仍待建设。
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
- Catalog 首期 seed 一个 OpenAI-compatible adapter 类型；真实 Provider 网络 adapter 和配置 API 尚未实现。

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

### 当前未执行/未验证

- 未接真实 Provider API 或外部模型。
- 未实现任务状态机、Attempt/Event、Outbox、IdempotencyRecord、Dispatcher、Worker。
- 未实现 Provider/Model/Prompt 的 Service/API。
- 未完成 RequirementAnalysis 与 AI Task 的真实异步集成及后置 FK。
- 未执行生产环境密钥注入、轮换或灾备演练。
- OpenAPI 本阶段接口尚未扩展；因此当前 PR-05 尚无新的 OpenAPI CI 验收。

## 6. 剩余实施顺序

1. Provider Config / Model Config / Prompt Template / Prompt Version Service 与 API，完善权限与密钥 AAD 管理。
2. Migration 0008：AITask、Attempt、Event、Outbox、Idempotency；补 TaskEvent append-only trigger、task/event sequence 并发安全。
3. 任务状态机、事件追加、幂等 Service 与 API；明确租户/项目 scope。
4. Outbox dispatcher、SKIP LOCKED claim、lease/heartbeat、重试/退避、取消与崩溃恢复。
5. Provider adapter interface 与至少一个真实兼容协议实现；网络调用不得处于长 DB 事务。
6. RequirementAnalysis 真实异步任务：创建 queued analysis + task + outbox + idempotency 原子提交；Worker 成功后落 analysis snapshot/questions；失败/取消状态一致。
7. 补 AI 配置/任务 API OpenAPI、字段字典、架构/时序文档、集成和并发测试。

## 7. 阶段验收门槛

- 空 PostgreSQL 16 数据库可升级到 head，重复升级无变化，Alembic check 干净。
- SecretStore 正常加解密、错误密钥/篡改密文/缺失密钥 fail closed；密钥与明文不出现在日志/API/数据库。
- Prompt 发布后不可变，任务执行读取创建时快照。
- 同租户隔离、跨租户外键拒绝。
- 幂等重复请求返回同一结果；同 key 不同 payload 409。
- Outbox 与任务原子提交；重复投递不重复执行；崩溃后 lease 可回收。
- Attempt 重试独立、退避和最大次数生效；TaskEvent 序号唯一且不可修改/删除。
- PR-04 Analysis 成功/失败/取消状态一致，澄清和 reopen 规则不回归。
- Ruff、mypy、pytest、Backend CI、OpenAPI CI 通过。

## 8. 阶段交接

本阶段结束时按总计划第 12 节强制执行：回读 GitHub HEAD、最新 CI、更新总计划与本记录、写交接记录及新聊天提示。新会话必须重新读取仓库状态。当前阶段仍在进行中，不得将 PR-05 标记完成。
