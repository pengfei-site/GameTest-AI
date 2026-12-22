# AI 配置中心 PR #32 Prompt 管理切片结项与后续切片交接记录

**日期：** 2026-12-22  
**目标分支：** `refactor/v2.0.0-architecture`  
**状态：** Prompt 管理切片已合并；进入联合验收只读准备入口

## 1. 交付基线

- PR：[PR #32 Prompt 管理切片](https://github.com/pengfei-site/GameTest-AI/pull/32)
- PR head：`8f6881b8c4e376065c9f8901ccedfdececc9d888`
- Merge Commit：`5a2104d0577c03293e3ef13852f6836683e9ce35`
- 合并后主线 CI：5/5 全部 `completed / success`，包括 Backend CI、Frontend CI、PostgreSQL 16.16 E2E Role Isolation Drill、Staging Compose Validation、Shell Script Line Endings。

## 2. 已交付范围

### 后端

- 需求分析任务创建时，Prompt Template 查询限定 `business_type == "requirement_analysis"`。
- Prompt 模板审计快照白名单纳入 `description`；不记录完整 Prompt 正文、Secret 或密文。
- 模板描述支持显式清空，并区分字段未提交与显式 null。
- Prompt 创建、模板更新、Prompt Version 追加均通过同事务审计；审计提交失败回滚对应配置变更。
- PostgreSQL 原生 SQL UPDATE / DELETE 专项测试验证 Prompt Version 不可变。
- 系统模板不能被组织用户修改；既有组织隔离和版本追加并发保护保留。

### 前端

- 组织 Prompt 模板创建、名称 / 描述编辑、启用 / 停用。
- 追加 Prompt Version，浏览版本元数据并按需读取单版本正文。
- 系统模板保持只读。
- 仅当当前组织 Prompt capability 查询成功、未处于 fetching 且 capability 为 true 时展示写入口；查询失败时 fail-closed。
- 不开放 Prompt Template 或 Prompt Version 删除，也不提供既有版本编辑。

## 3. Gate、权限与安全边界

Prompt 写操作必须同时满足：

`AUDIT_WRITES_ENABLED AND PROMPT_WRITES_ENABLED AND ai_config.manage`

- 审计与配置写入同一数据库事务；审计失败必须回滚。
- 全局审计 Gate、Prompt Gate 及其他资源 Gate 均保持默认关闭。
- 前端 capability 仅用于展示控制，后端 Gate 与 RBAC 仍是最终边界。
- 不修改系统 Prompt，不删除模板或版本。
- 未调用真实 Provider、未执行 Provider 连通性测试、未启用 AI Review、未部署，也未开启任何环境 Gate。

## 4. 测试与验收证据

PR #32 最终 CI 全部通过，覆盖前端 lint / typecheck / tests / format / build / smoke，后端格式 / lint / 类型检查 / Alembic / Unit & API tests / Migration matrix / Docker Worker restart recovery，以及 PostgreSQL E2E、Staging Compose 和 Shell Script 检查。

合并后主线提交 `5a2104d0577c03293e3ef13852f6836683e9ce35` 的 5 个 push workflow 均为 `completed / success`。

**保留的测试补强项：** 需求分析任务错误 business_type 的专门负向拒绝断言仍可补充。当前业务查询过滤条件已实现且 CI 通过，但不将未单独断言的负向场景写成已覆盖。

**保留的真实环境边界：** CI 通过不等于真实浏览器多角色 / 多组织矩阵已完成。尚无本记录可引用的真实浏览器矩阵通过证据，不得扩大验收结论。

## 5. 后续唯一入口

建议进入 **AI 配置中心联合验收只读准备**：

1. 盘点现有权限码、组织角色映射、membership 失效语义和 capability 查询行为。
2. 核对 Provider / Model / Prompt 页面在组织切换、无权限、Gate 关闭、capability 加载失败时的表现。
3. 盘点真实浏览器可用账号；没有相应角色账号时如实记录“自动化测试通过，真实浏览器场景未验证”。
4. 核对历史任务 Prompt Version / execution snapshot 不受当前配置修改影响的回归证据。
5. 冻结联合验收矩阵、测试数据和未验证边界，再另行决定是否授权实施。

本交接记录不授权真实 Provider 请求、AI Review、部署、生产 Gate 开启或额外业务代码修改。
