# GameTest AI V2.0 正式应用就绪审查（初审）

- 审查日期：2026-12-10
- 仓库：`pengfei-site/GameTest-AI`
- 审查分支：`refactor/v2.0.0-architecture`
- 审查基线 HEAD：`2cdfb571ce5748e736686a1193f65cf26be6514e`
- 最近一次同代码树主要 CI 基线：`aab4e4598f5f7aae47293af06c9b99feb9b52e6f`
- 审查性质：仓库、CI 与既有验收记录的证据审查；不是对真实 VPS / Staging 的现场验收，也不是安全审计认证。

## 1. 执行结论

**结论：V2 已具备“本地隔离环境中的有限业务试用”条件；尚不具备“真实 Staging / VPS 正式部署就绪”条件；更不能将整个 V2 产品标记为全功能交付。**

当前已由用户确认完成真实浏览器闭环的主要能力包括：
- 登录及受保护应用访问；
- 项目与需求文档工作区的阶段性业务流程；
- 需求文档版本上传 / 读取相关 Slice 04-B 浏览器验收；
- Slice 04-C 真实 AI 需求分析链路：前端提交任务、API 入队、Worker 调用真实 Provider、任务状态更新、前端读取并展示分析结果。

真实 Provider 成功记录证明 DeepSeek 需求分析链路可用，不代表所有 Provider 错误路径、容量、安全运营或灾备均已完成。

**应用边界建议：**
1. 可继续在隔离的本地 E2E 环境中使用已验收的登录、项目、需求文档和 AI 需求分析功能。
2. 暂不将该环境描述为生产环境，不对公网开放。
3. 测试点、测试用例、澄清 UI、任务中心、执行与报告等未完成模块保持明确的未开放状态。
4. 真实 VPS / HTTPS Staging 完成备份、迁移、最小权限和浏览器联合验收前，不进行正式上线。

## 2. 基线与证据完整性

### 2.1 分支与代码基线

- 当前审查 HEAD：`2cdfb571ce5748e736686a1193f65cf26be6514e`。
- 最近一次主要业务 CI 的代码 HEAD：`aab4e4598f5f7aae47293af06c9b99feb9b52e6f`。
- GitHub Compare 显示两者之间有 3 个提交，改动仅涉及：
  - `docs/V2.0 领域模型与 PostgreSQL 数据库设计.md`
  - `docs/implementation/PR-08-前端基础工程与应用壳建设记录.md`
- 因此，本报告将 aab4e45 作为主要 CI 的代码树基线；2cdfb57 是其后的文档更新 HEAD。不得把文档提交误写为重新执行过全部 CI。

### 2.2 当前可核对的 GitHub Actions 证据

