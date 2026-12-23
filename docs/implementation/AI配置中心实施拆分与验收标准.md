# AI 配置中心实施拆分与验收标准

**文档状态：** PR #24～#32 管理中心能力已交付；PR #33～#37 JA-05 / JA-01 / JA-02 / JA-03 自动化补测已合并；JA-05-B 数据库快照不可变保护自动化通过，JA-05-A 真实历史数据核查暂缓  
**目标分支：** `refactor/v2.0.0-architecture`  
**专项归属：** 跨 G5 / G8；不分配未经总计划确认的 G8 子阶段编号。  
**实施原则：** 每个纵向切片独立 PR、CI 和验收；不把设计文档提交视为功能交付。

## 1. 现状基线

### 1.1 已有能力（复用，不重建）

- Provider Catalog、组织级 Provider Config。
- 组织级 Model Config。
- 系统级 / 组织级 Prompt Template。
- 不可变 Prompt Version。
- SecretStore 加密存储和凭据状态管理。
- Provider / Model / Prompt 现有管理 API 和 RBAC 权限码。
- AI Task 创建时的模型配置、Prompt Version 和 execution snapshot。

### 1.2 尚缺能力

- **已交付：** 面向当前组织的权限上下文查询 API。
- **已交付：** 追加式 AI 配置审计表、数据库防篡改约束和查询 API。
- **已交付：** 配置变更与审计事件统一事务边界。
- **PR #29 已交付：** Prompt 单版本详情 API 与元数据优先的版本列表体验。
- **PR #29 已交付：** React 管理中心只读页面、导航复用和权限上下文复用。
- **已交付：** Provider 管理写操作（PR #30）及 Model 管理写操作（PR #31）。
- **PR #32 已交付：** Prompt 模板管理写操作、追加版本、Prompt capability fail-closed 和相关审计 / 不可变性测试。
- **后续保留：** 尚未覆盖的真实浏览器角色 / 组织组合验收。

### 1.3 明确不在本轮范围

- 不修改业务代码、ORM、Migration 或 OpenAPI。
- 不调用真实 Provider，不执行连通性测试，不产生 Provider 费用。
- 不做 AI 用量统计、费用分析、模型发现、Prompt 在线试跑、A/B、审批流、自定义角色或物理删除。
- 不改写历史任务配置快照。
- 不把 PR-05 的历史遗留补验混入本专项。

## 2. 阶段与 PR 编号策略

总计划当前阶段为 G0～G9，PR-09 为最近已关闭交付。AI 配置中心同时涉及 G5 后端平台配置和 G8 前端管理界面，不能简单归入 G8 UI，也不能宣称 PR-05 已包含完整管理中心。

因此本专项按跨阶段能力管理；具体 PR 编号和切片编号在进入正式实施前，结合总计划当前 HEAD、已存在 PR 和依赖状态再冻结。本文件不提前创建 G8-09 / G8-10 / G8-11 或其他编号。

本专项不改变 PR-05 当前“建设冻结、验收未关闭”的历史状态；如实施需要调整 G5 冻结范围，必须在正式实施计划中明确记录批准的范围例外、依赖和交付边界，不得静默扩大 PR-05。

## 3. 实施切片与依赖

| 顺序 | 切片 | 主要交付 | 前置条件 |
|---|---|---|---|
| A | 管理中心基础框架 | 组织权限查询 API、前端权限上下文、一级导航、页面骨架 | **已交付并合并：PR #24** |
| B | 审计基础设施 | Audit ORM / Migration、追加式约束、白名单快照、事务边界、查询 API | **已交付并合并：PR #25～#28，联合验收通过** |
| C | Provider 管理 | Provider 只读列表（PR #29）及创建、编辑、启停、凭据替换 / 撤销（PR #30）均已交付 | B 已验收；PR #30 已合并并通过 CI |
| D | Model 管理 | Model 列表、创建、编辑、启用 / 停用（PR #31 已交付） | B 已验收；PR #31 已合并并通过 CI |
| E | Prompt 管理 | 模板与版本只读列表 / 详情（PR #29）及模板写入、追加版本（PR #32）均已交付 | B 已验收；PR #32 已合并并通过主线 CI |
| F | 联合验收 | 权限、租户隔离、凭据安全、审计原子性、历史任务快照、浏览器验收 | C～E 完成 |

Provider / Model / Prompt 的写入 UI 和 API 只有在 B 审计基础设施验收通过后才可开放。A 可以先交付只读骨架和权限上下文，不提前开放写操作。

## 4. 关键技术实施约束

### 4.1 事务控制
现有 Config Service 内部存在自行 commit 的路径。实施审计时必须收敛为由 Service / Unit of Work 控制事务，确保配置写入和审计写入原子提交。禁止配置先提交、审计后补写。

### 4.2 租户与权限
所有查询和写入都必须以当前组织为边界。Model 不能绑定其他组织 Provider。前端权限隐藏不替代后端 `require_org_permission`。

### 4.3 凭据
SecretStore 继续作为凭据加密边界。API、日志、异常、审计、前端缓存不得暴露明文或密文。替换和撤销必须有不同审计事件。

### 4.4 Prompt 与任务快照
系统级 Prompt 只读，组织级模板可管理；Prompt Version 只追加。历史任务引用的 Prompt Version 和 execution snapshot 不随当前配置变化。

### 4.5 审计
事件快照严格遵守《AI 配置审计数据模型与 API 契约》的字段白名单。审计查询按 organization_id 过滤，稳定游标排序为 created_at DESC、id DESC。

## 5. 首期验收 Gate

### 5.1 权限与租户
- 有效 Membership 校验正确。
- Owner / Admin / Test Lead 按现有权限映射可管理。
- Tester / Viewer 无权访问配置中心数据。
- 跨组织读取、写入和 Provider 绑定均被拒绝。
- 前端菜单与按钮按权限展示；后端仍强制授权。

### 5.2 凭据与安全
- Secret 不出现在 API 响应、日志、异常、审计快照或前端持久化。
- Provider Base URL 清理和校验有效。
- 凭据替换、撤销与 Provider 禁用语义分离。
- 禁用与撤销危险操作二次确认。

