# AI 配置中心 JA-05 历史任务兼容联合验收结项记录

**记录日期：** 2026-12-23  
**目标分支：** `refactor/v2.0.0-architecture`  
**验收基线：** PR #33 与 PR #37；最新 JA-05-B Merge Commit `59ee88d9e59087ccdda587c893da2d41941ed0ab`  
**结论：** JA-05-B 数据库快照不可变保护自动化通过；JA-05-A 真实历史数据只读核查暂缓 / 未验证。JA-05 整体仍为部分通过。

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

### 3.2 execution_snapshot 数据库层直接修改保护：自动化通过

PR #37 新增 Migration `0023_ai_task_execution_snapshot_immutable`，为 `ai_tasks.execution_snapshot` 增加字段级 UPDATE Trigger。仅当快照值发生变化时拒绝更新，SQLSTATE `55000`；INSERT 初始化允许，相同值 no-op UPDATE 允许，Worker 对状态、进度、时间戳和错误字段的正常更新不受影响。

PostgreSQL 自动化覆盖 ORM / Core 更新拒绝、no-op、Worker 其他字段更新和事务回滚；E2E SQL 验证 Runtime 与表 Owner 的普通 UPDATE 均被 Trigger 拒绝。Runtime 与 Migration 身份分离，Runtime 非表 Owner / Superuser，且不具备 DDL 管理权限。

该 Trigger 不是对拥有 DDL 管理权限的数据库 Owner / Superuser 的绝对防绕过保证；运行时身份必须继续保持无 DDL / Trigger 管理权限。

## 4. JA-05 结论

| 验收子项 | 结果 | 说明 |
|---|---|---|
| Prompt Version 数据库层不可变 | 自动化通过 | PostgreSQL 原生 UPDATE / DELETE 负向测试通过 |
| 历史任务快照独立性 | 自动化通过 | Fake Adapter 执行路径验证旧快照被继续使用 |
| 真实历史数据一致性 | 未验证 | 未访问真实历史业务数据库 |
| execution_snapshot 数据库层直接修改保护 | 自动化通过 | PR #37 Migration Trigger、PostgreSQL 原生测试及 E2E Runtime / Owner 普通 UPDATE 验证 |

**JA-05 状态：部分通过。** Prompt Version 不可变、任务快照应用执行路径独立性及 execution_snapshot 数据库层 Trigger 保护均有自动化证据；真实历史业务数据仍未核查。

## 5. 联合验收总表衔接

- JA-01 RBAC 权限矩阵：**部分通过**。后端 Owner / Admin / Test Lead 与 Tester / Viewer API 权限矩阵、暂停 Membership 后直接 API 拒绝均自动化通过；真实浏览器只验证了无权限、只读、可管理三类场景，未逐一验证五个系统角色及暂停 Membership。因尚未创建对应测试角色，五角色浏览器矩阵暂缓、未验证。
- JA-02 组织隔离：**当前约定范围内验收通过**。后端跨组织 API 隔离、前端组织切换专项自动化通过；JA-04-05 真实浏览器 A→B→A 已通过，数据 / Capability 更新、旧表单与版本详情清理、审计分页重置及切回 A 恢复均已验证。本结论不代表真实生产数据库隔离审计完成。
- JA-03 Gate 与审计：**自动化验收通过**。四个 Gate 独立组合、Capability 对齐、API 阻断、审计状态不变、PostgreSQL 原生审计失败回滚及 Prompt 管理权限矩阵均有自动化证据；真实浏览器 / 生产环境 Gate 行为未验证。
- JA-04 前端浏览器：**部分通过**。无权限、只读、可管理（Gate 关闭）、组织 A→B→A、系统 Prompt 只读真实浏览器场景通过；JA-04-04 Capability loading / failure / refresh fail-closed 场景由用户决定暂缓，未验证。
- JA-05 历史任务兼容：**部分通过**。Prompt Version PostgreSQL 原生 UPDATE / DELETE 拒绝、历史任务 execution snapshot 应用执行路径独立性及 PR #37 数据库层 Trigger 保护自动化通过；真实历史业务数据未核查，JA-05-A 因本地 E2E 数据库只读账号 / 权限边界尚未单独验收而暂缓。

不得将 PR CI 成功推断为 JA-01～JA-05 全部通过，也不得将通用 Chromium smoke 推断为 AI 配置中心真实浏览器角色 / 组织矩阵通过。

## 6. 后续建议与授权边界

JA-05-B 已结项；JA-05-A 暂缓，待单独验收本地 E2E 数据库账号、角色权限和只读边界后，再决定是否执行真实历史数据只读核查。

上述后续工作不包含在本次文档同步授权中。真实数据库只读访问、任何数据修改、代码补测、部署、真实 Provider 调用、AI Review 和开启 Gate 均须另行明确授权。


## 7. PR #37 JA-05-B 数据库快照不可变保护结项（2026-12-23）

### 7.1 合并与 CI

- PR：[PR #37 — test(JA-05): enforce immutable AI task execution snapshots](https://github.com/pengfei-site/GameTest-AI/pull/37)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`59ee88d9e59087ccdda587c893da2d41941ed0ab`；合并后主线 HEAD 与该提交一致。
- 合并后主线 CI 4/4 全部 `completed / success`：Backend CI、PostgreSQL 16.16 E2E Role Isolation Drill、Staging Compose Validation、Shell Script Line Endings。该 CI 结果属于 PR #37 Merge Commit；本次文档同步为 docs-only，不表示本次文档提交另行运行代码 CI。

### 7.2 自动化覆盖

- Trigger 仅在 UPDATE 导致 `execution_snapshot` 值变化时拒绝，SQLSTATE `55000`；INSERT 初始快照允许。
- 相同快照值 no-op UPDATE 允许；Worker 对状态 / 进度 / 时间 / 错误等其他字段的正常更新允许。
- PostgreSQL 测试覆盖 ORM / Core 更新拒绝、事务回滚和 Worker 字段更新；E2E SQL 验证 Runtime 与表 Owner 的普通 UPDATE 均被拒绝。
- Runtime 非表 Owner / Superuser，且无 DDL 管理权限。拥有 DDL 管理权限的数据库 Owner / Superuser 仍属于必须严格控制的高权限身份，不能将 Trigger 描述为绝对防绕过。

### 7.3 JA-05-A 暂缓原因

JA-05-A 真实历史数据核查仍未执行。用户已决定数据库账号验收另行安排。此前对本地 E2E PostgreSQL 的只读权限探查显示当前 `gametest_e2e` 身份具备 INSERT / UPDATE 权限，不符合既定只读核查前置条件，因此在账号验收完成前不执行历史数据查询。未创建账号、未调整权限、未绕过权限限制。

**最终状态：JA-05-B 自动化验收通过；JA-05-A 暂缓 / 未验证；JA-05 整体部分通过。**

本阶段没有执行真实历史数据查询、数据库写入 / Migration、部署、真实 Provider 请求、AI Review 或配置写入 Gate 开启。
