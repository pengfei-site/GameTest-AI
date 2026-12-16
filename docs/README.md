# GameTest-AI V2.0 文档导航

> 本页是仓库文档的统一入口。它负责告诉读者“应该先看什么、哪份文档对什么内容具有权威性、实施证据在哪里”，不替代具体设计文档、ADR、机器可读契约或运行手册。

- 当前维护分支：`refactor/v2.0.0-architecture`
- 导航状态：文档迁移完成后的更新版
- 整理状态：M1～M5 文件迁移已完成；M6 静态验收通过，OpenAPI Contract CI 成功
- 目录分类依据：[《文档分类与归属总表》](overview/文档分类与归属总表.md)
- 分类复核依据：[《文档分类方案第二轮审查》](overview/文档分类方案第二轮审查.md)

## 1. 从哪里开始阅读

| 读者目的 | 建议阅读顺序 |
|---|---|
| 第一次了解项目 | [整体架构重建方案](overview/GameTest-AI%20V2.0%20整体架构重建方案.md) → [实际建设总计划与交付管理规范](overview/V2.0%20实际建设总计划与交付管理规范.md) |
| 了解完整用例生产业务流程 | [用例生产业务流程与环节定义](architecture/GameTest-AI用例生产业务流程与环节定义.md) → [项目策略配置体系与 Prompt 注入架构](architecture/项目策略配置体系与Prompt注入架构.md) → [项目策略字段契约 v1.0](architecture/项目策略字段契约-v1.md) |
| 了解项目策略与 Prompt 组装 | [项目策略配置体系与 Prompt 注入架构](architecture/项目策略配置体系与Prompt注入架构.md) → [项目策略字段契约 v1.0](architecture/项目策略字段契约-v1.md) |
| 了解业务需求分析能力 | [V1 到 V2 迁移与 Schema 契约](requirements/需求分析-版本迁移与Schema契约.md) → [V2 文本与变量契约](requirements/需求分析-Prompt文本与变量契约.md) → [ADR-022](decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md) |
| 了解系统技术设计 | [领域模型与 PostgreSQL 数据库设计](architecture/V2.0%20领域模型与%20PostgreSQL%20数据库设计.md) → [字段级数据字典](architecture/V2.0%20字段级数据字典冻结.md) → [核心 API 契约与关键业务时序](architecture/api/V2.0%20核心%20API%20契约与关键业务时序设计.md) → [OpenAPI 契约](architecture/api/openapi-v2.yaml) |
| 了解某项技术决策 | 先阅读对应 [ADR 决策记录](decisions/)，再阅读它引用的设计文档与实施记录 |
| 了解第一版编辑保存、版本留痕与任务快照策略 | [ADR-024：第一版产物编辑、版本留痕与任务输入快照策略](decisions/ADR-024-全流程人工复核与产物版本依赖管理.md) → [用例生产业务流程与环节定义](architecture/GameTest-AI用例生产业务流程与环节定义.md) |
| 搭建开发环境 | [本地开发环境](development/本地开发环境搭建.md)，Windows/WSL2 用户再看 [Windows/WSL2 专项指南](development/windows-wsl2-development-environment.md) |
| 部署或排查环境 | 先看 [环境文件索引](deployment/environment-files.md)，再进入 [部署与运维文档](deployment/) 中对应环境的手册 |
| 核实功能是否真正交付 | 阅读 [实际建设总计划](overview/V2.0%20实际建设总计划与交付管理规范.md)，再查 [PR/G/Slice 实施记录](implementation/) 和对应验收证据 |

## 2. 文档权威性与职责边界

不同文档解决不同问题，发生信息不一致时，不应简单按“文件更新日期”判断权威性。

| 文档类型 | 权威来源 | 负责回答的问题 | 不负责回答的问题 |
|---|---|---|---|
| 项目治理与建设计划 | [实际建设总计划](overview/V2.0%20实际建设总计划与交付管理规范.md) | 当前建设顺序、阶段状态、交付管理要求 | 具体技术设计细节 |
| 业务需求与 Prompt 契约 | [requirements/](requirements/) 下正式规格及其关联 ADR | 输入、输出、字段、变量、兼容和启用约束 | 代码是否已经完整实现 |
| 技术设计基线 | 领域模型、数据字典、API 设计等架构文档 | 目标架构、实体边界、数据和接口约束 | 某个 PR 的实际完成情况 |
| 技术决策 | [decisions/](decisions/) 下 ADR | 为什么选择该方案、考虑过哪些替代方案 | 实施步骤和验收结果 |
| 机器可读契约 | [openapi-v2.yaml](architecture/api/openapi-v2.yaml) 等契约文件 | 机器可验证的接口结构 | 完整业务背景和设计论证 |
| 工程操作规范 | [development/](development/) | 开发、配置、数据库和工程操作如何执行 | 项目阶段是否验收通过 |
| 部署与运维手册 | [deployment/](deployment/) | 环境如何部署、运行、备份和排障 | 长期架构决策 |
| 实施与验收证据 | [implementation/](implementation/) | 哪个 PR/Slice 做了什么、如何验证、结果如何 | 替代长期设计规范或 ADR |
| 历史分析资料 | 历史文件自身，并须标明分析对象与基线 | 旧工程曾经是什么、当时发现了什么 | 当前 V2 的实际实现状态 |

