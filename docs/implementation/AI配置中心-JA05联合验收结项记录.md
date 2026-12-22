# AI 配置中心 JA-05 历史任务兼容联合验收结项记录

**记录日期：** 2026-12-22  
**目标分支：** `refactor/v2.0.0-architecture`  
**验收基线：** PR #33 Merge Commit `0513858966ffa2d6e355b99361aeec7420c4ad75`  
**结论：** JA-05 自动化补测通过；真实历史数据核查未验证；任务快照数据库层不可变性未确认。JA-05 整体暂不标记为完全通过。

## 1. 验收范围与边界

本次结项覆盖 JA-05 冻结的两项自动化补测：

1. Prompt Version 的 PostgreSQL 原生 UPDATE / DELETE 不可变性。
2. 历史 AI Task 的 execution snapshot 在当前 Provider / Model / Prompt 配置变化后保持独立，并在任务执行路径中继续使用旧快照。

本次没有访问真实历史业务数据库，没有修改历史数据，没有执行部署，没有调用真实 Provider，没有启用 AI Review，也没有开启任何配置写入 Gate。

## 2. 自动化补测与证据

### 2.1 Prompt Version 不可变性

PR #33 扩展 `backend/tests/test_ai_configuration_audit_b4_postgres.py`，通过 PostgreSQL 原生 SQL 对 Prompt Version 执行 UPDATE / DELETE 负向验证，确认数据库 Trigger 拒绝修改和删除。

该测试验证的是 Prompt Version 表的数据库层不可变约束；不等同于真实业务历史数据完整性盘点。

### 2.2 历史任务 execution snapshot 独立性

PR #33 扩展 `backend/tests/test_requirements.py`，覆盖以下路径：

- 任务 T1 创建时冻结 Prompt v1、Model M1 及执行配置快照。
- 随后修改当前 Provider Base URL、Model 展示名称 / 参数 / 能力，并追加 Prompt v2。
- 新 Session 重新读取 T1，断言其 execution snapshot 保持不变。
- 使用 Capturing Fake Adapter 执行需求分析任务路径，断言 Adapter 收到旧快照中的 Base URL、model_code、parameters 和旧 Prompt 渲染内容。
- Worker claim / 状态转换后再次确认 T1 快照未改变。

以上使用 Capturing Fake Adapter，不访问网络、不调用真实 Provider、不产生 Provider 费用；测试未修改业务逻辑、Migration 或数据库 Schema。

### 2.3 PR 与合并后主线 CI

