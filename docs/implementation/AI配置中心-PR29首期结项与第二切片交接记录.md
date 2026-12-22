# AI 配置中心 PR #29 首期结项与第二切片交接记录

- 日期：2026-12-22
- 仓库：`pengfei-site/GameTest-AI`
- 目标分支：`refactor/v2.0.0-architecture`
- 本次文档同步前分支 HEAD：`775bfa226528b74590832aa3fdcdbfa975ab1967`（PR #29 合并提交；本次同步前的实时 HEAD 需以提交父链为准）
- PR：[#29 AI Configuration: read-only management center](https://github.com/pengfei-site/GameTest-AI/pull/29)
- PR #29 Merge Commit：`775bfa226528b74590832aa3fdcdbfa975ab1967`

## 1. 首期已交付

- 组织权限上下文复用及 `ai_config.read` 访问控制。
- AI 配置概览。
- Provider / Model 只读列表。
- Prompt 模板列表、版本元数据及按需读取单版本详情。
- 配置审计只读列表、筛选和游标分页。
- Provider Secret 不明文展示；无配置写入按钮；无 Provider 连通性测试。

## 2. 验收证据

- PR #29 合并前 Backend CI、Frontend CI、Staging Compose Validation、Shell Script Line Endings 四项均成功。
- PR #29 合并后，目标主线提交 `775bfa226528b74590832aa3fdcdbfa975ab1967` 的 Backend CI、Frontend CI、Staging Compose Validation、Shell Script Line Endings 四项均成功。
- 用户已确认 E2E 环境下本地浏览器冒烟验收通过。
- 浏览器验收记录仅覆盖本次实际执行的冒烟路径；其他角色 / 组织组合的真实浏览器验证不据此推定通过。
- 本记录不把文档同步提交描述为经过 Backend / Frontend CI；本次文档提交未运行代码 CI。

## 3. 安全与未验证边界

- `AIConfigurationService.AUDIT_WRITES_ENABLED = False` 持续关闭。
- 未部署；未调用真实 Provider；未启用 AI Review。
- 未开放 Provider / Model / Prompt 配置写入。
- 未完成所有角色和组织组合的真实浏览器权限矩阵验收。

## 4. 第二切片只读准备结论

候选方向：**Provider 管理与凭据安全能力**。当前仍处于只读准备，不代表正式交付矩阵已冻结，也不构成代码实施授权。

正式实施前的首要准入项是资源级写入 Gate 隔离设计。当前 `AUDIT_WRITES_ENABLED` 是全局 Gate，不能简单启用后仅靠前端隐藏来隔离 Model / Prompt 写入。需要先设计后端独立控制策略，并建立负向测试，证明 Provider 写入口开放时 Model / Prompt 写入口仍然拒绝。

候选范围：
1. Gate 隔离方案及 Provider / Model / Prompt 写入负向矩阵。
2. Provider 新建、编辑、启用 / 停用。
3. 凭据替换 / 撤销及 Secret 不回显、不进入日志和审计的验证。
4. 审计事务原子性、组织隔离、权限和重复操作测试。
5. 前后端联合验收；不执行真实 Provider 连通性测试。

Model 和 Prompt 写操作暂不纳入该候选切片。第二切片必须先冻结 Gate 设计、权限矩阵、API 范围、审计事件矩阵和验收标准，再由用户单独授权正式实施。

## 5. 下一会话启动指令

在同一 Project 中继续 `pengfei-site/GameTest-AI`：
1. 重新读取 `refactor/v2.0.0-architecture` 最新 HEAD 和 GitHub Actions 状态。
2. 阅读本记录、`docs/architecture/AI配置中心总体设计与页面信息架构.md`、`docs/implementation/AI配置中心实施拆分与验收标准.md`、`docs/specifications/AI配置中心权限与安全设计.md`、`docs/specifications/AI配置审计数据模型与API契约.md`。
3. 只读设计资源级 Gate 隔离方案和负向验收矩阵。
4. 不创建分支、不改业务代码、不开放 Gate、不调用真实 Provider、不启用 AI Review、不部署、不合并，直至用户分别明确授权。


## 6. 第二切片设计冻结记录（2026-12-22）

用户已确认采用“全局审计总闸 + Provider / Model / Prompt 独立资源 Gate”作为正式技术设计基线。该确认冻结设计和验收矩阵，不构成代码实施或环境 Gate 开启授权。

### 6.1 Gate 定义

| Gate | 默认值 | 作用 |
|---|---:|---|
| `AUDIT_WRITES_ENABLED` | `False` | 全局总闸，关闭时全部配置写入拒绝 |
| `PROVIDER_WRITES_ENABLED` | `False` | Provider 管理和凭据写操作 |
| `MODEL_WRITES_ENABLED` | `False` | Model 管理写操作 |
| `PROMPT_WRITES_ENABLED` | `False` | Prompt 模板和版本写操作 |

有效写入条件为：全局总闸开启、对应资源 Gate 开启、当前组织 `ai_config.manage` 权限通过，并通过资源归属和业务校验。Service 层强制 Gate，API 层强制 RBAC。审计写入始终强制，必须与配置变更处于同一事务；审计失败回滚配置变更。

### 6.2 冻结的第二切片交付矩阵

- **纳入：** Provider 创建 / 编辑 / 启用 / 停用、凭据替换 / 撤销、审计原子性、组织隔离、RBAC、前端 Provider 管理交互和有效能力反馈。
- **排除：** Model / Prompt 写入、真实 Provider 请求 / 连通性测试、AI Review、部署、生产 Gate 开启、物理删除。
- **前端约束：** 不能只依据 `ai_config.manage` 展示写操作；必须依据后端计算的当前组织有效能力。组织切换或能力加载失败时采取拒绝展示 / 不可操作策略。
- **测试夹具：** 重构 `test_ai_configuration.py` 的 autouse Gate fixture，旧测试显式开启所需 Gate，负向测试隔离验证默认关闭和资源间互斥。

### 6.3 冻结的关键验收

1. 全局 Gate 关闭时所有资源写入拒绝。
2. 仅 Provider Gate 开启时 Provider 可写（仍需 manage 权限），Model / Prompt 继续拒绝。
3. Provider Gate 关闭时即使有 manage 权限也拒绝。
4. read-only 用户不能写；跨组织资源访问拒绝。
5. 审计失败导致 Provider 配置和凭据变更回滚。
6. Secret / 密文不进入 API 响应、审计、日志、异常或前端持久化。
7. no-op 不产生审计事件；Provider-only 开放不产生 Model / Prompt 写入和审计事件。
8. 前端按后端有效能力展示，组织切换和能力加载失败均安全降级。

### 6.4 后续启动边界

下一步进入正式实施前，先基于最新主线复核代码和测试基线，再按冻结矩阵实施。当前仍未授权代码修改、创建分支 / PR、合并、部署、真实 Provider 调用、AI Review 或开启任何环境 Gate。用户须另行明确授权代码实施；生产 Gate 开启必须单独授权。