**冲突处理原则：**
1. 先识别冲突涉及的是目标设计、已作出的决策、代码实现，还是某次验收事实。
2. 设计选择以有效 ADR 和当前正式设计基线为依据；实现事实以当前代码与可复现的验收证据为依据。
3. 阶段进度以建设总计划为统一汇总入口，详细事实回到对应实施记录核实。
4. 发现正式规格与实现不一致时，记录差异并按项目流程处理，不通过静默改写历史文档消除差异。
5. 历史报告只作为其明确分析基线的证据，不自动成为当前实现说明。

## 3. 项目总览与治理

- [GameTest-AI V2.0 整体架构重建方案](overview/GameTest-AI%20V2.0%20整体架构重建方案.md)：项目定位、总体目标和架构重建方向。
- [V2.0 实际建设总计划与交付管理规范](overview/V2.0%20实际建设总计划与交付管理规范.md)：建设路线、阶段安排、交付管理和进度汇总。
- [现有文档审查与整理方案](overview/现有文档审查与整理方案.md)：文档治理背景与第一轮审查。
- [文档分类与归属总表](overview/文档分类与归属总表.md)：逐文件分类、职责、目标路径和处置建议。
- [文档分类方案第二轮审查](overview/文档分类方案第二轮审查.md)：分类复核、迁移前风险和后续步骤。
- [V2.0 全仓库文档引用关系与迁移影响清单](overview/V2.0%20全仓库文档引用关系与迁移影响清单.md)：Markdown 相对链接扫描、路径引用影响、OpenAPI CI 依赖和 ADR-023 核实结果。
- [V2.0 代码与配置级文档路径引用扫描报告](overview/V2.0%20代码与配置级文档路径引用扫描报告.md)：后端、前端、CI、部署脚本、V1 历史代码及根目录配置的路径依赖扫描。
- [V2.0 文档迁移执行台账](overview/V2.0%20文档迁移执行台账.md)：56 项 docs 文件的逐文件目标路径、迁移批次、依赖门禁与执行状态。

## 4. 业务需求与需求分析规格

- [需求分析 Prompt：V1 到 V2 迁移与 Schema 契约](requirements/需求分析-版本迁移与Schema契约.md)
- [需求分析 Prompt：V2 文本与变量契约](requirements/需求分析-Prompt文本与变量契约.md)
- [Requirement Analysis 1.0 业务流程与领域规格](requirements/Requirement-Analysis-1.0-业务流程与领域规格.md)：正式业务契约职责、证据与确认状态、版本身份及历史兼容规则。

本目录中的正式规格定义需求分析的输入输出和兼容约束。实现状态应结合 ADR 与实施记录判断。

## 5. 架构与技术设计

以下技术设计文件已按职责迁入 `docs/architecture/` 与 `docs/architecture/api/`。

