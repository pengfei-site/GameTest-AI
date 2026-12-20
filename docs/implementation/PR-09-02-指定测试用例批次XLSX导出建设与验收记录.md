# PR-09-02 指定测试用例生成批次 XLSX 导出建设与验收记录

## 1. 阶段结论

**PR-09-02 已完成并合并。**

- PR：[ #20 — PR-09-02: 指定测试用例生成批次 XLSX 导出 ](https://github.com/pengfei-site/GameTest-AI/pull/20)
- 目标分支：`refactor/v2.0.0-architecture`
- 功能分支：`feat/pr-09-02-test-case-xlsx-export`
- 合并提交：`67052ec75970710392bde2e8d5ced2502da175cf`
- 合并前最终实现提交：`49c0ebbfdbd7765bc64833be692e53117c6ca9f7)
- 本地同步核验：用户于 2026-12-21 执行 `git fetch` / `git pull --ff-only`；本地 HEAD 与远端分支 HEAD 均为合并提交，工作区干净。

本记录是 PR-09-02 的实施与验收证据入口；PR-09-01 冻结的产品范围保持不变。

## 2. 冻结范围与实际交付

- 仅导出指定的单个测试用例生成批次，不提供全项目或跨批次导出。
- 输出 XLSX，包含“测试用例”和“来源追溯”两个工作表。
- 只导出批次内 active、未软删除的测试用例当前版本。
- 当前版本通过 TestCase.current_version_id 指向 TestCaseVersion；校验版本号、当前内容与版本内容摘要。
- 来源追溯使用不可变 TestPointSnapshot，并校验 Snapshot 内容及摘要。
- 同步 HTTP 下载；复用既有 `test_case.export` 权限。
- 用例数量和生成文件字节数使用配置化上限。
- 不创建导出任务、不持久化 StoredFile、不新增 Migration 或数据库结构，不调用 AI Provider，不修改 Worker、Outbox、任务状态机或 SSE。

## 3. 主要实现

### API

新增批次级 XLSX 导出 GET API，限定组织、项目、批次和 active 用例范围，并执行 `test_case.export` 权限检查。响应提供 XLSX Content-Type、Content-Disposition 和 `Cache-Control: no-store`。

### XLSX 生成

- 新增导出服务，生成“测试用例”“来源追溯”两个工作表。
- 提供表头样式、冻结首行、列宽约束和覆盖数据区的自动筛选。
- 对以 `=`、`+`、`-`、`@` 开头的文本进行安全处理，避免被 Excel 解释为公式。
- 通过配置化用例数量和文件字节上限约束导出规模。

### 数据完整性

- 当前版本指针、版本号、TestCase 当前内容与 TestCaseVersion 内容摘要必须一致。
- TestCaseVersion 的 `content_sha256` 必须与实际内容摘要一致。
- Snapshot 内容必须可规范化为有效 JSON，且 `content_sha256` 必须与规范化内容摘要一致。
- Snapshot 无效或摘要不一致时拒绝导出，返回 HTTP 409 和 `TEST_CASE_SOURCE_SNAPSHOT_INTEGRITY_FAILED`。
- 完整性校验失败时不输出部分 XLSX。

## 4. 变更文件

| 文件 | 变更 |
|---|---|
| `backend/app/api/test_cases.py` | 新增批次 XLSX 导出 API |
| `backend/app/test_cases/export.py` | 新增查询、完整性校验和双工作表 XLSX 生成实现 |
| `backend/tests/test_test_case_export.py` | 新增导出结构、追溯、完整性、限制和异常测试 |

PR 最终 diff：3 个文件，+546 / -1。

## 5. 验收与 CI 证据

针对最终实现 HEAD `49c0ebbfdbd7765bc64833be692e53117c6ca9f7`：

| 检查 | 结果 | 证据 |
|---|---|---|
| Backend CI | Success | [Run 50677976586](https://github.com/pengfei-site/GameTest-AI/actions/runs/50677976586) |
| Staging Compose Validation | Success | [Run 50677976579](https://github.com/pengfei-site/GameTest-AI/actions/runs/50677976579) |
| Shell Script Line Endings | Success | [Run 50677976585](https://github.com/pengfei-site/GameTest-AI/actions/runs/50677976585) |

Backend CI 成功步骤包含 Ruff format、Ruff lint、Mypy、Alembic 空库升级、隔离 PostgreSQL 测试数据库准备、Unit and API smoke tests、DB-14 非空 PostgreSQL migration matrix，以及 Docker Worker recovery E2E。

Staging Compose Validation 成功步骤包含 Compose / Caddy 配置校验、后端与生产 Web 镜像构建、Staging PostgreSQL roles / migrations / ACL、数据库与文件卷备份及隔离恢复、加固 Web 容器 smoke test。

合并后，GitHub 又在 Merge Commit `67052ec75970710392bde2e8d5ced2502da175cf` 上自动执行并通过三项检查： [Backend CI #50679215188](https://github.com/pengfei-site/GameTest-AI/actions/runs/50679215188)、[Staging Compose Validation #50679215102](https://github.com/pengfei-site/GameTest-AI/actions/runs/50679215102)、[Shell Script Line Endings #50679215115](https://github.com/pengfei-site/GameTest-AI/actions/runs/50679215115)。因此功能分支最终实现 HEAD 和合并后的目标分支 Merge Commit 均有完整三项 CI 成功证据。

## 6. Review 与合并状态

- PR #20 已由用户明确授权合并。
- 合并方式：Merge Commit。
- 合并提交：`67052ec75970710392bde2e8d5ced2502da175cf`。
- 合并后已核对目标分支 HEAD 与合并提交一致。
- 合并前没有未解决行内 Review threads；未发现正式 Review 或 PR 讨论评论。
- 分支保护读取接口因 GitHub App 权限返回 403，故本记录不对额外 branch protection 规则作判断。

## 7. 未验证项与边界

- 本次交付的 CI 证据不等于真实生产环境发布验收。
- 真实浏览器下载验收不作为本 PR 已通过的证据。
- 本地同步已由用户确认，HEAD 一致且工作区干净；本记录没有声称用户在同步后重新运行了全部测试门禁。
- 没有新增 Migration、表、列、索引或业务数据写入。
- 没有创建或运行 AI Task，没有调用 AI Provider。

## 8. 阶段关闭与下一步

PR-09-02 的实现、CI、Review 状态和合并均已完成，PR-09-02 正式关闭。

**下一阶段切换到 G9-00：部署与发布准备只读盘点。** 该阶段先读取总计划、部署配置、迁移发布流程、备份恢复、监控告警、安全检查及既有 Staging 证据，形成事实清单、风险清单和分阶段验收建议。G9-00 仅做只读盘点，不构成部署变更、Migration 执行、生产操作或发布授权。

建议启动前置阅读：
- [V2.0 实际建设总计划与交付管理规范](../V2.0%20实际建设总计划与交付管理规范.md)
- [PR-09-01 测试用例批次 XLSX 导出设计契约](PR-09-01-测试用例批次XLSX导出设计契约.md)
- [PR-09-02 导出能力只读实施准备与文件级实施计划](PR-09-02-导出能力只读实施准备与文件级实施计划.md)
- 本记录及 [实施记录索引](README.md)