### 5.3 配置和 Prompt
- Model 不能绑定其他组织 Provider。
- 系统 Prompt 只读，组织 Prompt 元数据可管理。
- Prompt Version 不可更新/删除，只能追加新版本。
- 版本列表元数据优先，详情 API 按需读取正文。
- 不提供资源物理删除。

### 5.4 审计
- 每次成功配置变更恰好产生对应审计事件。
- 审计写入失败时配置变更回滚。
- 审计表 UPDATE / DELETE 被数据库触发器和应用账号权限阻止。
- 快照只记录白名单字段，不保存 Secret、密文和完整 Prompt 正文。
- 组织隔离、筛选和稳定游标分页正确。

### 5.5 历史任务
- 创建任务时冻结的 Provider / Model / Prompt / execution snapshot 保持不变。
- 修改或禁用当前配置不重写既有任务上下文。
- 凭据撤销对新执行的阻断语义与既有 G5 契约一致。

## 6. 测试策略

- Backend：权限 Service / API、租户隔离、审计白名单、事务回滚、不可变约束、游标分页、Prompt Version 详情、历史任务快照回归。
- Database：Migration upgrade / downgrade 边界、触发器、应用角色权限、外键和索引。
- Frontend：权限上下文加载失败、组织切换、无权状态、凭据表单清理、二次确认、审计只读、Prompt 版本详情。
- Contract：OpenAPI 结构验证及前后端 Schema 对齐。
- Browser：使用不同角色和组织的真实账号验证页面入口、写操作拦截及租户切换。
- 不为本专项运行真实 Provider 请求；可使用 Mock / Fake Adapter 测试界面和配置管理逻辑。

所有新增或修改的测试函数遵循总计划中的中文 docstring 与测试点输出规范。未执行的测试必须标记为未执行，不得推断通过。

## 7. 交付与关闭规则

- 每个切片形成独立 PR 和可审查 diff。
- 每个 PR 必须列出变更文件、Migration 影响、测试命令、CI 证据、未验证范围和风险。
- 文档、OpenAPI、数据字典与实际实现同步。
- 不因页面可见或 API 返回成功就宣称权限、审计或安全验收通过。
- 全部 Gate 通过后才关闭专项；部分切片完成应如实记录。
- 本文件冻结实施边界和验收要求。前端只读管理界面首期已获用户授权；该授权不包含配置写操作、真实 Provider 调用、AI Review、部署或合并。


## 8. PR #29 结项与第二切片只读准备（2026-12-22）

### 8.1 PR #29 结项

- PR #29：[#29 AI Configuration: read-only management center](https://github.com/pengfei-site/GameTest-AI/pull/29)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`775bfa226528b74590832aa3fdcdbfa975ab1967`。
- 已交付：配置概览、Provider / Model 只读列表、Prompt 模板与版本元数据 / 按需详情、配置审计筛选和游标分页；组织权限和 `ai_config.read` 控制。
- PR 合并前四项 CI（Backend、Frontend、Staging Compose Validation、Shell Script Line Endings）全部通过；合并后主线四项 CI 全部通过。
- 用户确认 E2E 环境下本地浏览器冒烟验收通过。未据此推断所有权限角色和组织切换组合均已真实浏览器验证。
- 未部署、未调用真实 Provider、未启用 AI Review；`AIConfigurationService.AUDIT_WRITES_ENABLED = False` 保持关闭。

### 8.2 第二切片只读准备结论

**历史准备结论（PR #30 实施前）：** 当时建议目标为“Provider 管理与凭据安全能力”，尚未冻结实施范围，也未获代码实施授权。该候选方向随后经 Gate 设计冻结、用户授权并由 PR #30 实施交付；本段保留为历史决策记录，不代表当前状态。Model 和 Prompt 写操作当时及当前均未纳入 Provider 切片。

正式实施前必须先设计并验证写入 Gate 的资源级隔离。当前 `AUDIT_WRITES_ENABLED` 是配置 Service 的全局 Gate，不能通过简单设为 `True` 来只开放 Provider；必须确保 Provider、Model、Prompt 写入口可独立控制，且后端 `ai_config.manage`、组织隔离、审计事务原子性继续作为强制边界。

候选交付顺序：
1. 写入 Gate 隔离方案与负向测试矩阵（Provider 开放时 Model / Prompt 仍不可写）。
2. Provider 新建、编辑、启用 / 停用。
3. 凭据替换 / 撤销及 Secret 不回显、不进入日志或审计的验证。
4. PostgreSQL 审计失败回滚、租户隔离、权限和重复操作验收。
5. 前后端联合验收；不执行真实 Provider 连通性测试。

准入条件：先冻结 Gate 设计、API 范围、权限矩阵、审计事件矩阵和验收标准，再由用户单独授权正式实施。当前不创建分支 / PR，不修改业务代码，不开放 Gate，不调用真实 Provider，不启用 AI Review，不部署。


