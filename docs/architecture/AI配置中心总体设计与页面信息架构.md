# AI 配置中心总体设计与页面信息架构

**文档状态：** 权限上下文、审计基础设施、PR #29～#32 管理切片已交付；PR #33～#37 自动化补测已合并；JA-05-B 数据库快照不可变保护自动化通过，JA-05-A 真实历史数据核查暂缓；JA-01 / JA-04 仍有真实浏览器未验证项  
**适用版本：** GameTest-AI V2.0  
**目标分支：** `refactor/v2.0.0-architecture`  
**专项归属：** 跨 G5 AI 平台与 G8 前端交互的独立专项；不等同于 PR-05，也不预设 G8 子阶段编号。

## 1. 目标与边界

AI 配置中心为组织管理员提供 Provider、Model、Prompt 模板及版本的统一管理入口，并提供配置变更审计。它是面向管理者的产品功能，不代表底层 AI 配置能力从零开始建设。

当前后端已具备部分底层能力：Provider Catalog / Config、Model Config、Prompt Template / Version、SecretStore 加密及相关管理 API。完整管理中心采用分切片增量建设：组织权限上下文、追加式审计模型 / 数据库保护 / 原子写入 / 查询 API、PR #29 前端只读管理页面，以及 PR #30 Provider、PR #31 Model、PR #32 Prompt 管理写操作均已交付。

本专项采用增量建设：
- 复用现有 G5 数据模型、Service、SecretStore、安全约束和任务配置快照。
- 补齐管理中心所需的权限读取、审计、Prompt 版本详情等缺口。
- 提供独立的前端管理入口和组织级管理体验。
- 不重建 Provider / Model / Prompt 的既有基础模型，不复制第二套配置体系。

## 2. 页面信息架构

采用独立一级导航“AI 配置中心”，在当前组织上下文内工作。

| 页面 | 主要内容 | 交互边界 |
|---|---|---|
| 配置概览 | Provider / Model / Prompt 数量、启用状态、凭据配置状态、最近变更 | 汇总只读；不展示 Secret |
| Provider 管理 | Provider 类型、名称、Base URL、启用状态、凭据配置状态 | 新建、编辑、启用/禁用、替换凭据、撤销凭据 |
| 模型管理 | 所属 Provider、模型编码、展示名称、参数/能力摘要、启用状态 | 新建、编辑、启用/禁用；Provider 必须属于当前组织 |
| Prompt 模板管理 | 模板编码、名称、业务类型、系统/组织来源、启用状态、当前版本 | 系统模板只读；组织模板可创建、编辑元数据和启停 |
| Prompt 版本管理 | 版本号、内容摘要、变更说明、创建人和时间 | 版本不可变；查看正文；新增版本 |
| 配置变更审计 | 操作者、操作、资源、时间、结果、变更字段 | 只读；支持筛选与游标分页 |

页面采用组织上下文作为租户边界。切换组织后必须重新加载权限和数据，不能复用上一个组织的权限状态或缓存结果。

## 3. 核心交互

### 3.1 Provider
- 凭据只允许输入或替换，不提供明文读取。
- 页面只显示“已配置 / 未配置 / 已撤销”等状态。
- 禁用 Provider 与撤销凭据均要求二次确认。
- 凭据撤销后阻止撤销完成后开始的新执行；已经发出的在途 HTTP 请求可能继续，页面和帮助文案不得承诺中断在途请求。

### 3.2 Model
- Model 必须绑定当前组织拥有的 Provider。
- 不允许跨组织 Provider 引用。
- 模型参数和能力信息只展示经 Schema 约束的字段，不把任意 JSON 当作安全可信的 UI 配置。

### 3.3 Prompt
- 系统级 Prompt 模板只读。
- 组织级 Prompt 模板可创建、修改名称 / 描述及启用 / 停用；不提供模板删除。
- Prompt Version 采用追加式不可变模型；编辑内容通过新增版本完成。
- 版本列表优先展示元数据，打开详情时再读取完整正文。
- 兼容现有版本列表接口；新增详情 API 不得改变历史任务已冻结的 Prompt Version。

