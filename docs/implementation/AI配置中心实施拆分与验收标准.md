# AI 配置中心实施拆分与验收标准

**文档状态：** 权限上下文、审计基础设施及 PR #29 前端只读管理界面首期均已交付并验收；第二切片处于只读准备阶段  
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
- **后续保留：** 管理写操作、凭据操作及尚未覆盖的真实浏览器角色 / 组织组合验收。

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
| C | Provider 管理 | Provider 只读列表与状态展示（PR #29 已交付）；写入及凭据操作属于后续切片 | B 已验收；只读界面已交付 |
| D | Model 管理 | Model 只读列表与状态展示（PR #29 已交付）；写入及启停属于后续切片 | B 已验收；只读界面已交付 |
| E | Prompt 管理 | 模板与版本只读列表 / 详情（PR #29 已交付）；模板写入及追加版本属于后续切片 | B 已验收；详情 API 和只读界面已交付 |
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

建议目标为“Provider 管理与凭据安全能力”，但当前仅为候选方向，尚未冻结实施范围，也未获代码实施授权。Model 和 Prompt 写操作暂不纳入该候选切片。

正式实施前必须先设计并验证写入 Gate 的资源级隔离。当前 `AUDIT_WRITES_ENABLED` 是配置 Service 的全局 Gate，不能通过简单设为 `True` 来只开放 Provider；必须确保 Provider、Model、Prompt 写入口可独立控制，且后端 `ai_config.manage`、组织隔离、审计事务原子性继续作为强制边界。

候选交付顺序：
1. 写入 Gate 隔离方案与负向测试矩阵（Provider 开放时 Model / Prompt 仍不可写）。
2. Provider 新建、编辑、启用 / 停用。
3. 凭据替换 / 撤销及 Secret 不回显、不进入日志或审计的验证。
4. PostgreSQL 审计失败回滚、租户隔离、权限和重复操作验收。
5. 前后端联合验收；不执行真实 Provider 连通性测试。

准入条件：先冻结 Gate 设计、API 范围、权限矩阵、审计事件矩阵和验收标准，再由用户单独授权正式实施。当前不创建分支 / PR，不修改业务代码，不开放 Gate，不调用真实 Provider，不启用 AI Review，不部署。


详细结项与跨会话交接摘要见 [PR #29 首期结项与第二切片交接记录](AI配置中心-PR29首期结项与第二切片交接记录.md)。
