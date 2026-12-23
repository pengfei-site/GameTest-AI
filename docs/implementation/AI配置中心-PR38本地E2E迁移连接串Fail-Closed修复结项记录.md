# PR #38 本地 E2E Migration URL fail-closed 修复结项记录

**日期：** 2026-12-23  
**状态：** 已合并，合并后主线 CI 通过  
**目标分支：** `refactor/v2.0.0-architecture`

## 1. 背景与问题

本地 E2E Compose 的 Migration 服务曾为 `APP_MIGRATION_DATABASE_URL` 提供带有 `unset` 占位密码的默认连接 URL。直接执行 Compose 配置解析而没有设置该变量时，Compose 仍可能生成一个形式上可用、但无法正确认证的 Migration 数据库 URL。这会把配置接线缺失推迟到迁移运行阶段才暴露，且容易混淆 Migration login 与 Runtime login 的职责边界。

只读排查还确认，`scripts/switch-environment.ps1` 在切换到 E2E 环境时，已经会读取本地 Migrator 用户名 / 密码并生成 URL-encoded 的 `APP_MIGRATION_DATABASE_URL`。因此无需修改该脚本；问题在于 Compose fallback 允许绕过显式接线检查。

## 2. PR 与变更

- PR：[PR #38 — fix(local-e2e): require explicit migration database URL](https://github.com/pengfei-site/GameTest-AI/pull/38)
- Merge Commit：`39e5d2c1c91a0f9b0dd99689f1a6b2ad2371028c`
- 最终 PR head：`95700b7100cc9c9b1d1f1a71fe1cad40743d3b63`
- 修改文件：
  1. `docker-compose.local-e2e.yml`
  2. `.env.local-e2e.example`
  3. `.github/workflows/postgres-e2e-role-isolation.yml`

### 2.1 Compose fail-closed

Migration 服务的 `DATABASE_URL` 现在要求显式提供 `APP_MIGRATION_DATABASE_URL`。变量缺失时，Compose 配置解析失败并给出明确提示，不再回退到 `migrator:unset@` 占位 URL。

### 2.2 环境配置说明

`.env.local-e2e.example` 说明：
- 使用 `scripts/switch-environment.ps1` 切换到 E2E 时，脚本会从 Migrator 凭据生成 `APP_MIGRATION_DATABASE_URL`。
- 若直接调用 Compose Migration 命令，必须显式传入 URL-encoded 的 `postgresql+asyncpg` 连接 URL。
- URL 必须使用专用 Migrator login，不得使用 Runtime login。

### 2.3 CI 契约检查

PostgreSQL E2E workflow 的 Compose 验证新增：
- 未设置 `APP_MIGRATION_DATABASE_URL` 时，配置解析必须失败，并检查错误提示包含必填变量说明。
- 使用仅供 CI 的 synthetic Migrator URL 时，检查 `migrate.environment.DATABASE_URL` 精确接收到该值。
- 正向和负向配置检查均显式启用 `migration` profile。
- 继续检查 Compose 服务 / profile 契约，并确保文件不再包含 `migrator:unset@`。

## 3. 合并后 CI 与主线核对

PR #38 合并后，远程主线 `refactor/v2.0.0-architecture` 与 Merge Commit `39e5d2c1c91a0f9b0dd99689f1a6b2ad2371028c` 的 compare 结果为 `identical`。

| Workflow | Run ID | Run number | 结果 |
|---|---:|---:|---|
| PostgreSQL 16.16 E2E Role Isolation Drill | `51282341295` | #842 | completed / success |
| Shell Script Line Endings | `51282341220` | #3187 | completed / success |

PostgreSQL workflow 的两个 Job 均成功：
- `role-isolation-forward-and-rollback`
- `powershell-restore-script-parse`

角色隔离 Job 中的 Compose 正负向 URL 检查、PostgreSQL 角色隔离演练、Migration smoke、Runtime 权限验证、审计 append-only / 任务快照保护验证及回滚安全基线断言均完成成功。

## 4. 本地数据库状态：没有因合并而改变

本次修复只变更 Compose 配置、环境示例和 CI workflow：
- 没有在用户本地执行 Alembic Migration。
- 没有连接、查询或修改本地 PostgreSQL 数据库。
- 没有修改命名 volume、数据库角色或权限。
- 没有执行 runtime ACL 或数据库初始化脚本。

此前用户查询的本地 E2E 数据库 revision 为 `0011_ai_model_provider_code_unique`。PR 合并和 GitHub Actions 成功不会自动推进用户本地数据库版本；只有用户实际运行 Migration 后，才能重新查询确认最新 revision。

下一次执行本地 Migration 前，应先通过 `scripts/switch-environment.ps1` 正确切换 E2E 环境，或在直接调用 Compose 时显式设置 `APP_MIGRATION_DATABASE_URL`。不得用 Runtime login 代替 Migrator login。若环境变量缺失，修复后的 Compose 应在配置解析阶段直接失败，这是预期的安全行为。

## 5. 未执行事项与授权边界

本切片未执行：
- 本地 / Staging / 生产数据库 Migration、DDL、DML 或 ACL 变更；
- 数据库角色、密码、volume 修改；
- 真实 Provider 请求或连通性测试；
- 任何 AI 配置写入 Gate 开启；
- AI Review；
- 部署或发布。

## 6. 结项结论

PR #38 已合并，合并后主线 CI 2/2 成功，远程主线 HEAD 与 Merge Commit 一致。Migration URL 缺失现在会 fail closed，环境切换脚本原有的 Migrator URL 生成路径保留。

**代码修复与 CI 验收结项；用户本地数据库 Migration 尚未执行，数据库 revision 不应被视为已更新。** 本文档提交为 docs-only，不另行宣称代码 CI 通过。
