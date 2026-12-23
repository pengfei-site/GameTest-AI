# PR #40 本地 E2E Migration URL fail-closed 恢复与验收结项记录

**日期：** 2026-12-23  
**状态：** 已合并；GitHub CI 通过；本机 Compose 正负向配置验收通过  
**目标分支：** `refactor/v2.0.0-architecture`

## 1. 背景与变更沿革

本记录承接 [PR #38 本地 E2E Migration URL fail-closed 修复结项记录](AI配置中心-PR38本地E2E迁移连接串Fail-Closed修复结项记录.md)。

相关变更沿革：

| PR | 变更 | 最终状态 |
|---|---|---|
| [PR #38](https://github.com/pengfei-site/GameTest-AI/pull/38) | 要求显式提供 Migration URL，移除不安全的 `unset` fallback | 曾合并 |
| [PR #39](https://github.com/pengfei-site/GameTest-AI/pull/39) | 撤销 PR #38 的三个文件修改 | 已合并 |
| [PR #40](https://github.com/pengfei-site/GameTest-AI/pull/40) | 恢复 PR #38 的 Migration URL fail-closed 修复 | 已合并，当前最终有效版本 |

PR #40 恢复了 PR #38 的核心安全约束，避免 Migration 服务在缺少明确连接 URL 时使用占位凭据继续配置。

## 2. PR #40 交付信息

- PR：[PR #40 — restore(local-e2e): reapply PR #38 migration URL safeguards](https://github.com/pengfei-site/GameTest-AI/pull/40)
- 目标分支：`refactor/v2.0.0-architecture`
- Head SHA：`e6d20dc9f6577b5a0bb3eb845202b7fea98f8fba`
- Merge Commit：`e69bbd6a68b89b782cb242f37da20d2ac4cae458`
- 修改文件：3 个
  - `docker-compose.local-e2e.yml`
  - `.env.local-e2e.example`
  - `.github/workflows/postgres-e2e-role-isolation.yml`

### 2.1 Compose fail-closed

Migration 服务的 `DATABASE_URL` 要求显式提供 `APP_MIGRATION_DATABASE_URL`。

变量缺失时，Compose 配置解析应失败，并提示设置 URL-encoded Migrator connection URL，不再使用 `unset` 占位连接 URL。

### 2.2 环境配置约定

- E2E 环境切换脚本从本地 Migrator 凭据生成 `APP_MIGRATION_DATABASE_URL`。
- 直接调用 Compose Migration 命令时，必须显式提供 URL-encoded 的 `postgresql+asyncpg` 连接 URL。
- Migration 必须使用专用 Migrator login，不得使用 Runtime login。
- `APP_MIGRATION_DATABASE_URL` 不要求写入 `.env.local-e2e`；由环境切换脚本在执行期间派生并管理。

### 2.3 CI 验证

PR #40 合并前，GitHub CI 4/4 成功：

- `role-isolation-forward-and-rollback`
- `powershell-restore-script-parse`
- `Enforce LF for POSIX shell scripts`（两项检查）

## 3. 合并后主线状态

PR #40 已合并至 `refactor/v2.0.0-architecture`。

合并后核对结果：

- 远端分支 HEAD：`e69bbd6a68b89b782cb242f37da20d2ac4cae458`
- 本机 HEAD：`e69bbd6a68b89b782cb242f37da20d2ac4cae458`
- 本机工作区：干净
- 本地与远端：完全同步

## 4. 本机 Compose 配置验收

本机验收仅针对 Compose 配置解析，不启动容器、不连接数据库、不执行 Migration。

### 4.1 负向验收：缺少 Migration URL

**操作：** 临时移除当前 PowerShell 进程中的 `APP_MIGRATION_DATABASE_URL`，执行带 `migration` profile 的 Compose 配置解析。

**观察结果：**

Compose 报错：

`required variable APP_MIGRATION_DATABASE_URL is missing a value`

并提示：

`Set APP_MIGRATION_DATABASE_URL to the URL-encoded Migrator connection URL`

**结论：通过。** 缺少 Migration URL 时，Compose 正确拒绝配置。

### 4.2 正向验收：合成 Migrator URL

**操作：** 在当前 PowerShell 进程中临时设置合成 Migrator URL，执行 Compose JSON 配置解析，并检查 `services.migrate.environment.DATABASE_URL`。

**观察结果：**

用户确认输出：

`PASS：合成 Migrator URL 已准确传递给 migrate.DATABASE_URL。`

**结论：通过。** Compose 将显式提供的 URL 准确传递给 Migration 服务。

测试使用合成凭据，不使用真实数据库密码；检查结束后恢复原有 PowerShell 环境变量状态。

## 5. 安全边界与未执行事项

本轮本机验收没有执行：

- 启动或重建任何 Docker 容器；
- 连接本地 PostgreSQL；
- 执行 Alembic Migration、DDL 或 DML；
- 修改数据库角色、密码、ACL 或 volume；
- 执行完整环境切换脚本；
- 调用真实 AI Provider；
- 开启 AI 配置写入 Gate；
- AI Review 或部署操作。

### 尚未验证

- 真实数据库账号权限及历史任务只读验收仍暂缓，后续单独安排。
- 本机真实 Migration 执行结果不属于本次验收范围。
- 本次正向验收使用合成 URL，不代表真实 Migrator 登录认证已通过。

## 6. 结项结论

PR #40 已恢复 Migration URL 显式注入与 fail-closed 约束。

GitHub CI 4/4 通过；本机 Compose 负向与正向配置验收均通过；本机与远端主线完全同步。

**本切片的代码修复、CI 和 Compose 配置契约验收结项。**

本结项不代表真实数据库 Migration、真实数据库账号权限或生产环境验收通过。