- [V2.0 领域模型与 PostgreSQL 数据库设计](architecture/V2.0%20领域模型与%20PostgreSQL%20数据库设计.md)
- [V2.0 字段级数据字典冻结](architecture/V2.0%20字段级数据字典冻结.md)
- [V2.0 SQLAlchemy 2、Alembic 与 FastAPI 项目骨架设计](architecture/V2.0%20SQLAlchemy%202、Alembic%20与%20FastAPI%20项目骨架设计.md)
- [V2.0 ORM 与 Alembic 实施任务拆分](architecture/V2.0%20ORM%20与%20Alembic%20实施任务拆分.md)
- [V2.0 核心 API 契约与关键业务时序设计](architecture/api/V2.0%20核心%20API%20契约与关键业务时序设计.md)
- [OpenAPI V2 机器可读契约](architecture/api/openapi-v2.yaml)
- [GameTest-AI 用例生产业务流程与环节定义](architecture/GameTest-AI用例生产业务流程与环节定义.md)：从项目策略、需求分析到测试点、用例生成、检查、交付和反馈的完整业务流程，以及第一版简化编辑保存流程、版本留痕和任务输入追溯原则。
- [项目策略配置体系与 Prompt 注入架构](architecture/项目策略配置体系与Prompt注入架构.md)：项目策略实体归属、Prompt 组装、任务快照和实施边界。
- [项目策略字段契约 v1.0](architecture/项目策略字段契约-v1.md)：项目策略正文、版本实体、角色投影与 AITask 快照字段。
- [V2.0 产物版本写入与读取链路审查报告](architecture/V2.0产物版本写入与读取链路审查报告.md)：基于当前架构分支代码审查需求分析、测试点、测试用例和 AITask 的版本写入、编辑保存、来源快照与待补齐项。
- [V2.0 数据库 ACL 与产物不可变性审查报告](architecture/V2.0数据库ACL与产物不可变性审查报告.md)：只读审查 Dev / E2E / Staging Runtime 授权矩阵、历史版本/来源快照不可变触发器，以及 AITask.execution_snapshot 的数据库写权限边界。

领域模型、字段字典、API 设计与 OpenAPI 之间应保持一致；若发现差异，应明确记录并修订权威契约，不能只更新导航文字。

## 6. 技术决策（ADR）

- [ADR-018：PR-02 身份认证与组织初始化](decisions/ADR-018-PR02身份认证与组织初始化.md)
- [ADR-019：PR-04 需求分析与澄清并发模型](decisions/ADR-019-PR04需求分析与澄清并发模型.md)
- [ADR-020：PR-05 AI 平台与异步任务执行边界](decisions/ADR-020-PR05-AI平台与异步任务执行边界.md)
- [ADR-021：PR-07 TestCase 来源快照与版本契约](decisions/ADR-021-PR07-TestCase来源快照与版本契约.md)
- [ADR-022：需求分析 Prompt V1 到 V2 契约兼容与启用策略](decisions/ADR-022-需求分析业务契约版本治理与历史兼容策略.md)：补充业务契约身份、Schema 版本隔离、历史数据兼容及 ResultWriter 身份校验决策。
- [ADR-024：全流程人工复核与产物版本依赖管理](decisions/ADR-024-全流程人工复核与产物版本依赖管理.md)：第一版不建设强制复核流程，采用生成、编辑、保存方式；明确版本留痕、任务输入快照和来源追溯原则（Proposed，待确认）。

当前主线目录仍只有 ADR-018 至 ADR-022。ADR-023 已在 PR #12 的源分支 `feature/adr-023-requirement-analysis-testpoint-compat` 中新增，文件状态标注为“已接受；实现待 PR-06 后续切片完成”；但 PR #12 仍为 Draft / Open / 未合并，因此 ADR-023 尚不是当前主线正式决策。扫描时 PR 分支相对本分支已分叉（ahead 24 / behind 7），后续整合前必须先同步主线变更并重新审查差异，不能直接将 PR 分支文件视为主线文件。

## 7. 开发与工程规范

- [本地开发环境搭建](development/本地开发环境搭建.md)
- [Windows / WSL2 开发环境指南](development/windows-wsl2-development-environment.md)
- [后端配置项说明](development/后端配置项说明.md)
- [数据库连接与 Session 规范](development/数据库连接与Session规范.md)
- [Alembic 迁移使用规范](development/Alembic迁移使用规范.md)
- [AI Provider SecretStore 配置说明](development/AI%20Provider%20SecretStore%20配置说明.md)
- [文件存储与对象存储边界](development/文件存储与对象存储边界.md)

## 8. 前端设计规范

- [PR-08 前端设计系统与交互规范](frontend/PR-08-前端设计系统与交互规范.md)

该文档承担前端长期设计系统和交互规范职责；PR-08 的具体实施状态与验收结果见实施记录。

## 9. 部署与运维

- [环境文件索引](deployment/environment-files.md)
- [Windows 本地 PostgreSQL 与 Docker 环境](deployment/local-windows-postgresql-docker-setup.md)
- [PR-05 本地 Provider E2E](deployment/PR-05-local-provider-e2e.md)
- [PR-05 Worker Runtime](deployment/PR-05-worker-runtime.md)
- [本地 E2E Migration 核验](deployment/local-e2e-migration-verification.md)
- [PR-08 Staging 验收手册](deployment/PR-08-staging-acceptance.md)
- [Ubuntu VPS + Docker Compose 部署](deployment/ubuntu-vps-docker-compose.md)
- [Production Readiness Review（2026-12-10）](deployment/production-readiness-review-2026-12-10.md)

