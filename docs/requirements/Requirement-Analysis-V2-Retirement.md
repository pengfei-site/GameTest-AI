# Requirement Analysis V2 退役决策

- 状态：代码退役与本地针对性验收已完成；正式 RA1 Worker 执行仍受 Gate 关闭约束
- 生效目标：Requirement Analysis 1.0 成为唯一正式需求分析契约
- 决策范围：废除 Requirement Analysis Schema 2.0 的新建、执行、Prompt、Schema 和结果验证业务支持；保留历史数据与审计记录
- 名称边界：本决策只针对需求分析 Schema 2.0，不涉及 GameTest-AI 平台 V2.0 架构、其他业务模块或 `legacy-v1` 历史资料

## 冻结决策

1. 新需求分析只接受 `analysis_contract_version=requirement-analysis-1.0` 与 `analysis_schema_version=1.0`。
2. V2（Schema `2.0`）以及无正式契约的旧 API 请求不得创建新分析。
3. V2 Prompt、Schema、Executor 分支、ResultWriter 分支和旧 V2 G4 真实 Provider Runner 不再保留。
4. 历史 V2 分析记录、结果 JSON、执行快照、Question、Resolution Event 和 PromptVersion 记录不物理删除、不重写。
5. 历史 V2 分析以及无正式契约的 Schema-only 旧分析只允许读取；不得追加澄清事件，也不得作为 Requirement Analysis 1.0 的确认澄清输入。
6. 数据库中的 `analysis_schema_version` 等历史身份字段继续保留，用于识别和读取旧记录。

## 数据库迁移边界

不回滚或删除历史 Alembic 迁移。尤其 `0017_requirement_question_v2_metadata` 引入的 Question 元数据字段仍由现有 Question 模型和 Requirement Analysis 1.0 的持久化链路使用；迁移文件属于不可变历史，不因 V2 业务退役而撤销。

本次退役不删除列、不改写旧行、不清空数据库，也不对历史 V2 结果进行 V1 转换。

## Gate 与 Provider 安全边界

- `REQUIREMENT_ANALYSIS_CONTRACT_ENABLED` 继续保持 `False`。
- 本次代码清理不代表批准启用 Requirement Analysis 1.0。
- 不创建正式分析任务，不调用真实 Provider。
- 依赖 Requirement Analysis 执行的 Docker Worker 恢复 E2E 在 Gate 关闭期间跳过；不得通过旧 Schema-only 路径绕过 Gate。
- V1 样本回归、Gate 启用和真实 Provider 验证仍需独立授权。

## 当前验收记录

- 本地针对性测试：`25 passed, 1 skipped`；唯一跳过项为依赖正式 RA1 Worker 任务执行的 Docker Worker 恢复 E2E，原因是 Gate 仍关闭。
- Backend CI：目标分支代码收口提交对应的 Backend CI 已通过；Docker Worker 正式 RA1 执行路径未因测试跳过而视为通过。
- 当前 Gate：`REQUIREMENT_ANALYSIS_CONTRACT_ENABLED=False`。本记录不构成启用授权。

## 验收标准

- 新建 API 不接受 V2 或旧版无契约请求。
- 服务层在数据库访问前拒绝 V2 身份。
- Worker 只执行带正式 RA1 Contract Identity 的快照；缺失契约或 V2 快照均拒绝执行。
- ResultWriter 只接受正式 RA1 身份、Prompt 快照和结果载荷。
- Schema-only 1.0 的旧创建入口、幂等兼容键和 Executor 解析分支已移除。
- V2 历史记录仍可通过只读查询接口读取。
- 历史 V2 分析的澄清写入被拒绝。
- V1 的 Schema、Prompt、54 项规则和业务流程保持不变。