详细结项与跨会话交接摘要见 [PR #29 首期结项与第二切片交接记录](AI配置中心-PR29首期结项与第二切片交接记录.md)。


## 9. 第二切片正式设计冻结：Provider 管理与凭据安全（2026-12-22）

### 9.1 写入 Gate 分层

第二切片采用“全局审计总闸 + 资源独立 Gate + 组织权限”的三重约束：

| Gate | 默认值 | 控制范围 |
|---|---:|---|
| `AUDIT_WRITES_ENABLED` | `False` | 全局安全总闸；关闭时所有 AI 配置写操作均拒绝 |
| `PROVIDER_WRITES_ENABLED` | `False` | Provider 创建、编辑、启用 / 停用、凭据替换 / 撤销 |
| `MODEL_WRITES_ENABLED` | `False` | Model 创建、编辑、启用 / 停用 |
| `PROMPT_WRITES_ENABLED` | `False` | Prompt 模板创建 / 修改及追加版本 |

任何配置写操作必须同时满足：

1. 全局 `AUDIT_WRITES_ENABLED` 已开启；
2. 对应资源 Gate 已开启；
3. API 调用者通过当前组织的 `ai_config.manage` 权限校验；
4. 组织归属、资源关系和业务校验通过；
5. 审计事件成功写入，并与配置变更在同一数据库事务中提交。

资源 Gate 在 Service 层强制执行；组织权限在 API 层通过现有 RBAC 强制执行。前端能力展示只用于交互，不构成安全边界。审计不是可选插件或独立开关：审计失败必须回滚配置变更。

### 9.2 第二切片冻结范围

**纳入：Provider 管理与凭据安全**
- Provider 新建、编辑、启用 / 停用。
- 凭据替换和撤销；凭据只允许写入，不允许明文读取。
- Provider 写入对应的审计事件、白名单快照和事务原子性。
- 当前组织权限、Membership、跨组织资源访问和 Provider 归属校验。
- 前端 Provider 管理交互及后端实际可写能力反馈。
- 对 Gate 组合、权限拒绝、审计失败回滚和 Secret 泄露风险的联合验收。

**明确排除：**
- Model 写入和 Model 启停；`MODEL_WRITES_ENABLED` 保持默认关闭。
- Prompt 模板写入和 Prompt Version 追加；`PROMPT_WRITES_ENABLED` 保持默认关闭。
- Provider 连通性测试、真实 Provider 请求或任何可能产生费用的调用。
- AI Review、部署、生产环境 Gate 开启、资源物理删除。
- 未经单独授权的 PR 合并。

### 9.3 Gate 与权限 / 前端能力契约

- 现有 `ai_config.manage` 是必要条件，但不代表用户拥有当前环境的实际写入能力。
- 前端不得仅凭 `ai_config.manage` 显示可执行写操作。
- 实施时应提供组织上下文内的有效写入能力反馈（独立能力查询接口或等价的服务端响应契约），由后端综合权限和 Gate 状态计算；组织切换后必须重新获取。
- 所有写 API 必须在 Service 层再次校验全局 Gate 和资源 Gate，不能依赖前端隐藏按钮。
- Gate 状态默认关闭；本切片实现和测试完成不等于授权打开任何环境的 Gate。

### 9.4 必须覆盖的负向与回归验收

1. 全局 Gate 关闭时，Provider / Model / Prompt 所有写操作均拒绝。
2. 全局 Gate 开启、仅 Provider Gate 开启时，Provider 写入可按权限执行，Model / Prompt 写入仍拒绝。
3. Provider Gate 关闭时，即使调用者具有 `ai_config.manage`，Provider 写入仍拒绝。
4. 只有 `ai_config.read` 的调用者不能写入。
5. 跨组织 Provider、Membership 缺失 / 失效和越权访问保持既有拒绝语义。
6. 审计 INSERT 失败时，Provider 配置及凭据状态变更全部回滚。
7. Secret 和密文不得出现在响应、审计快照、日志、异常或前端持久化中。
8. 无变化更新、重复撤销等 no-op 不产生虚假审计事件。
9. 仅开放 Provider Gate 时，不得创建或修改 Model / Prompt 数据，也不得产生对应审计事件。
10. 组织切换、能力反馈加载失败和权限变化时，前端不得错误展示可执行写操作。

### 9.5 测试夹具要求

当前 `test_ai_configuration.py` 的 autouse fixture 会全局将 `AUDIT_WRITES_ENABLED` 设置为 `True`。实施 Gate 拆分时必须重构该 fixture：旧集成测试仅显式开启其所需 Gate；Gate 默认关闭和资源隔离的负向测试必须在独立、明确的 Gate 状态下执行，禁止由 autouse fixture 意外放行。

### 9.6 冻结后的实施准入

本节冻结第二切片的技术设计、范围、权限 / Gate 关系和验收标准。**这不是代码实施授权，也不是环境 Gate 开启授权。** 后续须由用户单独授权代码实施；实施授权不自动包含真实 Provider 调用、AI Review、部署、生产 Gate 开启或 PR 合并。


## 10. PR #30 Provider 管理正式结项与 Model 切片交接（2026-12-22）

### 10.1 PR #30 交付与合并

- PR：[#30 AI Configuration: gated provider management](https://github.com/pengfei-site/GameTest-AI/pull/30)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`28c35596ef400bdf539ce1a90ee87eeab749fbd9`。
- 交付范围：Provider 创建、编辑、启用 / 停用、凭据替换 / 撤销；全局审计 Gate、Provider 资源 Gate、组织权限和有效写入能力反馈；配置变更与审计同事务；Base URL 显式清空支持及回归测试。
- PR #30 最终 CI 5/5 通过。合并后主线 5 项 CI 全部通过：Backend CI、Frontend CI、Staging Compose Validation、Shell Script Line Endings、PostgreSQL 16.16 E2E Role Isolation Drill。
- Base URL：显式提交空值可清空已配置 URL；未提交该字段则保留原值。相关测试覆盖清空语义与审计快照脱敏。

### 10.2 当前安全状态

- `AUDIT_WRITES_ENABLED`、`PROVIDER_WRITES_ENABLED`、`MODEL_WRITES_ENABLED`、`PROMPT_WRITES_ENABLED` 默认均为 `False`；本次合并不代表任何运行环境 Gate 已开启。
- Provider 写入仍受全局审计 Gate、Provider Gate、当前组织 `ai_config.manage` 权限、资源归属校验及审计事务原子性约束。
- Model / Prompt 写操作仍未开放；真实 Provider 请求 / 连通性测试、AI Review、部署和生产 Gate 开启均未执行。
- 本次文档同步不运行代码 CI；PR #30 合并后的主线 CI 证据不等于本次 docs-only 提交的 CI 结果。

### 10.3 历史阶段：Model 管理只读实施准备（已由 PR #31 完成实施与验收）

建议下一切片先做只读实施准备，不直接进入代码修改。准备范围至少包括：

1. 盘点现有 Model Config API、Service、Schema、数据模型与 Provider 关联约束。
2. 核对 Model 读写所需的全局审计 Gate、`MODEL_WRITES_ENABLED`、组织 `ai_config.manage` 与后端 capability 契约；Provider-only 能力不得误开放 Model 写入口。
3. 冻结 Model 创建 / 编辑 / 启用 / 停用的 API 范围、字段白名单、校验规则、审计事件和事务边界。
4. 核对跨组织 Provider 绑定拒绝、Provider 禁用状态、模型编码唯一性、no-op、审计失败回滚等负向 / 回归测试。
5. 明确前端 Model 管理交互、能力加载失败和组织切换时的安全降级。
6. 形成文件级实施计划、测试矩阵、风险和验收标准，再由用户单独授权代码实施。

本阶段建议仅做只读准备。不得修改业务代码、创建分支 / PR、合并、部署、调用真实 Provider、启用 AI Review 或开启任何环境 Gate；上述事项均需分别获得明确授权。

### 10.4 交接入口

- 总体设计：[AI 配置中心总体设计与页面信息架构](../architecture/AI配置中心总体设计与页面信息架构.md) 第 10～11 节。
- 实施拆分：[AI 配置中心实施拆分与验收标准](AI配置中心实施拆分与验收标准.md) 第 9～10 节。
- PR #29 历史交接：[PR #29 首期结项与第二切片交接记录](AI配置中心-PR29首期结项与第二切片交接记录.md)。
- PR #30 交接：本文档。


## 11. PR #31 Model 管理切片正式结项与 Prompt 切片交接（2026-12-22）

### 11.1 PR #31 交付与合并

- PR：[#31 AI Configuration: gated Model management](https://github.com/pengfei-site/GameTest-AI/pull/31)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`e7e7f557c73b13b33296e41598d30f2b9bc52f3d`。
- 已交付 Model 创建、编辑、启用 / 停用；列表状态增强；同一组织 + Provider + `model_code` 唯一约束；Provider 可用性校验及归属不可变约束。
- Model 写入必须同时满足 `AUDIT_WRITES_ENABLED`、`MODEL_WRITES_ENABLED`、当前组织 `ai_config.manage` 和资源校验。Provider Gate 不会代替 Model Gate。
- 创建、编辑、启用、停用均写入对应审计事件；审计与配置写入同事务，审计失败回滚；no-op 不产生审计事件。审计快照不记录参数 / 能力 JSON 正文。
- PR #31 最终 CI 5/5 通过；合并后主线 Merge Commit `e7e7f557...` 的 7 项 Check Runs 均为 completed / success。合并后主线 CI 记录包括 Backend、Frontend、PostgreSQL 角色隔离、Staging Compose、Shell Script Line Endings 和 PowerShell 脚本解析检查。
- PR #31 已完成代码审查和正式验收记录；GitHub 自审限制下未将 Review APPROVE 作为验收前提，审查结论以正式 Review COMMENT 和验收记录为准。

### 11.2 当前安全状态与未执行事项

- `AUDIT_WRITES_ENABLED`、`PROVIDER_WRITES_ENABLED`、`MODEL_WRITES_ENABLED`、`PROMPT_WRITES_ENABLED` 默认均为 `False`；代码交付不代表任何运行环境 Gate 已开启。
- Provider / Model 写操作虽已实现，但实际运行环境仍受对应 Gate、组织权限和审计事务共同约束；Prompt 写操作未开放。
- 未部署、未调用真实 Provider、未执行 Provider 连通性测试、未启用 AI Review；未开启任何环境 Gate。
- 本次文档同步为 docs-only，不运行代码 CI；上述主线 CI 是 PR #31 Merge Commit 的验证结果，不代表本次文档提交另行运行代码 CI。

### 11.3 下一阶段：Prompt 管理只读实施准备

只读准备建议核对：

1. Prompt Template / Version 当前 ORM、Schema、Repository、Service、API 和前端实现。
2. 系统级模板只读、组织级模板可管理的权限和资源归属边界。
3. Prompt Version 不可变约束、追加版本 API、详情读取和历史任务快照兼容。
4. `PROMPT_WRITES_ENABLED`、全局审计 Gate、`ai_config.manage` 与后端 capability 的组合行为。
5. Prompt 创建 / 元数据编辑 / 追加版本的审计事件、字段白名单、事务和 rollback 语义。
6. Prompt 正文、Secret、审计快照和日志的敏感数据边界。
7. 前端组织切换、能力加载失败、只读 / 可写状态和负向测试矩阵。

准备产物为现状差异清单、API / 字段级交付矩阵、Gate / RBAC / 租户隔离矩阵、审计矩阵、文件级实施计划、测试命令、验收标准和风险清单。只读准备不修改代码，也不构成 Prompt 写入实施授权。

### 11.4 下一步授权边界

后续 Prompt 代码实施、创建分支 / PR、合并、部署、真实 Provider 请求、AI Review 和任何环境 Gate 开启均须分别取得明确授权。当前不执行上述事项。


## 12. PR #32 Prompt 管理切片结项与后续验收入口（2026-12-22）

- **PR #32 已合并：** Merge Commit `5a2104d0577c03293e3ef13852f6836683e9ce35`，目标分支 `refactor/v2.0.0-architecture`。合并后主线 CI 5/5 全部 completed / success。
- **交付范围：** 组织 Prompt 模板创建、名称 / 描述编辑（含显式清空）、启用 / 停用；追加 Prompt Version；版本元数据列表与按需详情；系统模板只读；前端 Prompt capability 成功且非 fetching 时才开放管理入口，查询失败时 fail-closed。
- **后端完整性：** 需求分析任务 Prompt 查询限定 `business_type == "requirement_analysis"`；审计快照纳入 description；模板 / 版本写入审计失败均回滚；PostgreSQL 原生 SQL UPDATE / DELETE 验证 Prompt Version 不可变。
- **审计与 Gate：** 写入要求 `AUDIT_WRITES_ENABLED AND PROMPT_WRITES_ENABLED AND ai_config.manage`；审计与配置写入同一事务。所有 Gate 仍默认关闭，代码合并不代表环境 Gate 开启。
- **未覆盖 / 暂缓：** 需求分析错误 business_type 的专门负向拒绝测试仍可补强；真实浏览器多角色 / 多组织权限矩阵未因 CI 通过而自动视为完成。不得将未执行场景记录为通过。
- **明确未执行：** 未修改系统 Prompt、未删除模板或版本、未调用真实 Provider、未启用 AI Review、未部署、未开启 Gate。
- **下一步唯一入口：** 对 AI 配置中心开展独立联合验收只读准备，盘点权限 / 组织矩阵、真实浏览器可用账号与任务快照回归证据，形成验收矩阵后再决定是否授权实施；不自动扩大到生产 Gate 或部署。
- 详细交接见 [PR #32 Prompt 管理切片结项与后续切片交接记录](AI配置中心-PR32%20Prompt管理切片结项与后续切片交接记录.md)。


## 13. PR #33 JA-05 自动化补测结项与联合验收状态（2026-12-22）

### 13.1 PR #33 合并与 CI

- PR：[PR #33 — test(JA-05): verify prompt immutability and task snapshots](https://github.com/pengfei-site/GameTest-AI/pull/33)，已合并至 `refactor/v2.0.0-architecture`。
- PR head：`bbd436cf5d12fd6fa44c45567edcb795d2a1b5e4`；Merge Commit：`0513858966ffa2d6e355b99361aeec7420c4ad75`。
- PR 自身 CI 7/7 通过；合并后主线 HEAD 与 Merge Commit 一致，6/6 Check Runs 均为 `completed / success`。主线检查包含 Backend、PostgreSQL 角色隔离与回滚、Compose 配置 / 镜像构建、PowerShell 解析和 Shell 行尾检查。
- 本节 CI 结果对应 PR #33 Merge Commit；本次文档同步是 docs-only，不表示文档提交另行运行了代码 CI。

### 13.2 JA-05 自动化补测结果

- Prompt Version：在 PostgreSQL 测试环境中使用原生 SQL 验证 UPDATE / DELETE 被不可变 Trigger 拒绝。
- 历史任务快照：创建任务 T1 后修改当前 Provider Base URL、Model 展示名称 / 参数 / 能力并追加 Prompt v2；重新读取 T1，execution_snapshot 保持不变。
- 执行路径：Capturing Fake Adapter 捕获需求分析任务执行请求，确认仍使用旧快照中的 Base URL、model_code、parameters 和旧 Prompt 渲染内容；Worker claim / 状态转换后再次验证快照不变。
- 测试使用 Fake Adapter，不访问网络、不调用真实 Provider；本 PR 仅修改测试文件，不改变业务逻辑、Migration 或 Schema。

### 13.3 JA-05 结论和保留项

| 子项 | 状态 | 证据 / 限制 |
|---|---|---|
| Prompt Version 数据库不可变 | 自动化通过 | PostgreSQL 原生 UPDATE / DELETE 负向测试 |
| 历史任务快照独立性 | 自动化通过 | Fake Adapter 执行路径 + Worker 状态流转回归 |
| 真实历史数据一致性 | 未验证 | 尚未授权或执行真实历史数据库只读核查 |
| execution_snapshot 数据库层直接修改保护 | 未确认 | 尚未核实 JSONB 字段是否有 Trigger / ACL 等保护 |

因此 JA-05 自动化补测通过，但整体仍为部分通过。应用执行路径保持快照不等同于数据库层禁止直接 UPDATE。真实历史数据核查需另行获得只读访问授权；不得回写或修复历史数据。

### 13.4 JA-01～JA-05 联合验收当前状态（2026-12-23 更新）

| 验收项 | 当前结论 | 已有证据 | 保留项 |
|---|---|---|---|
| JA-01 RBAC 权限矩阵 | **部分通过** | Owner / Admin / Test Lead 与 Tester / Viewer 后端 API 读写权限矩阵通过；暂停 Membership 后权限上下文及直接 Provider API 拒绝通过；JA-04 实际浏览器无权限、只读、可管理三类场景通过 | 未逐一真实浏览器验证 Owner / Admin / Test Lead / Tester / Viewer 五个系统角色，也未验证浏览器中的暂停 Membership。因尚未创建对应测试角色，五角色矩阵暂缓、未验证；不创建角色、不修改权限配置、不以现有角色替代 |
| JA-02 组织隔离 | **当前约定范围内验收通过** | 后端跨组织 API 隔离、前端 A→B 专项自动化通过；JA-04-05 真实浏览器 A→B→A 通过，数据与 Capability 随组织切换，旧表单 / 选中资源 / 版本详情清理，审计分页重置，切回 A 后数据恢复 | 不代表真实生产数据库隔离审计完成 |
| JA-03 Gate 与审计 | **自动化验收通过** | 四个 Gate 独立组合、Capability 对齐、API 层阻断、阻断后配置 / 审计不变、PostgreSQL 原生审计失败回滚、Prompt 管理权限负向矩阵通过 | 真实浏览器和真实生产环境 Gate 行为未验证；所有写入 Gate 仍关闭 |
| JA-04 前端浏览器 | **部分通过** | 无权限、只读、可管理（Gate 关闭）、组织 A→B→A、系统 Prompt 只读真实浏览器场景通过 | JA-04-04 Capability loading / request failure / refresh fail-closed 由用户决定暂缓，未验证；Gate 开启后的真实写入流程未验证 |
| JA-05 历史任务兼容 | **部分通过** | Prompt Version PostgreSQL 原生 UPDATE / DELETE 拒绝；历史任务 execution snapshot 应用执行路径独立性通过；PR #37 已补齐 execution_snapshot 数据库 Trigger 自动化保护 | 真实历史业务数据未核查；本地 E2E 数据库只读账号 / 权限边界尚未单独验收，JA-05-A 暂缓 |

联合状态解释：
- JA-02 的“当前约定范围内验收通过”包含自动化组织隔离证据和 JA-04-05 真实浏览器 A→B→A 证据，不代表生产数据库审计。
- JA-03 的“自动化验收通过”不代表真实浏览器或生产 Gate 行为已验证；四个 Gate 仍保持关闭。
- JA-01、JA-04、JA-05 仍为部分通过，不能因其他验收项通过而整体抬升。
- JA-04-04 与 JA-01 五角色浏览器矩阵均保持暂缓 / 未验证，不得用组件测试或三类权限场景替代。
- JA-05 应用执行路径快照独立性不等于数据库层禁止直接 UPDATE；真实历史数据与 DB-level protection 仍是独立未验证项。

PR CI 成功不代表全部真实浏览器场景或真实历史数据已核查。详细证据分别见 JA-01～JA-05 独立结项记录。

### 13.5 安全与授权边界

本次未部署、未调用真实 Provider、未启用 AI Review、未开启任何配置写入 Gate、未连接或修改真实历史数据库。真实浏览器验收、真实历史数据只读核查、数据库层快照保护方案及后续代码补测均须分别规划并取得授权。


## 14. PR #34 JA-01 RBAC 权限矩阵自动化补测结项（2026-12-23）

### 14.1 合并与 CI

- PR：[PR #34 — test(JA-01): complete AI configuration RBAC matrix](https://github.com/pengfei-site/GameTest-AI/pull/34)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`719607309bf71e86dd5ce5ba8dd791dc5ab2ecb0`。
- 合并后主线 CI 4/4 全部 `completed / success`，覆盖 Backend CI、Staging Compose Validation、Shell Script Line Endings 及对应 Compose / 脚本解析检查。该结果只证明对应自动化流水线通过，不代表真实浏览器验收通过。
- 本次文档同步为 docs-only，不表示文档提交另行运行代码 CI。

### 14.2 JA-01 自动化证据

- 系统角色 API 矩阵：Owner、Admin、Test Lead 对 Provider、Model、Prompt、Audit 读取请求均允许；Provider、Model、Prompt 创建请求均允许。
- Tester、Viewer 对上述读取和创建请求均按预期拒绝。
- Membership 暂停后，组织权限上下文、直接 Provider GET 和 POST 请求均按预期返回 404。
- 测试使用隔离的测试用户 / 组织和测试凭据，不访问真实 Provider；不把 UI 隐藏按钮作为后端权限证明。

### 14.3 结论与保留项

| 子项 | 状态 | 证据 / 限制 |
|---|---|---|
| Owner / Admin / Test Lead 后端读取与写入授权 | 自动化通过 | 系统角色 API 参数化矩阵 |
| Tester / Viewer 后端读取与写入拒绝 | 自动化通过 | 系统角色 API 参数化矩阵 |
| 暂停 Membership 后权限上下文与 AI API 拒绝 | 自动化通过 | 权限上下文、Provider GET / POST 测试 |
| 真实浏览器五角色矩阵 | 未验证（暂缓） | 尚未创建对应测试角色；不创建角色、不修改权限配置、不以现有角色替代 |

**JA-01 结论：后端自动化权限矩阵通过，真实浏览器五角色矩阵因尚未创建对应测试角色而暂缓、未验证，整体部分通过。** 真实浏览器验收仍需逐角色验证导航、页面读取、操作入口、直接访问和组织上下文；不得以 CI 成功或 JA-04 三类权限场景代替完整五角色矩阵。

### 14.4 安全与授权边界

本次仅合并自动化测试补测并同步文档；未部署、未调用真实 Provider、未启用 AI Review、未开启任何配置写入 Gate。真实浏览器验收须另行安排；本次授权不包含业务代码变更或运行环境操作。

## 15. PR #35 JA-02 组织隔离自动化补测结项（2026-12-23）

### 15.1 合并与 CI

- PR：[PR #35 — test(JA-02): complete organization isolation coverage](https://github.com/pengfei-site/GameTest-AI/pull/35)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`10374dd96c79ed2b74bcc06b9ea5735269af3490`；合并后主线 HEAD 与该提交一致。
- PR CI 4/4 全部 `completed / success`；合并后主线 CI 4/4 全部 `completed / success`，覆盖 Backend CI、Frontend CI、Staging Compose Validation、Shell Script Line Endings。
- 合并后主线运行记录：Backend `51116094250`、Frontend `51116094247`、Staging Compose `51116094505`、Shell Script Line Endings `51116094605`。
- 本次文档同步为 docs-only，不表示文档提交另行运行代码 CI。

### 15.2 JA-02 自动化证据

- 后端新增 Prompt Template 与 Prompt Version 跨组织 API 边界测试。两个组织均为测试用户授予 Owner 权限，再使用组织 A 的资源 ID 从组织 B 访问，Template、Version 列表、版本元数据和版本详情均按预期返回 404。
- 前端新增 AI 配置中心组织 A→B 切换专项测试：组织数据与 capability 按组织重新加载；组织 A 的迟到 capability 响应不能覆盖组织 B；Provider 编辑表单状态清理；Prompt Version 详情不残留；审计分页 cursor 重置。
- PR #35 仅修改后端和前端测试文件，没有修改业务逻辑、ORM、Migration 或 Gate。

### 15.3 结论与保留项

| 子项 | 状态 | 证据 / 限制 |
|---|---|---|
| Provider / Model / Prompt / Version / Audit 后端组织隔离 | 自动化通过 | 既有后端租户隔离测试；本次补齐 Prompt Template / Version API 边界 |
| Prompt Template 与 Version 跨组织资源 ID 拒绝 | 自动化通过 | 两组织均具备 Owner 权限，跨组织访问返回 404 |
| 前端组织 A→B 数据与 capability 隔离 | 自动化通过 | 组织切换、迟到 capability 响应专项测试 |
| 表单、版本详情与审计 cursor 清理 | 自动化通过 | Provider 编辑表单、Prompt Version 详情、审计分页状态专项测试 |
| 真实浏览器 A→B→A 组织切换 | 真实浏览器通过 | JA-04-05 实际浏览器验收：数据与 Capability 随组织切换，表单 / 选中资源 / 版本详情不残留，审计分页重置，切回 A 后数据恢复 |

**JA-02 结论：当前约定范围内验收通过。** 后端 API / 前端组织切换专项自动化通过，且 JA-04-05 已补充真实浏览器 A→B→A 通过证据。本结论不代表真实生产数据库隔离审计完成。

### 15.4 安全与授权边界

本次补测使用隔离测试数据；未访问真实业务数据库，未调用真实 Provider、未启用 AI Review、未部署、未开启任何配置写入 Gate。JA-04-05 真实浏览器 A→B→A 已通过；真实生产数据库隔离审计仍须另行安排只读核查并取得授权。


## 16. JA-03 Gate 与审计联合验收结项（PR #36）

### 16.1 交付与证据

- PR：[#36 — test(JA-03): complete Gate and audit failure matrix](https://github.com/pengfei-site/GameTest-AI/pull/36)，Merge Commit：`1774967d605d42a682fc9905bda901287e49388b`，已合并至 `refactor/v2.0.0-architecture`。
- 修改范围为自动化测试与 PostgreSQL E2E workflow 触发路径，没有修改生产业务逻辑、ORM、Migration 或 Gate 默认值。
- GAP-01：四个 Gate 的独立组合、Capability 对齐、API 层 503 拦截、被阻断后配置及审计状态不变，自动化通过。
- GAP-02：PostgreSQL 原生审计 INSERT trigger 拒绝时，Model create、Prompt Template create/update、Prompt Version append 均验证事务回滚；Provider 原有原生回滚覆盖保留。移除拒绝 trigger 后写入恢复。
- GAP-03：Owner / Admin / Test Lead 对 Prompt Template update 与 Prompt Version append 按预期允许；Tester / Viewer 按预期返回 404。
- PR #36 合并后主线 CI 4/4 `completed / success`：Backend `51124533018`、PostgreSQL 16.16 E2E Role Isolation Drill `51124532686`、Staging Compose Validation `51124532706`、Shell Script Line Endings `51124532721`。Backend 测试为 314 passed、3 skipped。

### 16.2 JA-03 验收结论

**JA-03 自动化验收通过。** 四个 Gate 独立组合、API 层阻断、Prompt 管理权限负向矩阵，以及 Model / Prompt PostgreSQL 原生审计失败回滚均已获得自动化证据；既有审计组织隔离、cursor 绑定、快照脱敏和 append-only 保护回归通过。

真实浏览器中的权限 / Gate 操作路径及真实生产环境 Gate 行为仍未验证。因此，自动化通过不等于真实浏览器或生产环境验收通过。

### 16.3 安全边界与后续

- `AUDIT_WRITES_ENABLED`、`PROVIDER_WRITES_ENABLED`、`MODEL_WRITES_ENABLED`、`PROMPT_WRITES_ENABLED` 仍保持默认关闭；没有因代码合并而开启。
- 未调用真实 Provider、未启用 AI Review、未部署、未访问或修改真实业务数据库。
- 本次文档同步为 docs-only；不宣称本次文档提交另行运行代码 CI。
- JA-03 详细证据见 [JA-03 Gate 与审计联合验收结项记录](AI配置中心-JA03-Gate与审计联合验收结项记录.md)。

## 17. JA-04 前端真实浏览器验收结项（2026-12-23）

### 17.1 环境预检

- 本地分支 `refactor/v2.0.0-architecture` 与远程主线均为 `1036b42971ed08ba950a331e85107fd18d85c88f`，工作区状态输出未显示未提交改动。
- Node.js `v26.13.1`、npm `11.20.0`；API readiness HTTP 200，database 状态 ok；前端 HTTP 200。
- Docker 29.10.1 Client / Server 正常；API、PostgreSQL 容器 healthy，Worker 容器运行。项目本地 E2E Compose 文件为 `docker-compose.local-e2e.yml`。最初未指定 `-f` 的 `docker compose ps` 报错仅因项目没有默认命名的 Compose 文件；后续通过 `docker ps` 确认容器状态。
- 预检及浏览器验收没有启动 / 重启容器，没有触发 AI 任务或 Provider 请求。

### 17.2 真实浏览器验收记录

| 验收项 | 结果 | 实际观察 |
|---|---|---|
| JA-04-01 无权限角色 | 真实浏览器通过 | 导航隐藏；直接访问未展示配置数据 |
| JA-04-02 只读角色 | 真实浏览器通过 | Provider、Model、Prompt Template / Version、Audit 可查看；无写入入口 |
| JA-04-03 可管理角色 | 真实浏览器通过（Gate 关闭） | 管理权限与 Capability 识别正常；四个 Gate 关闭时写入口保持关闭 |
| JA-04-04 Capability loading / failure / refresh fail-closed | **暂缓，未验证** | 用户决定本轮不执行故障注入 / 加载失败场景 |
| JA-04-05 组织 A→B→A | 真实浏览器通过 | 数据与 Capability 随组织切换；表单、选中资源、版本详情不残留；审计分页重置；切回 A 数据恢复 |
| 系统 Prompt 只读专项 | 真实浏览器通过 | 系统 Prompt 不能编辑、启停或追加版本 |

### 17.3 结论与证据边界

**JA-04 整体部分通过。** 本轮实际执行的五组真实浏览器检查（无权限、只读、可管理且 Gate 关闭、组织切换、系统 Prompt 只读）均由用户报告通过。JA-04-04 未执行，必须保持未验证，不得以组件测试或既有自动化结果代替真实浏览器故障场景证据。

可管理角色的通过范围仅限 Gate 关闭时的权限识别与 fail-closed 预期行为；本轮没有开启 Gate，因此不代表真实配置写操作已在浏览器中通过。

### 17.4 安全与授权边界

本轮只读验收未修改配置、未开启 `AUDIT_WRITES_ENABLED` / `PROVIDER_WRITES_ENABLED` / `MODEL_WRITES_ENABLED` / `PROMPT_WRITES_ENABLED`，未调用真实 Provider、未创建 AI 任务、未部署、未启用 AI Review。未收集账号密码、Token 或 API Key。

## 18. PR #37 JA-05-B 任务执行快照数据库不可变保护结项（2026-12-23）

### 18.1 合并与主线 CI

- PR：[PR #37 — test(JA-05): enforce immutable AI task execution snapshots](https://github.com/pengfei-site/GameTest-AI/pull/37)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`59ee88d9e59087ccdda587c893da2d41941ed0ab`；合并后主线 HEAD 与该提交一致。
- 合并后主线 CI 4/4 全部 `completed / success`：Backend CI、PostgreSQL 16.16 E2E Role Isolation Drill、Staging Compose Validation、Shell Script Line Endings。该结果对应 PR #37 Merge Commit；本次文档同步为 docs-only，不表示文档提交另行运行代码 CI。

### 18.2 数据库保护行为

- Migration：`0023_ai_task_execution_snapshot_immutable`。
- Trigger 仅针对 `ai_tasks.execution_snapshot` 的 UPDATE：当 `OLD.execution_snapshot IS DISTINCT FROM NEW.execution_snapshot` 时拒绝，SQLSTATE 为 `55000`。
- INSERT 时允许写入初始快照；相同值 no-op UPDATE 允许；Worker 对 status、progress、时间戳、错误信息等其他字段的正常更新允许。
- PostgreSQL 自动化覆盖 ORM / Core 更新拒绝、no-op、Worker 其他字段更新和事务回滚；E2E SQL 验证 Runtime 与表 Owner 的普通 UPDATE 均被 Trigger 拒绝。
- Runtime 与 Migration 身份分离；Runtime 非表 Owner / Superuser，且不具备 DDL 管理权限。

### 18.3 JA-05 状态与限制

| 子项 | 当前状态 | 说明 |
|---|---|---|
| Prompt Version 不可变 | 自动化通过 | PostgreSQL 原生 UPDATE / DELETE 拒绝 |
| 历史任务快照应用执行路径独立性 | 自动化通过 | 当前配置变化后仍使用创建任务时冻结的快照 |
| execution_snapshot 数据库层不可变保护 | 自动化通过 | PR #37 Trigger 与 PostgreSQL / E2E 测试通过 |
| 真实历史任务数据一致性 | 暂缓 / 未验证 | JA-05-A 尚未执行真实历史数据查询 |

**JA-05-B 自动化验收通过；JA-05 整体仍为部分通过。** JA-05-A 本地 E2E 历史数据只读核查暂缓，前置条件是单独验收 E2E 数据库账号、角色权限和只读边界。当前测试账号具备 INSERT / UPDATE 权限，不满足既定只读核查前置条件；未执行历史业务数据查询。

Trigger 可阻止普通 Runtime 及表 Owner 的普通 UPDATE 修改快照，但不能描述为对拥有 DDL 管理权限的数据库 Owner / Superuser 的绝对防绕过保证。应继续限制迁移身份，运行时身份不得拥有表结构管理或禁用 Trigger 的权限。

### 18.4 安全与授权边界

PR #37 已合并，主线 CI 通过；本次文档同步仅更新文档，不修改代码、Migration 或数据库，不运行数据库查询 / 写入，不部署，不调用真实 Provider，不启用 AI Review，也不打开任何配置写入 Gate。详细证据见 [JA-05-B 数据库快照不可变保护结项记录](AI配置中心-JA05-B-数据库快照不可变保护结项记录.md)。


## 19. PR #38 本地 E2E Migration URL fail-closed 修复结项（2026-12-23）

### 19.1 变更范围

- PR：[#38 — fix(local-e2e): require explicit migration database URL](https://github.com/pengfei-site/GameTest-AI/pull/38)，Merge Commit：`39e5d2c1c91a0f9b0dd99689f1a6b2ad2371028c`。
- `docker-compose.local-e2e.yml` 的 Migration 服务将 `DATABASE_URL` 改为必填 `APP_MIGRATION_DATABASE_URL`；不再提供带 `unset` 占位密码的默认连接串。变量缺失时 `docker compose config` 必须失败。
- `.env.local-e2e.example` 明确说明：`scripts/switch-environment.ps1` 会从 Migrator 凭据生成 URL；直接执行 Compose Migration 时，调用方必须显式提供 URL-encoded 的 `postgresql+asyncpg` Migrator login URL。Runtime login 不得用于 Migration。
- PostgreSQL E2E workflow 增加两类契约检查：未设置 URL 时配置解析失败且错误提示明确；提供 CI synthetic Migrator URL 时，Migration 服务准确接收该 URL。正向检查显式启用 `migration` profile。
- `scripts/switch-environment.ps1` 原有 E2E URL 生成逻辑已满足要求，因此本次未修改该脚本。

### 19.2 合并后主线 CI 证据

| Workflow | Run ID / Run | 结果 |
|---|---|---|
| PostgreSQL 16.16 E2E Role Isolation Drill | `51282341295` / #842 | completed / success |
| Shell Script Line Endings | `51282341220` / #3187 | completed / success |

PostgreSQL workflow 的 `role-isolation-forward-and-rollback` 与 `powershell-restore-script-parse` 两个 Job 均成功。前者包含 Compose URL 正负向契约检查、Migrator / Owner / Runtime 身份隔离、Migration smoke、审计 append-only 与任务快照保护验证，以及回滚后安全基线恢复断言。

合并后远程主线 `refactor/v2.0.0-architecture` 与 Merge Commit `39e5d2c1c91a0f9b0dd99689f1a6b2ad2371028c` compare 结果为 `identical`。

### 19.3 本地迁移状态与安全边界

- 本次只修复 Compose 配置契约和 CI 检查，没有在用户本地执行 Migration。
- 用户此前查询的本地 E2E 数据库 Alembic revision 为 `0011_ai_model_provider_code_unique`。PR 合并及 CI 通过不会自动修改本地数据库；本地 revision 仍需在用户实际执行后重新查询确认。
- 此前直接执行 Compose config 时未设置 `APP_MIGRATION_DATABASE_URL`，会命中旧的占位默认值；修复后该场景将 fail closed。经 `scripts/switch-environment.ps1` 切换 E2E 环境，或直接显式提供 Migrator URL，才是预期接线方式。
- 本次未访问或修改本地数据库、命名卷和数据库角色；未执行 Migration / ACL 脚本；未部署、未调用真实 Provider、未开启 AI 配置写入 Gate、未启用 AI Review。
- 本节记录的 CI 是 PR #38 合并后主线代码 CI；本次文档更新为 docs-only，不另行运行代码 CI。