| 工作流 | Run | 验证 HEAD | 结果 | 证据范围 |
|---|---:|---|---|---|
| Backend CI | [#48457749510](https://github.com/pengfei-site/GameTest-AI/actions/runs/48457749510) | `aab4e459...` | Success | 依赖锁、Ruff、Mypy、空库 Alembic、pytest、DB-14 非空迁移矩阵、Docker Worker restart recovery E2E |
| PostgreSQL E2E Role Isolation Drill | [#48457749452](https://github.com/pengfei-site/GameTest-AI/actions/runs/48457749452) | `aab4e459...` | Success | PostgreSQL 16.16 disposable DB、角色迁移、Owner / Migrator / Runtime、ACL、前向与回滚演练 |
| Staging Compose Validation | [#48457749456](https://github.com/pengfei-site/GameTest-AI/actions/runs/48457749456) | `aab4e459...` | Success | Compose / Caddy 配置、Local CA IP 证书、镜像构建、disposable DB roles / migration / ACL、备份与隔离恢复、Web 容器 smoke |
| Frontend CI | [#48454105551](https://github.com/pengfei-site/GameTest-AI/actions/runs/48454105551) | `033af9f3...` | Success | Lint、TypeScript、Vitest、Prettier、Vite build、开发服务 smoke、Chromium auth lifecycle smoke |

Frontend CI 对应 SHA 与主要后端 CI SHA 不同。Compare `033af9f3...aab4e45` 显示其间没有前端源代码变更，只有后端需求服务 / 测试和文档变更，因此该 Frontend CI 可作为当前前端代码树的验证证据，但不能称为在 aab4e45 上重新运行的 CI。

以上自动化结果是重要的正向证据，但 Staging Compose Validation 使用一次性 CI 数据库和容器，不代表真实 VPS 已部署、真实 Staging 数据库已迁移或公网 HTTPS 浏览器验收已通过。

## 3. 分层就绪清单

状态定义：
- **可用（有限范围）**：已有实现且有与该范围相符的验收证据；仍受环境和功能边界约束。
- **有限制可用 / 待补验**：代码或 CI 资产已存在，但真实环境、完整链路或专项验收尚缺。
- **不可用 / 未开放**：功能未建设、缺少必要配置，或没有足够证据允许开放。

### 3.1 可用（有限范围）

| 能力 | 依据 | 使用边界 |
|---|---|---|
| 后端基础服务与 API 框架 | Backend CI 当前代码树通过静态检查、迁移和测试 | 不等同于公网生产部署 |
| 用户登录、组织上下文、RBAC 基础 | PR-02 交付记录；当前 Backend CI 与 PostgreSQL 权限演练 | 当前没有公开注册、密码重置、邮件验证和 MFA 产品流程 |
| 项目管理后端能力 | PR-03 / PR-08 实施记录及项目 API 测试 | 真实 Staging / HTTPS 联合验收尚未完成 |
| 需求文档与不可变版本、需求分析 / 澄清后端能力 | PR-04 实施记录、数据库迁移和集成测试 | 前端澄清工作区尚未交付 |
| AI Provider / Model / Prompt 配置及异步任务底座 | PR-05 代码、CI 和本地真实 Provider 验收记录 | PR-05 / G5 阶段仍保持进行中，不应标记整体关闭 |
| DeepSeek 真实需求分析 | 用户确认的 Slice 04-C 本地真实浏览器验收；Backend / E2E Role / Compose CI 同一代码基线通过 | 已证明需求分析正常路径；不代表全部模型错误路径与生产容量验收 |
| 前端登录、项目、需求文档和需求分析工作区 | PR-08 实施记录；Frontend CI；用户确认 Slice 04-B / 04-C 浏览器验收 | 仅限当前已实现页面和本地 E2E 环境 |

### 3.2 有限制可用 / 待补验

| 能力 | 当前证据 | 尚缺事项 |
|---|---|---|
| VPS + Docker Compose 部署资产 | `docker-compose.staging.yml`、`ubuntu-vps-docker-compose.md`、镜像构建 CI | 尚未在真实 Ubuntu VPS 执行部署 |
| HTTPS ingress / Caddy Local CA | Caddy 配置和 CI 容器内 IP 证书签发通过 | 真实 VPS 网络检查、证书导出 / 客户端信任安装、真实浏览器 HTTPS 验收 |
| PostgreSQL 生产角色与最小 ACL | PostgreSQL 16.16 disposable CI 前向 / 回滚演练通过 | 真实 Staging 空库身份核验、首次角色初始化、真实 catalog / ACL 核验 |
| 数据库迁移 | 0001–0017 Alembic 迁移存在；空库升级、0017 专项 PostgreSQL 升级/降级和非空迁移矩阵通过 | 真实 Staging 备份后执行迁移并核验实际 revision |
| 备份与隔离恢复 | G8-05 脚本、校验和 CI disposable DB / volume 恢复通过 | 真实环境备份、加密异地副本、独立故障域恢复演练、RPO / RTO |
| 文件存储 | 本地文件存储和浏览器上传验收路径存在 | 生产 S3 / MinIO 适配、恶意文件扫描、内容识别与生产对象存储恢复尚未完成 |
| Worker / Outbox 生产运营 | Worker 恢复、Soak 和 CI 有较多证据 | G5 阶段仍未关闭；需按 PR-05 遗留清单完成边界核对，不能把通用 Worker E2E 等同于所有业务专项 Soak |
| TestPoint / TestCase 后端 | PR-06 P0、PR-07 P0 已有正式交接记录 | 组织级 TestPoint generation Prompt 尚未配置；本次没有成功创建生成批次或完成真实模型生成验收；前端业务页面尚未开放 |
| 统一 OpenAPI 契约 | 仓库有 `docs/openapi-v2.yaml` 和 OpenAPI CI | 后续新增 / 修改 API 时仍须以当前 HEAD 重新执行契约检查；本轮不将历史单项 CI 视作本次重新运行 |

### 3.3 不可用 / 未开放

| 功能 | 当前状态 |
|---|---|
| 前端问题澄清工作区（Slice 04-D） | 尚未建设；不得以已有后端澄清 API 代替前端交付 |
| AI Provider / Model / Prompt 的完整前端 CRUD | 尚未建设，当前通过 API / Swagger 管理 |
| TestPoint 前端生成、查看、编辑工作区 | 尚未建设；当前组织还缺少匹配 `generation_profile=default` 的启用 Prompt |
| TestCase 前端生成与管理工作区 | 尚未建设 |
| 全局任务中心 / SSE UI | 尚未建设 |
| 测试执行、结果管理、缺陷关联和报告 | 尚未形成可交付的完整前端业务闭环 |
| 对公网的正式生产入口 | 未部署、未验收，不开放 |

## 4. 生产上线阻断项

以下事项是正式 VPS / Staging 上线的硬门槛，不得通过跳过步骤或降低安全配置绕过：

1. **部署目标核验**：确认目标 Ubuntu VPS / 客户服务器、磁盘空间、Docker / Compose 版本、网络和端口冲突；本报告未连接 VPS。
2. **Secret 注入**：通过受控 Secret 管理方式注入数据库凭据、JWT 密钥、AI Secret 加密密钥；不得写入镜像、前端构建变量、仓库或日志。
3. **数据库只读 preflight**：确认真实目标库是否为空、当前对象 / schema / role / revision；任何与首次空库假设不符的情况都必须停止并单独审查。
4. **备份准入**：执行真实数据库与文件卷备份，验证 SHA256、归档可读性，并按既定流程验证隔离恢复。
5. **角色与 ACL**：按 VPS 手册创建 Owner / Migrator / Runtime；Migration 使用 Migrator + SET ROLE Owner，API / Worker 只使用 Runtime；完成 catalog 验收。
6. **迁移**：在备份与角色门禁通过后执行 Alembic upgrade head，并确认 revision 为当前代码的 `0017_requirement_question_v2`。
7. **HTTPS**：首轮可按既定决策采用 VPS IP + Caddy Local CA，不要求先购买域名或处理 ICP；必须受控导出 Local CA 根证书并安装到测试客户端信任库，不能导出 root.key。
8. **真实浏览器联合验收**：验证 HTTPS 登录、Refresh Cookie 属性、Token 失效后的 refresh / retry、logout、项目生命周期、文件上传、真实 API / PostgreSQL 访问及组织 / 项目 ACL。
9. **运维交接**：明确备份频率、异地副本、恢复责任人、日志留存、告警、故障处理与回滚 / 向前修复流程。

在上述门槛全部完成前，Staging / Production 状态保持 **Not Ready**。不允许把 CI disposable 环境的成功写成真实环境 PASS。

## 5. 当前风险与注意事项

- **PR-05 / G5 未关闭**：Provider / Model / Prompt、AITask、Outbox、Worker 已有重要交付和真实调用证据，但阶段记录仍明确要求保留未完成边界。
- **PR-06 / G6 P1 遗留**：P0 已交接；ValidationRun 持久化及 G6 专项多容器 Worker soak / restart 仍是后续项。
- **PR-07 / G7 P1 遗留**：P0 已交接；ValidationRun 及统一 PERF-01～10 专项仍未完成。
- **PR-08 / G8 未关闭**：Slice 04-C 已通过真实本地 AI 分析浏览器验收；Slice 04-D 澄清 UI 仍是下一步，真实 Staging Slice 03 仍未验收。
- **生产存储能力不足**：本地存储不能直接等同于生产对象存储；上线前必须明确对象存储、恶意文件扫描、保留和恢复策略。
- **身份安全边界**：当前产品契约没有公开注册、密码重置、邮件验证和 MFA；若目标使用方式需要这些能力，必须作为单独范围决策，不得默认为已支持。
- **真实环境未触碰**：本次审查没有连接 VPS、读取 Secret、访问 Staging 数据库、执行真实迁移、备份、恢复或部署。

## 6. 建议的执行顺序

不扩大范围，不重做已通过的 Slice：

| 顺序 | 工作 | 目标 |
|---|---|---|
| 1 | 保持当前本地 E2E 已验收功能可用 | 继续有限范围内部试用，不对公网开放 |
| 2 | PR-08 Slice 04-D 问题澄清工作区 | 补齐需求分析后的前端澄清闭环 |
| 3 | 按 VPS 部署手册完成真实 Staging 前置核验 | 先完成网络、Secret、数据库身份、备份与恢复准入 |
| 4 | 真实 Staging 部署、迁移和 HTTPS | 在安全门禁通过后部署，不跳过备份 / ACL |
| 5 | 真实 HTTPS 浏览器联合验收 | 完成 AUTH / PRJ / 文件 / ACL 验收矩阵 |
| 6 | 再决定有限试点或正式生产开放 | 依据实际验收结果更新状态，不按计划日期推定通过 |

TestPoint / TestCase 后续建设继续遵循 PR-06 / PR-07 已冻结的 P0 / P1 边界，不作为本次 Staging 上线审查的临时扩项。

## 7. 本次审查结论

| 决策项 | 结论 |
|---|---|
| 能否继续使用 V2 | **可以**，限已验收的本地 E2E 业务范围 |
| 能否用于内部有限试点 | **有条件可以**，前提是保持隔离环境、控制用户范围和数据，不对公网开放 |
| 能否宣称全功能完成 | **不能** |
| 能否直接部署到真实 VPS 并对外开放 | **不能，Not Ready** |
| 下一阶段优先入口 | PR-08 Slice 04-D；并行准备真实 Staging 的只读核验和备份准入，不执行破坏性操作 |

本报告是初审基线。后续每完成一项真实验收，必须记录具体环境、代码 HEAD、操作证据、结果和未通过项，再更新本文件；不能用历史 CI 结果覆盖真实环境验收缺口。
