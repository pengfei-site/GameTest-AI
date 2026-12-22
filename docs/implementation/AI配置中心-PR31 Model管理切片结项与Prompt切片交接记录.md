# AI 配置中心 PR #31 Model 管理切片结项与 Prompt 切片交接记录

- 日期：2026-12-22
- 仓库：`pengfei-site/GameTest-AI`
- 目标分支：`refactor/v2.0.0-architecture`
- PR：[#31 AI Configuration: gated Model management](https://github.com/pengfei-site/GameTest-AI/pull/31)
- PR 最终 head SHA：`9141b00eb10c42017839b13df29b58b538912636`
- Merge Commit：`e7e7f557c73b13b33296e41598d30f2b9bc52f3d`

## 1. PR #31 已交付范围

- Model 管理列表状态增强。
- Model 创建、编辑、启用和停用；不提供 Model 删除。
- 同一组织 + 同一 Provider + 同一 `model_code` 唯一；数据库约束为 `UNIQUE (organization_id, provider_config_id, model_code)`。
- `model_code` 按 `strip()` 后精确匹配，不额外做大小写转换；不同 Provider 可使用相同编码。
- 创建 Model 或重新启用 Model 时校验 Provider active、Catalog enabled、凭据已配置且未撤销，以及 Adapter 所需 Base URL。
- Provider 后续不可用时不自动改写 Model `is_enabled`；页面展示 Provider 不可用，运行时拒绝调用；Provider 恢复后不要求重建 Model。
- Model 创建后 Provider 归属不可修改；换 Provider 需要创建新的 Model 配置。

## 2. Gate、权限与审计

- Model 写入必须同时满足 `AUDIT_WRITES_ENABLED AND MODEL_WRITES_ENABLED AND ai_config.manage`，并通过资源归属和业务校验。
- Provider Gate 开启不代表 Model Gate 自动开启；前端 capability 失败时 fail-closed，组织切换后重新获取能力。
- Model 创建审计 `model.created` 的 changed_fields 包含 `model_code`、`display_name`、`provider_config_id`、`parameters`、`capabilities`。
- 编辑、启用、停用分别记录对应事件；审计快照不记录参数 / 能力 JSON 正文。
- 配置与审计同事务，审计失败回滚；no-op 不产生审计事件。

## 3. CI 与验收证据

### PR #31 最终 CI

PR #31 最终提交的 Backend CI、Frontend CI、PostgreSQL 16.16 E2E Role Isolation、Staging Compose Validation、Shell Script Line Endings 共 5 项均通过。

### 合并后主线 CI

Merge Commit `e7e7f557c73b13b33296e41598d30f2b9bc52f3d` 的 Check Runs 共 7 项，全部为 `completed / success`：

| 检查项 | 结果 |
|---|---|
| Backend | success |
| Frontend | success |
| PostgreSQL 角色隔离 forward / rollback | success |
| Staging Compose 配置与镜像构建 | success |
| Shell Script Line Endings | success |
| PowerShell Restore Script Parse | success |
| PowerShell Test Runtime Parse | success |

PR #31 已完成最终代码审查与正式验收。由于 GitHub 不允许 PR 作者批准自己的 PR，未将自审 APPROVE 作为验收条件；审查结论已通过正式 Review COMMENT 记录。不得表述为 GitHub Review APPROVE 成功。

## 4. 当前安全状态与未执行事项

- `AUDIT_WRITES_ENABLED` 默认 `False`。
- `PROVIDER_WRITES_ENABLED` 默认 `False`。
- `MODEL_WRITES_ENABLED` 默认 `False`。
- `PROMPT_WRITES_ENABLED` 默认 `False`。
- 代码合并不代表任何运行环境 Gate 已开启；实际写入仍受全局审计 Gate、资源 Gate、当前组织权限和审计事务约束。
- Prompt 写操作尚未开放。
- 未部署、未调用真实 Provider、未执行 Provider 连通性测试、未启用 AI Review、未开启任何环境 Gate。
- 本次文档同步仅更新工程文档，不修改业务代码、数据库、Migration、OpenAPI 或运行时配置；本次 docs-only 提交没有另行运行代码 CI。

## 5. 下一阶段：Prompt 管理只读实施准备

建议先进行只读盘点，至少核对：

1. Prompt Template / Version 的 ORM、Schema、Repository、Service、API 和前端实现。
2. 系统级模板只读、组织级模板管理的权限与资源归属边界。
3. Prompt Version 不可变约束、追加版本 API、详情读取和历史任务快照兼容。
4. `PROMPT_WRITES_ENABLED`、全局审计 Gate、组织 `ai_config.manage` 和后端 capability 的组合行为。
5. Prompt 创建、元数据编辑、追加版本的审计事件、字段白名单、事务和 rollback 语义。
6. Prompt 正文、Secret、审计快照和日志的敏感数据边界。
7. 前端组织切换、能力加载失败、只读 / 可写状态和负向测试矩阵。

预期准备产物：现状差异清单、API / 字段级交付矩阵、Gate / RBAC / 租户隔离矩阵、审计矩阵、文件级实施计划、测试命令、验收标准和风险清单。

## 6. 授权边界与下一会话启动指令

Prompt 只读准备不包含代码实施授权。后续 Prompt 代码实施、创建分支 / PR、合并、部署、真实 Provider 请求、AI Review 和任何环境 Gate 开启均须分别获得用户明确授权。

下一会话启动时：
1. 重新核对主线最新 HEAD 与 GitHub Actions 状态。
2. 阅读本文、AI 配置中心总体设计第 12 节、实施拆分第 11 节及总计划中的 PR #31 结项入口。
3. 仅只读盘点 Prompt Template / Version 当前实现，形成文件级实施准备。
4. 不修改代码、不创建分支 / PR、不合并、不部署、不调用真实 Provider、不启用 AI Review、不开放任何 Gate，直至用户分别明确授权。
