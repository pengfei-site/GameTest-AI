# PR-05：AI Platform / Async Tasks 实施记录

- 阶段：G5
- 状态：进行中（SecretStore、AI 配置模型、任务持久化、基础 Worker/Dispatcher 与任务查询/取消 API 已分批交付；真实模型执行链路仍未完成）
- 目标分支：`refactor/v2.0.0-architecture`
- 启动 HEAD：`636779304ac0cda39954f9db771828471a4aebd7`
- 最新通过 Backend CI 的代码提交（第一批）：`b606881e3d3fa32e27c788318572d39c6d41701a`
- 第二批 Backend CI 验收提交：`de203486c2b6a866f1fef52186e89cd9119000d4`
- 第二批 OpenAPI CI 验收提交：`bf6943bcf29518ee7c0167c14f14b5d8a56a403d`
- 本次记录更新前分支 HEAD（OpenAPI 合约提交）：`bf6943bcf29518ee7c0167c14f14b5d8a56a403d`
- 实施记录同步提交：`ef195e14964b3e5ae7fb2a33d53c29f427b31387`
- 本次记录更新只同步实施进度与验收状态，不改变后端代码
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
### 当前未执行/未验证

- 尚未将需求分析创建流程改为 queued Analysis + AITask + Outbox + Idempotency 原子提交；真实 RequirementAnalysis 异步集成未完成。
- 尚未实现可运行的常驻 Worker/Dispatcher 进程入口、调度部署配置与运行监控。
- 未完成 SSE 实时任务事件流。
- 未执行生产环境密钥注入、轮换或灾备演练。

## 6. 剩余实施顺序

1. 补强配置 API 的 RBAC、跨租户、并发和错误路径测试；评估 Prompt Template 元数据启停 API 是否纳入本批。
2. Provider adapter interface 与至少一个真实兼容协议实现；网络调用不得处于长 DB 事务。
3. RequirementAnalysis 真实异步任务：创建 queued analysis + task + outbox + idempotency 原子提交；Worker 成功后落 analysis snapshot/questions；失败/取消状态一致。
4. 实现常驻 Worker/Dispatcher 进程入口、配置、监控与部署/故障恢复说明；补并发、崩溃恢复和重复投递测试。
5. 完成 SSE 实时事件流、字段字典、架构/时序文档与全阶段验收。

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
