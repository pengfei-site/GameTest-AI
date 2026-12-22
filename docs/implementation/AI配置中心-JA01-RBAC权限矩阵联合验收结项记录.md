# AI 配置中心 JA-01 RBAC 权限矩阵联合验收结项记录

**验收项：** JA-01 RBAC 权限矩阵  
**记录日期：** 2026-12-23  
**代码基线：** PR #34 Merge Commit `719607309bf71e86dd5ce5ba8dd791dc5ab2ecb0`  
**目标分支：** `refactor/v2.0.0-architecture`

## 1. 验收结论

**后端自动化权限矩阵通过；真实浏览器五角色矩阵因尚未创建对应测试角色而暂缓、未验证；JA-01 整体部分通过。**

PR #34 补齐了系统角色在 AI 配置 API 上的读取 / 创建授权矩阵，以及 Membership 暂停后的权限上下文和直接 API 拒绝验证。自动化结果不能替代真实浏览器逐角色验收。

## 2. 自动化验收矩阵

| 角色 / 状态 | Provider / Model / Prompt / Audit 读取 | Provider / Model / Prompt 创建 |
|---|---|---|
| Owner | 允许（200） | 允许（201） |
| Admin | 允许（200） | 允许（201） |
| Test Lead | 允许（200） | 允许（201） |
| Tester | 拒绝（404） | 拒绝（404） |
| Viewer | 拒绝（404） | 拒绝（404） |
| Membership 暂停 | 权限上下文及 Provider GET 拒绝（404） | Provider POST 拒绝（404） |

测试使用隔离的测试用户 / 组织、系统角色 Membership 和测试凭据；Provider Base URL 使用不可解析的测试域名，不发起真实 Provider 请求。

## 3. CI 证据

- PR #34 最终 CI 5/5 全部通过。
- 合并后主线 CI 4/4 全部 `completed / success`，包括 Backend CI、Staging Compose Validation、Shell Script Line Endings，以及相关 Compose / 脚本解析检查。
- 证据基线为 PR #34 Merge Commit `719607309bf71e86dd5ce5ba8dd791dc5ab2ecb0`；具体运行记录可从 [PR #34](https://github.com/pengfei-site/GameTest-AI/pull/34) 及其 Checks 页面追溯。
- CI 通过仅证明自动化流水线覆盖范围内的结果，不代表真实浏览器验收通过。

## 4. 未验证项

| 子项 | 状态 | 后续要求 |
|---|---|---|
| 真实浏览器 Owner 角色体验 | 未验证 | 登录并核对导航、读取和管理入口 |
| 真实浏览器 Admin 角色体验 | 未验证 | 登录并核对导航、读取和管理入口 |
| 真实浏览器 Test Lead 角色体验 | 未验证 | 登录并核对导航、读取和管理入口 |
| 真实浏览器 Tester 角色体验 | 未验证 | 登录并确认菜单隐藏、直接访问拒绝 |
| 真实浏览器 Viewer 角色体验 | 未验证 | 登录并确认菜单隐藏、直接访问拒绝 |
| 真实浏览器 Membership 暂停场景 | 未验证（暂缓） | 尚未创建对应测试角色 / 场景账号；后续需验证会话中的组织权限上下文与页面访问行为 |

## 5. 安全与范围边界

- 本次 PR 仅补充自动化测试，不修改业务逻辑、Migration 或数据库结构。
- 未调用真实 Provider，未启用 AI Review，未部署。
- 未开启 `AUDIT_WRITES_ENABLED`、`PROVIDER_WRITES_ENABLED`、`MODEL_WRITES_ENABLED` 或 `PROMPT_WRITES_ENABLED`。
- 真实浏览器验收、运行环境操作及任何 Gate 开启均不包含在本次授权内，须另行确认。

## 6. 后续联合验收状态

JA-01 的自动化 API 权限矩阵已通过，真实浏览器角色矩阵仍未验证；暂缓原因是尚未创建对应测试角色，本轮不创建角色或调整权限配置。JA-02～JA-05 维持各自验收记录中的状态；本记录不改变组织切换、真实历史数据或其他浏览器验收的证据边界。