- PR：[PR #33 — test(JA-05): verify prompt immutability and task snapshots](https://github.com/pengfei-site/GameTest-AI/pull/33)。
- PR head：`bbd436cf5d12fd6fa44c45567edcb795d2a1b5e4`。
- PR 自身 CI：7/7 成功。
- Merge Commit：`0513858966ffa2d6e355b99361aeec7420c4ad75`。
- 合并后主线 HEAD 已核实与 Merge Commit 一致。
- 合并后主线 Check Runs：6/6 `completed / success`，包括 Backend、PostgreSQL 角色隔离与回滚、Compose 配置 / 镜像构建、PowerShell 脚本解析及 POSIX Shell 行尾检查。
- GitHub Actions runs：51097686435、51097686562、51097686461、51097686453。

CI 通过证明本次提交对应的自动化工作流成功，不代表真实浏览器场景或真实历史业务数据已验证。本次文档同步为 docs-only，不据此宣称文档提交另行运行了代码 CI。

## 3. 未验证项与限制

### 3.1 真实历史数据核查：未验证

尚未对真实环境中的 Prompt Template / Version 与历史任务记录进行只读核对。后续如需关闭该项，应在明确只读连接方式和授权后，核对：

- Prompt Template / Version 的版本号、正文长度、正文 SHA256、创建时间。
- 历史任务快照引用的 Prompt / Version 与对应版本关系。
- 快照中的 Prompt 正文 / Schema / Model 配置与创建任务时版本的一致性。
- 数据缺失、引用失配或快照字段不完整的异常记录。

在取得只读访问授权前，不连接真实数据库、不导出敏感正文、不执行修复或回写。

### 3.2 execution_snapshot 数据库层直接修改保护：未确认

当前测试证明应用任务执行路径使用冻结的 execution_snapshot，且在被测服务 / Worker 流程中没有因当前配置变化而重写快照。但 `AITask.execution_snapshot` 为 JSONB 字段；本轮未确认是否存在数据库 Trigger、ACL 或其他数据库层 UPDATE 保护。

因此不能将“应用路径快照保持不变”表述为“数据库层不可变”。若后续需要数据库层不可变保证，应先只读核对模型、Migration、运行时 DB role 与更新路径，再独立冻结方案和授权。

## 4. JA-05 结论

| 验收子项 | 结果 | 说明 |
|---|---|---|
| Prompt Version 数据库层不可变 | 自动化通过 | PostgreSQL 原生 UPDATE / DELETE 负向测试通过 |
| 历史任务快照独立性 | 自动化通过 | Fake Adapter 执行路径验证旧快照被继续使用 |
| 真实历史数据一致性 | 未验证 | 未访问真实历史业务数据库 |
| execution_snapshot 数据库层直接修改保护 | 未确认 | 本轮未验证 Trigger / ACL 等数据库保护 |

**JA-05 状态：自动化补测通过；整体部分通过，保留真实数据与数据库层保护两项未验证 / 未确认事项。**

## 5. 联合验收总表衔接

- JA-01 RBAC 权限矩阵：**部分通过**。后端 Owner / Admin / Test Lead 与 Tester / Viewer API 权限矩阵、暂停 Membership 后直接 API 拒绝均自动化通过；真实浏览器只验证了无权限、只读、可管理三类场景，未逐一验证五个系统角色及暂停 Membership。因尚未创建对应测试角色，五角色浏览器矩阵暂缓、未验证。
- JA-02 组织隔离：**当前约定范围内验收通过**。后端跨组织 API 隔离、前端组织切换专项自动化通过；JA-04-05 真实浏览器 A→B→A 已通过，数据 / Capability 更新、旧表单与版本详情清理、审计分页重置及切回 A 恢复均已验证。本结论不代表真实生产数据库隔离审计完成。
- JA-03 Gate 与审计：**自动化验收通过**。四个 Gate 独立组合、Capability 对齐、API 阻断、审计状态不变、PostgreSQL 原生审计失败回滚及 Prompt 管理权限矩阵均有自动化证据；真实浏览器 / 生产环境 Gate 行为未验证。
- JA-04 前端浏览器：**部分通过**。无权限、只读、可管理（Gate 关闭）、组织 A→B→A、系统 Prompt 只读真实浏览器场景通过；JA-04-04 Capability loading / failure / refresh fail-closed 场景由用户决定暂缓，未验证。
- JA-05 历史任务兼容：**部分通过**。Prompt Version PostgreSQL 原生 UPDATE / DELETE 拒绝、历史任务 execution snapshot 应用执行路径独立性自动化通过；真实历史业务数据未核查，execution_snapshot 数据库层直接修改保护未确认。

不得将 PR CI 成功推断为 JA-01～JA-05 全部通过，也不得将通用 Chromium smoke 推断为 AI 配置中心真实浏览器角色 / 组织矩阵通过。

## 6. 后续建议与授权边界

建议下一步先完成 JA-01～JA-05 联合验收总表汇总，保留所有未验证项；随后单独规划真实浏览器权限 / 组织矩阵验收，以及真实历史数据只读核查。

上述后续工作不包含在本次文档同步授权中。真实数据库只读访问、任何数据修改、代码补测、部署、真实 Provider 调用、AI Review 和开启 Gate 均须另行明确授权。
