# 文档索引

## 维护规则

- 当前操作方式以 `docs/development/` 和 `docs/deployment/` 中标为现行规范的文档为准。
- ADR（架构决策记录）记录已冻结的设计决定；遇到实现与 ADR 不一致时，应先确认是否有后续决策。
- `docs/implementation/` 是按时间追加的交付与验收记录。旧记录中的“当前状态”、分支、CI 编号和“下一步”只代表记录当时，不可直接当作仓库现状。
- `docs/audits/` 是特定审计时点的结论；审计结论不自动代表问题仍存在或已关闭。
- `docs/openapi-v2.yaml` 是接口契约文件；代码与契约不一致时，应以对应 API 任务的决定和验收为准，并同步修订契约。
- 文档中出现历史日期、旧分支名、CI 链接或旧 HEAD 时，应保留为历史证据，不要把它们改写成当前结论。

## 按用途查找

| 需要 | 位置 |
|---|---|
| 本地开发与数据库连接 | [development/](development/) |
| 部署、环境变量与验收 | [deployment/](deployment/) |
| API 定义 | [openapi-v2.yaml](openapi-v2.yaml) |
| 架构与业务设计 | 根目录 `V2.0 *.md` 及 [decisions/](decisions/) |
| 前端设计规范 | [frontend/](frontend/) |
| 阶段实施和验收记录 | [implementation/](implementation/)；当前状态和唯一入口见 [implementation/README.md](implementation/README.md) |
| JA-01 五角色项目更新 API 权限矩阵本地 E2E 联合验收 | [四个测试账号及原 Owner 身份、读取，Owner / Admin / Test Lead 正向与 Tester / Viewer 负向项目更新验证记录](implementation/AI配置中心-JA01-RBAC权限矩阵联合验收结项记录.md) |
| 专项审计 | [audits/](audits/) |
| 2026-12-18 CI 恢复审查 | [12 月 17 日 CI 失败审查与恢复记录](audits/2026-12-18-12-17-CI失败审查与恢复记录.md) |
| PR-08 Slice 04-D 需求确认工作区 | [需求确认工作区实施与验收记录](implementation/PR-08-Slice-04-D-需求确认工作区建设记录.md) |
| PR-08 Slice 05 测试点管理中心 | [测试点管理中心审查与建设基线](implementation/PR-08-Slice-05-测试点管理中心建设记录.md) |
| PR-08 Slice 06 测试用例中心 | [建设记录](implementation/PR-08-Slice-06-测试用例中心建设记录.md) |
| PR-08 Slice 07 AI 任务中心与 SSE | [建设记录](implementation/PR-08-Slice-07-AI任务中心与SSE建设记录.md) |
| PR-08 Slice 08 G8-08-A 设计契约 | [设计契约](implementation/PR-08-Slice-08-G8-08-A-工作台基础设计与数据契约.md) |
| PR-08 Slice 08 G8-08-B 当前实施入口 | [实施计划](implementation/PR-08-Slice-08-G8-08-B-组织级首页实施计划.md) · [建设记录](implementation/PR-08-Slice-08-G8-08-B-组织级首页建设记录.md) |
| Prompt 配置及审计 | [ai-prompts/](ai-prompts/) 与仓库 `config/ai-prompts/` |

## 当前状态核对

- 当前阶段状态和唯一实施入口：[`implementation/README.md`](implementation/README.md)。开工前仍须重新核对 GitHub 目标分支 HEAD、文件和 CI。

实施计划和 PR 记录体量较大，包含多个阶段快照。查看实际代码时，以 `backend/app/`、`frontend/src/`、迁移 `backend/alembic/versions/` 和当前 CI 工作流为准；执行前再核对相应开发/部署规范。不要根据旧实施记录推断模块尚未存在。