### 3.4 审计
- 审计数据只读，不提供编辑或删除操作。
- 默认按当前组织隔离。
- 页面展示的快照字段遵循《AI 配置审计数据模型与 API 契约》的白名单，不能展示 Secret、密文或完整 Prompt 正文。

## 4. 权限驱动的页面行为

- `ai_config.read`：允许进入配置中心并读取配置、版本和审计信息。
- `ai_config.manage`：允许执行配置写操作。
- 前端根据当前组织权限隐藏无权菜单和操作按钮。
- 前端隐藏不是安全边界；所有后端写接口继续强制 `ai_config.manage`，读取接口继续强制 `ai_config.read`。
- 当前组织权限由 `GET /organizations/{org_id}/me/permissions` 提供；只返回当前用户在指定组织的有效权限。

## 5. 首期明确不做

- Provider 连通性测试或任何自动真实 Provider 请求。
- AI 用量统计、费用分析和预算控制。
- 模型自动发现、模型市场或自动同步。
- Prompt 在线调试、试运行、A/B 测试。
- 配置审批流、自定义角色编辑。
- Provider 自动故障切换。
- Provider、Model、Prompt Template 或 Prompt Version 的物理删除。
- Secret 明文回显、导出或审计留存。

## 6. 与任务执行的关系

配置中心维护的是当前可用配置；AI Task 创建时冻结的 Provider endpoint、Model 参数、Prompt Version 和 execution snapshot 仍是历史任务执行上下文的事实来源。之后修改或禁用当前配置，不得重写已创建任务的快照。

配置变更不能直接改写运行中的任务上下文。凭据撤销对新执行的阻断语义沿用既有 G5 约束。

## 7. 实施依赖

1. 管理中心基础框架与组织权限上下文。
2. 审计数据模型、事务边界、不可变约束和查询 API。
3. Provider 管理页面与写操作。
4. **已交付：** Model 管理页面与受 Gate 保护的创建、编辑、启用 / 停用（PR #31）。
5. **已交付：** Prompt 模板 / 版本管理页面与受 Gate 保护的写操作（PR #32）。
6. 联合验收、权限矩阵验证和任务快照回归。

Provider / Model / Prompt 写入功能必须在审计基础设施验收通过后开放，避免出现成功配置变更没有审计事件的窗口。

## 8. 关联文档

- [权限与安全设计](../specifications/AI配置中心权限与安全设计.md)
- [审计数据模型与 API 契约](../specifications/AI配置审计数据模型与API契约.md)
- [实施拆分与验收标准](../implementation/AI配置中心实施拆分与验收标准.md)
- [V2.0 实际建设总计划](../V2.0%20实际建设总计划与交付管理规范.md)


## 9. PR #29 首期交付状态（2026-12-22）