部署手册说明操作方法；特定日期的 readiness review 是时间点证据，不应当作持续更新的操作手册。

## 10. 实施记录与交付证据

- [PR-01 后端工程基础设施建设记录](implementation/PR-01-后端工程基础设施建设记录.md)
- [PR-02 身份组织与访问控制建设记录](implementation/PR-02-身份组织与访问控制建设记录.md)
- [PR-03 项目与文件存储边界建设记录](implementation/PR-03-项目与文件存储边界建设记录.md)
- [PR-04 需求文档版本与澄清机制建设记录](implementation/PR-04-需求文档版本与澄清机制建设记录.md)
- [PR-05 AI 平台与异步任务建设记录](implementation/PR-05-AI平台与异步任务建设记录.md)
- [PR-06 测试点生成与质量校验建设记录](implementation/PR-06-测试点生成与质量校验建设记录.md)
- [PR-07 测试用例建设记录](implementation/PR-07-测试用例建设记录.md)
- [PR-08 前端基础工程与应用壳建设记录](implementation/PR-08-前端基础工程与应用壳建设记录.md)
- [Dev API 业务数据库读写验收实施记录](implementation/Dev-API-业务数据库读写验收实施记录.md)
- [E2E PostgreSQL Role Isolation 实施记录](implementation/E2E-PostgreSQL-Role-Isolation实施记录.md)
- [AITask 快照不可变性与 Runtime 列级权限收紧实施记录](implementation/AITask快照不可变性与Runtime列级权限收紧实施记录.md)：AITask.execution_snapshot 不可变触发器、Runtime 列级 UPDATE 白名单及 Dev / E2E / Staging 验证。
- [G4 真实需求样本与模型质量验收记录](implementation/G4-真实需求样本与模型质量验收记录.md)
- [Requirement Analysis 1.0 验收过程与证据记录](implementation/Requirement-Analysis-1.0-验收过程与证据记录.md)：RA1 Gate、正式 API / Worker、真实 Provider 样本与前端浏览器验收的持续证据台账。
- [需求分析 V2 Schema 与校验层实施记录](implementation/需求分析V2-Schema与校验层实施记录.md)
- [需求分析与测试点 Prompt 现状审计记录](implementation/需求分析与测试点Prompt现状审计记录.md)
- [G8-02 前端生产容器建设记录](implementation/G8-02-前端生产容器建设记录.md)
- [G8-03 HTTPS Ingress 可信代理链建设记录](implementation/G8-03-HTTPS-Ingress-可信代理链建设记录.md)
- [G8-04 Staging DB Roles / ACL 建设记录](implementation/G8-04-Staging-DB-Roles-ACL建设记录.md)
- [G8-05 Staging Backup / Restore 建设记录](implementation/G8-05-Staging-Backup-Restore建设记录.md)

实施记录用于追溯交付过程与验收证据；当前阶段状态以建设总计划为入口，并应回到最新记录核实。

## 11. 历史分析资料（已归档）

以下两份报告已迁入 `docs/archive/legacy-v1/`，并在建设总计划中明确标注为 V1 历史来源，不再作为 V2 当前基线：

- [V2.0 核心业务深度分析报告](archive/legacy-v1/V2.0%20核心业务深度分析报告.md)
- [V2.0 现有工程业务资产盘点报告](archive/legacy-v1/V2.0%20现有工程业务资产盘点报告.md)

它们描述的是旧工程/历史源码分析，不应仅因文件名含 V2.0 就被视为当前 V2 实现说明。

## 12. 工程目录内的操作说明

以下 README 位于代码/工程目录，不计入 `docs/` 文档分类总表；它们仍是项目文档体系的一部分，应按具体任务直接阅读：

- `backend/scripts/postgres/dev/README.md`：Dev PostgreSQL 脚本与操作说明。
- `backend/scripts/postgres/e2e/README.md`：E2E PostgreSQL 脚本与操作说明。
- `backend/scripts/postgres/staging/README.md`：Staging PostgreSQL 脚本与操作说明。
- `frontend/README.md`：前端工程开发和运行说明。
- `legacy-v1/README.md`：V1 历史工程说明。

## 13. 文档维护规则

文档迁移已完成。本导航按当前实际路径维护；如后续新增、移动或重命名文档，必须同步修订本页并执行本地链接检查。
