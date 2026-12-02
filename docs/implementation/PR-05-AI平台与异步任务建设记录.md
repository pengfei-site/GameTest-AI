# PR-05：AI Platform / Async Tasks 实施记录

- 阶段：G5
- 状态：进行中（设计基线已确认，代码实施待完成）
- 目标分支：`refactor/v2.0.0-architecture`
- 启动 HEAD：`636779304ac0cda39954f9db771828471a4aebd7`
- 关联决策：ADR-020；PR-04 澄清并发语义见 ADR-019

## 1. 阶段目标

建设 Provider/Model/Prompt 配置、异步 AI Task、Attempt/Event、Outbox、幂等与 Worker；将真实 AI 分析任务接入 PR-04 RequirementAnalysis，并保留需求澄清的既有不变量。

## 2. 已确认决策

1. SecretStore 统一接口；首期应用级 AES-256-GCM；32-byte 主密钥由部署环境注入，不入库、不提交、不记录日志；后续可替换云 Secret Manager。
2. 已发布 Prompt Version 不可变；更新创建新版本。
3. 任务创建时冻结模型/Provider/Prompt 的执行参数快照。
4. TaskEvent append-only、task 维度单调序号；状态变更和事件同事务。
5. Attempt 每次重试独立留痕；Outbox 与任务创建同事务；Dispatcher 至少一次投递。
6. 幂等作用域为 organization + actor + endpoint + key；同键不同请求摘要返回冲突。
7. Worker 使用 PostgreSQL SKIP LOCKED、lease/heartbeat 与超时回收。
8. PR-04 的 reopen、clarification revision 和分析版本隔离语义不变。

## 3. 实施范围

- AI Provider catalog / organization Provider Config / Model Config
- SecretStore 协议与 AES-GCM adapter
- Prompt Template / immutable Prompt Version
- AITask / Attempt / Event / Outbox / Idempotency
- Worker claim、lease、heartbeat、retry、cancel、dispatcher
- PR-04 AI nullable refs 的外键集成及真实异步需求分析流程
- API、OpenAPI、数据库迁移、单元/集成/并发/契约测试
- 配置、密钥部署、Worker 运行和故障恢复文档

## 4. 验收门槛

- 空 PostgreSQL 16 数据库可升级到 head，重复升级无变化，Alembic check 干净。
- SecretStore 正常加解密、错误密钥/篡改密文/缺失密钥 fail closed；密钥与明文不出现在日志/API/数据库。
- Prompt 发布后不可变，任务执行读取创建时快照。
- 同租户隔离、跨租户外键拒绝。
- 幂等重复请求返回同一结果；同 key 不同 payload 409。
- Outbox 与任务原子提交；重复投递不重复执行；崩溃后 lease 可回收。
- Attempt 重试独立、退避和最大次数生效；TaskEvent 序号唯一且不可修改/删除。
- PR-04 Analysis 成功/失败/取消状态一致，澄清和 reopen 规则不回归。
- Ruff、mypy、pytest、Backend CI、OpenAPI CI 通过。

## 5. 当前进度与验证

- 已核对启动 HEAD、PR-04 最终 CI 与基线文件。
- 最新代码验收提交：`4b67086a4f285e2ccca7d7489e29b326d7b2655f`；CI 自动格式化提交：`d41c46ca38152bf79ff8ec066bd8885593b49331`。
- 已创建 ADR-020 记录本阶段架构边界和用户批准的 SecretStore 决策。
- 已实现 `SecretStore` Protocol、AES-256-GCM 适配器、部署密钥配置项与安全配置工厂；包含随机 nonce、AAD、key version、密文篡改/上下文错误拒绝及缺失密钥 fail-closed。
- 已增加 `cryptography` 运行依赖；Backend CI 自动更新 `uv.lock` 与 pip requirements 导出文件。
- 已增加 SecretStore 单元测试和部署配置说明。
- Backend CI #46913683962 对代码提交 `b78ae906b04ac2c919a3908acfb5a7d6615aa404` 全部成功：依赖锁一致性、Ruff format/check、mypy、PostgreSQL 16 空库迁移/重复升级/Alembic check、pytest 均通过。CI 测试总数以运行日志为准，本记录不推测数量。
- 本阶段仍未实现 Provider/Model/Prompt ORM/API、任务状态机、Attempt/Event、Outbox、幂等存储、Dispatcher/Worker 与真实 Provider 调用。
- 尚未完成代码、Migration、API、Worker 与测试；不得将本阶段标记完成。
- 启动时 PR-04 代码验收：Backend CI #46909285325（15 passed）；OpenAPI CI #46908833696 成功。最新文档 HEAD 为启动 SHA，不应混同为代码验收 SHA。

## 6. 阶段交接

本阶段结束时按总计划第 12 节强制执行：回读 GitHub HEAD、最新 CI、更新总计划与本记录、写交接记录及新聊天提示。新会话必须重新读取仓库状态。