- PR：[#29 AI Configuration: read-only management center](https://github.com/pengfei-site/GameTest-AI/pull/29)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`775bfa226528b74590832aa3fdcdbfa975ab1967`。
- 交付：配置概览、Provider / Model 只读列表、Prompt 模板与版本元数据及按需详情、配置审计筛选与游标分页；复用 `ai_config.read` 和组织权限上下文。
- 安全边界：无配置写操作、无凭据明文展示、无 Provider 连通性测试；`AIConfigurationService.AUDIT_WRITES_ENABLED = False` 保持关闭。
- CI：合并前 Backend CI、Frontend CI、Staging Compose Validation、Shell Script Line Endings 四项均通过；合并后主线对应四项 CI 均通过。具体运行记录以 PR #29 和对应 GitHub Actions 为准。
- 本地验证：用户确认合并后 E2E 环境下前端浏览器冒烟验收通过。该结论仅覆盖实际执行的冒烟路径，不扩大为所有角色 / 组织组合的浏览器验收。
- 下一步：Provider 管理切片已由 PR #30 交付；下一阶段建议进入 Model 管理切片的只读实施准备，先核对 Provider 关联、组织隔离、能力 Gate、审计事件及前后端契约。未经单独授权，不开放 Gate、不调用真实 Provider、不启用 AI Review、不部署。


## 10. 配置写入 Gate 分层策略（2026-12-22）

配置写入采用全局审计总闸与资源级 Gate 分层控制，所有 Gate 默认关闭：

- `AUDIT_WRITES_ENABLED`：全局总闸，关闭时拒绝全部配置写操作。
- `PROVIDER_WRITES_ENABLED`：独立控制 Provider 管理和凭据操作。
- `MODEL_WRITES_ENABLED`：独立控制 Model 管理写操作。
- `PROMPT_WRITES_ENABLED`：独立控制 Prompt 模板和版本写操作。

有效写入必须同时满足全局总闸、对应资源 Gate、当前组织 `ai_config.manage` 权限及资源归属校验。Gate 在 Service 层强制，RBAC 在 API 层强制。审计始终强制执行，并与配置变更处于同一事务；审计失败必须回滚配置变更。

第二切片只纳入 Provider 创建、编辑、启用 / 停用及凭据替换 / 撤销。Model 和 Prompt 写操作继续关闭。前端必须使用后端计算的当前组织有效写入能力决定是否展示操作入口，不能仅依赖 `ai_config.manage`；组织切换后重新获取，能力加载失败时安全降级。

本设计冻结不代表代码实施或任何环境 Gate 开启已获授权。真实 Provider 请求、AI Review、部署和生产 Gate 开启均不在第二切片授权范围内，须分别另行确认。


## 11. PR #30 Provider 管理切片交付状态（2026-12-22）

- PR：[#30 AI Configuration: gated provider management](https://github.com/pengfei-site/GameTest-AI/pull/30)，已使用 Merge Commit 合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`28c35596ef400bdf539ce1a90ee87eeab749fbd9`。
- 已交付：Provider 创建、编辑、启用 / 停用、凭据替换 / 撤销；全局审计总闸与资源级 Gate；后端有效写入能力反馈；Provider 写入与审计事务一致；Base URL 显式清空语义及对应测试。
- 验收：PR #30 最终 CI 5/5 通过；合并后主线 Backend CI、Frontend CI、Staging Compose Validation、Shell Script Line Endings、PostgreSQL 16.16 E2E Role Isolation Drill 5/5 通过。
- 安全边界：`AUDIT_WRITES_ENABLED`、`PROVIDER_WRITES_ENABLED`、`MODEL_WRITES_ENABLED`、`PROMPT_WRITES_ENABLED` 默认均关闭；Model / Prompt 写操作未开放。未部署、未调用真实 Provider、未启用 AI Review。
- 下一阶段：建议先进行 Model 管理只读实施准备；本节不构成 Model 代码实施授权或任何环境 Gate 开启授权。


## 12. PR #31 Model 管理切片交付状态（2026-12-22）

- PR：[#31 AI Configuration: gated Model management](https://github.com/pengfei-site/GameTest-AI/pull/31)，已使用 Merge Commit 合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`e7e7f557c73b13b33296e41598d30f2b9bc52f3d`。
- 已交付：Model 创建、编辑、启用 / 停用；同一组织 + Provider + `model_code` 唯一约束；创建 / 重新启用时的 Provider 可用性校验；Provider 归属不可变；Model 专属 Gate 与当前组织有效写入能力；审计事件与配置变更同事务。
- 关键约束：Model 编码按 trim 后精确匹配，不额外转换大小写；不同 Provider 可使用相同编码；不提供 Model 删除；参数 / 能力 JSON 正文不进入审计快照。
- 验收：PR #31 最终 CI 5/5 通过；合并后主线 Merge Commit 的 7 项 Check Runs 全部 completed / success（Backend、Frontend、PostgreSQL 角色隔离、Staging Compose、Shell Script Line Endings、PowerShell 脚本解析检查等）。
- 安全边界：`AUDIT_WRITES_ENABLED`、`PROVIDER_WRITES_ENABLED`、`MODEL_WRITES_ENABLED`、`PROMPT_WRITES_ENABLED` 仍默认关闭；Gate 未因代码合并而开启。未部署、未调用真实 Provider、未启用 AI Review。
- 下一阶段：Prompt 管理切片只读实施准备；先核对模板 / 版本 API、系统与组织模板边界、不可变版本、审计字段、Prompt Gate / capability 和任务快照兼容，再形成文件级实施计划并单独取得实施授权。


## 13. PR #32 Prompt 管理切片交付状态（2026-12-22）

- PR：[PR #32 Prompt 管理切片](https://github.com/pengfei-site/GameTest-AI/pull/32) 已使用 Merge Commit 合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`5a2104d0577c03293e3ef13852f6836683e9ce35`；合并后主线 CI 5/5 均为 completed / success（Backend CI、Frontend CI、PostgreSQL 16.16 E2E Role Isolation Drill、Staging Compose Validation、Shell Script Line Endings）。
- 已交付：组织 Prompt 模板创建、名称 / 描述编辑（支持显式清空描述）、启用 / 停用；Prompt Version 仅追加、版本元数据列表和按需详情；前端按当前组织 Prompt capability 展示写入口，能力加载失败时 fail-closed；系统模板只读。
- 后端补齐需求分析任务 Prompt 查询的 `business_type == "requirement_analysis"` 限定；Prompt 审计快照加入 description 白名单字段，审计失败回滚模板 / 版本变更；PostgreSQL 原生 UPDATE / DELETE 测试验证 Prompt Version 不可变。
- 安全边界：写入仍须同时满足 `AUDIT_WRITES_ENABLED AND PROMPT_WRITES_ENABLED AND ai_config.manage`；全局审计 Gate 和 Prompt Gate 默认关闭。未修改系统 Prompt、未删除模板或版本；未调用真实 Provider、未启用 AI Review、未部署。
- 已知测试边界：需求分析任务错误 business_type 的专门负向拒绝断言仍可作为后续补强项；当前过滤条件已实现且 PR CI 通过，不将该补强项描述为已覆盖。
- 下一步：AI 配置中心 Provider / Model / Prompt 管理已完成；后续转入独立联合验收与真实浏览器权限 / 组织矩阵规划，须先只读盘点并单独冻结范围。不得据此开启任何 Gate 或部署。
- 交接记录：[PR #32 Prompt 管理切片结项与后续切片交接记录](../implementation/AI配置中心-PR32%20Prompt管理切片结项与后续切片交接记录.md)。


## 14. PR #33 JA-05 历史任务兼容补测与结项状态（2026-12-22）

- PR：[PR #33 — test(JA-05): verify prompt immutability and task snapshots](https://github.com/pengfei-site/GameTest-AI/pull/33)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`0513858966ffa2d6e355b99361aeec7420c4ad75`；合并后主线 HEAD 与该提交一致，主线 CI 6/6 Check Runs 均为 `completed / success`。
- 已补测：PostgreSQL 原生 SQL UPDATE / DELETE 拒绝修改 Prompt Version；历史任务 T1 在当前 Provider / Model 配置变化及追加 Prompt v2 后仍保留旧 execution snapshot；Capturing Fake Adapter 验证任务执行路径实际使用旧快照中的 endpoint、model_code、parameters 和 Prompt 内容；Worker 状态流转后快照仍保持不变。
- 测试边界：Fake Adapter 不访问网络、不调用真实 Provider。上述测试证明被测应用 / Worker 执行路径保持快照，不证明 `AITask.execution_snapshot` 已有数据库层 UPDATE / ACL 不可变保护。
- **JA-05 结论：自动化补测通过，整体部分通过。** 真实历史业务数据核查未执行；execution_snapshot 数据库层直接修改保护尚未确认。后续需在单独只读授权下核对真实 Prompt / Version 与历史任务快照引用、版本号、正文长度 / SHA256 和创建时间，不得修改历史数据。
- JA-01～JA-04 仍按联合验收第一轮记录为部分通过；真实浏览器权限角色 / 组织矩阵未因 CI 成功而视为通过。不得将 PR CI 通过推断为 JA-01～JA-05 整体通过。
- 安全边界：未部署、未调用真实 Provider、未启用 AI Review、未开启任何配置写入 Gate、未访问或修改真实历史数据库。
- 详细结项与证据边界见 [AI 配置中心 JA-05 历史任务兼容联合验收结项记录](../implementation/AI配置中心-JA05联合验收结项记录.md)。


## 15. PR #34 JA-01 RBAC 权限矩阵补测与结项状态（2026-12-23）

- PR：[PR #34 — test(JA-01): complete AI configuration RBAC matrix](https://github.com/pengfei-site/GameTest-AI/pull/34)，已合并至 `refactor/v2.0.0-architecture`；Merge Commit：`719607309bf71e86dd5ce5ba8dd791dc5ab2ecb0`。
- 自动化补测覆盖系统角色 Owner、Admin、Test Lead、Tester、Viewer 对 Provider、Model、Prompt、Audit 读取及 Provider / Model / Prompt 创建 API 的权限矩阵；前三种管理角色按预期允许，Tester / Viewer 按预期拒绝。
- 另验证暂停 Membership 后，组织权限上下文、直接 Provider 读取和 Provider 创建请求均按预期返回 404，避免暴露成员状态差异。
- PR #34 合并后主线 CI 4/4 全部 `completed / success`：Backend CI、Staging Compose Validation、Shell Script Line Endings，以及对应脚本解析 / Compose 检查项。具体运行记录以 PR #34 Merge Commit 对应 GitHub Actions 为准。
- **JA-01 结论：后端自动化权限矩阵通过；真实浏览器角色矩阵未验证；整体部分通过。** 自动化测试不替代真实浏览器中 Owner / Admin / Test Lead / Tester / Viewer 的菜单、按钮、页面访问与组织上下文体验验收。
- 测试使用隔离测试数据和测试凭据，不调用真实 Provider；本次未部署、未启用 AI Review、未开启任何配置写入 Gate。
- 后续真实浏览器角色矩阵需另行安排并取得相应环境 / 账号授权；不得将主线 CI 成功推断为真实浏览器验收通过。

## 16. PR #35 JA-02 组织隔离自动化补测与结项状态（2026-12-23）

- PR：[PR #35 — test(JA-02): complete organization isolation coverage](https://github.com/pengfei-site/GameTest-AI/pull/35)，已合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`10374dd96c79ed2b74bcc06b9ea5735269af3490`。合并后主线 HEAD 已核实与该 Merge Commit 一致。
- 自动化补测：后端在两个组织均授予测试用户 Owner 权限的前提下，验证 Prompt Template 以及 Prompt Version 列表、元数据和详情的跨组织 API 资源 ID 访问均返回 404，确保断言验证的是租户隔离而非权限不足。
- 前端组织切换专项：验证组织 A→B 后按组织重新加载数据和 capability；A 组织迟到的 capability 响应不能覆盖 B；Provider 编辑表单、Prompt Version 详情不残留；审计分页游标重置。
- PR CI 4/4 全部 `completed / success`；合并后主线 CI 4/4 全部 `completed / success`：Backend CI（run `51116094250`）、Frontend CI（`51116094247`）、Staging Compose Validation（`51116094505`）、Shell Script Line Endings（`51116094605`）。
- **JA-02 结论：后端组织隔离与前端组织切换专项自动化通过；真实浏览器 A/B 组织切换未验证；整体部分通过。** 自动化测试不替代真实浏览器登录、切换组织、页面数据和操作状态验收。
- 安全边界：本次仅补充自动化测试并合并；未部署、未调用真实 Provider、未启用 AI Review、未开启任何配置写入 Gate、未访问真实业务数据库。本次文档同步为 docs-only，不表示文档提交另行运行代码 CI。
- 详细证据与限制见 [AI 配置中心 JA-02 组织隔离联合验收结项记录](../implementation/AI配置中心-JA02组织隔离联合验收结项记录.md)。


## 17. PR #36 JA-03 Gate 与审计自动化补测结项（2026-12-23）

- PR：[#36 — test(JA-03): complete Gate and audit failure matrix](https://github.com/pengfei-site/GameTest-AI/pull/36)，已使用 Merge Commit 合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`1774967d605d42a682fc9905bda901287e49388b`；合并后已核实主线 HEAD 与该 Merge Commit 一致。
- 自动化补测范围：四个 Gate 的独立组合与 API 层拦截；Capability 状态与 Gate 有效状态一致；被阻断写操作返回 503 且配置 / 审计状态不变；Model 创建、Prompt Template 创建 / 更新、Prompt Version 追加在 PostgreSQL 原生审计 INSERT trigger 拒绝时回滚；Owner / Admin / Test Lead 与 Tester / Viewer 的 Prompt 更新及版本追加权限矩阵。
- PR #36 修改仅涉及自动化测试和 PostgreSQL E2E workflow 触发路径；未修改生产业务逻辑、ORM 或 Migration。
- 合并后主线 CI 4/4 全部 `completed / success`：Backend CI（run `51124533018`）、PostgreSQL 16.16 E2E Role Isolation Drill（`51124532686`）、Staging Compose Validation（`51124532706`）、Shell Script Line Endings（`51124532721`）。Backend CI 包含 314 passed、3 skipped；专用 PostgreSQL E2E workflow 成功。
- **JA-03 结论：自动化验收通过。** 四个 Gate 独立性、Prompt API RBAC、Model / Prompt PostgreSQL 原生审计失败回滚及既有审计隔离 / 脱敏 / append-only 回归均有自动化证据。真实浏览器操作和真实生产环境 Gate 行为未验证，因此联合验收不宣称真实环境通过。
- 安全边界：四个写入 Gate 仍保持默认关闭；未调用真实 Provider、未启用 AI Review、未部署、未访问或修改真实业务数据库。本节文档同步为 docs-only，不表示该文档提交另行运行代码 CI。
- 详细证据与限制见 [AI 配置中心 JA-03 Gate 与审计联合验收结项记录](../implementation/AI配置中心-JA03-Gate与审计联合验收结项记录.md)。

## 18. JA-04 前端真实浏览器验收结项（2026-12-23）

- 验收方式：用户在本地 E2E 浏览器中逐项执行并报告结果；本记录不保存账号凭据或敏感截图。验收前本地 HEAD 与 `origin/refactor/v2.0.0-architecture` 均为 `1036b42971ed08ba950a331e85107fd18d85c88f`；Node.js `v26.13.1`，API readiness 返回 HTTP 200 且 database 为 ok，前端返回 HTTP 200；Docker API 与 PostgreSQL 容器 healthy，Worker 容器运行。项目 Compose 文件为 `docker-compose.local-e2e.yml`，默认 `docker compose ps` 因未指定文件而提示找不到配置，不代表容器异常。
- **真实浏览器通过：**
  - JA-04-01 无权限角色：导航隐藏，直接进入配置中心未暴露配置数据。
  - JA-04-02 只读角色：可进入并查看 Provider、Model、Prompt Template / Version 与配置审计；无写入入口；系统 Prompt 只读。
  - JA-04-03 可管理角色（四个写入 Gate 保持关闭）：权限识别和 Capability 状态符合当前 Gate；写入入口保持关闭，没有通过管理权限绕过 Gate。
  - JA-04-05 组织 A→B→A：Provider、Model、Prompt、Audit 数据及 Capability 随组织切换；未残留 Provider 编辑表单、Prompt 选中资源 / 版本详情；审计分页状态重置；切回 A 后数据恢复。
  - 系统 Prompt 只读专项：不能编辑、启停或追加版本。
- JA-04-04 Capability 加载失败 / 刷新期间的故障场景由用户决定暂缓，本轮未执行，状态为**未验证**，不计入通过项。
- **JA-04 结论：部分通过。** 已执行的真实浏览器场景全部通过；JA-04-04 仍暂缓。JA-04-03 仅验证 Gate 关闭时的安全降级行为，不代表已验证开启 Gate 后的真实写入流程。
- 安全边界：本轮未开启任何配置写入 Gate、未修改配置、未调用真实 Provider、未创建 AI 任务、未部署、未启用 AI Review。记录依据为用户报告的实际观察；未留存登录凭据。
- 详细记录见 [JA-04 前端浏览器联合验收结项记录](../implementation/AI配置中心-JA04前端浏览器联合验收结项记录.md)。


## 19. PR #37 JA-05-B 任务执行快照数据库不可变保护结项（2026-12-23）

- PR：[PR #37 — test(JA-05): enforce immutable AI task execution snapshots](https://github.com/pengfei-site/GameTest-AI/pull/37)，已使用 Merge Commit 合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`59ee88d9e59087ccdda587c893da2d41941ed0ab`；合并后主线 HEAD 已核实与该提交一致；合并后主线 CI 4/4 全部 `completed / success`：Backend CI、PostgreSQL 16.16 E2E Role Isolation Drill、Staging Compose Validation、Shell Script Line Endings。
- 已交付 Migration `0023_ai_task_execution_snapshot_immutable`：数据库 Trigger 仅阻止 `ai_tasks.execution_snapshot` 被更新为不同值；INSERT 初始化快照允许，相同值 no-op 更新允许，Worker 对状态 / 进度 / 时间 / 错误等其他字段的正常更新不受影响。
- PostgreSQL 自动化覆盖 ORM / Core 更新拒绝、SQLSTATE `55000`、no-op、Worker 其他字段更新和事务回滚；E2E SQL 验证 Runtime 与表 Owner 的普通 UPDATE 均受 Trigger 阻止；Runtime 不具备表 Owner / Superuser 身份或 DDL 管理权限。
- **安全边界：** Trigger 不是对具备 DDL 管理权限的数据库 Owner / Superuser 的绝对防绕过保证；必须继续严格控制迁移身份与运行时身份。未修改历史任务数据。
- **JA-05 状态更新：** JA-05-B 自动化数据库层保护通过；JA-05-A 真实历史数据只读核查仍暂缓，原因是本地 E2E 数据库只读账号 / 权限边界尚未单独验收。JA-05 整体仍为部分通过。
- 本次合并后主线 CI 通过不代表本次 docs-only 同步另行运行代码 CI。未部署、未调用真实 Provider、未启用 AI Review、未开启配置写入 Gate。
- 详细记录见 [JA-05-B 数据库快照不可变保护结项记录](../implementation/AI配置中心-JA05-B-数据库快照不可变保护结项记录.md)。


## 20. PR #38 本地 E2E Migration URL fail-closed 修复结项（2026-12-23）

- PR：[#38 — fix(local-e2e): require explicit migration database URL](https://github.com/pengfei-site/GameTest-AI/pull/38)，已使用 Merge Commit 合并至 `refactor/v2.0.0-architecture`。
- Merge Commit：`39e5d2c1c91a0f9b0dd99689f1a6b2ad2371028c`。
- 修复内容：`docker-compose.local-e2e.yml` 的 Migration 服务不再回退到带有 `unset` 占位密码的连接串；缺少 `APP_MIGRATION_DATABASE_URL` 时 Compose 配置解析直接失败，并提示必须提供 URL-encoded Migrator 连接 URL。
- 环境说明：`scripts/switch-environment.ps1` 在切换到 E2E 环境时，会从本地 Migrator 凭据生成 `APP_MIGRATION_DATABASE_URL`。直接调用 Compose Migration 命令时，必须显式传入使用 Migrator login 的 `postgresql+asyncpg` URL；不得使用 Runtime login。未修改 switch script。
- CI：合并后主线 CI 2/2 全部 `completed / success`。PostgreSQL 16.16 E2E Role Isolation Drill run `51282341295`（run #842）两个 Job 均成功，包含 Compose 缺失 URL 负向断言、Migrator URL 正向接线断言、角色隔离正向演练及回滚；Shell Script Line Endings run `51282341220`（run #3187）成功。
- 主线核对：远程 `refactor/v2.0.0-architecture` 与 Merge Commit `39e5d2c1c91a0f9b0dd99689f1a6b2ad2371028c` 完全一致（compare: identical）。
- **本地状态边界：** 本次没有在用户本地执行 Migration，也没有查询或修改本地 PostgreSQL 数据库、命名卷或角色权限。此前用户本地 E2E 数据库的 Alembic revision 为 `0011_ai_model_provider_code_unique`；该状态不会因 PR 合并或 CI 成功而自动推进。下一次本地迁移前，应先确保通过环境切换脚本或显式 Compose 环境变量提供正确的 Migrator URL。
- **安全边界：** 未部署、未调用真实 Provider、未开启任何 AI 配置写入 Gate、未启用 AI Review。PR #38 的主线 CI 通过不代表本次 docs-only 提交另行运行代码 CI。
- PR #38 详细交接见 [本地 E2E Migration URL fail-closed 修复结项记录](../implementation/AI配置中心-PR38本地E2E迁移连接串Fail-Closed修复结项记录.md)。
