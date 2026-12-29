# PostgreSQL E2E scripts

本目录存放 PostgreSQL E2E 角色隔离、备份恢复与运行态检查所需的可执行 SQL、PowerShell 和 Shell 脚本。

## 权威实施与验收记录

本目录相关的实施背景、身份与权限设计、迁移过程、实际执行证据、CI / 本地验收结果、阶段结论及未完成事项，统一维护在：

- [E2E PostgreSQL Role Isolation 实施记录](../../../../docs/implementation/E2E-PostgreSQL-Role-Isolation实施记录.md)

**文档职责约定：**

- 本 README 只维护脚本目录说明、脚本用途、执行入口、必要前置条件和安全约束。
- 实际执行过程、终端输出摘要、验收证据、PASS / FAIL 结论及历史阶段记录，只写入上述 `docs/implementation/` 权威实施记录。
- 不在本 README 复制验收结果或维护第二份实施时间线，避免两处记录不一致。

## 执行前通用约束

- 执行任何写操作前，先阅读权威实施记录中的最新状态、安全边界、前置条件和执行顺序。
- 不要按历史记录中的旧命令或旧阶段提示，重复执行已经完成的角色、所有权或 ACL 迁移。
- 不要提交本地备份、ACL Manifest、环境变量文件、密码、密钥或包含项目数据的验收产物。
- 不得删除 PostgreSQL 数据卷；不得使用 `docker compose down -v` 或 `docker volume prune`。
- 脚本不会替操作者推断授权。执行数据库写操作、服务启停或恢复操作前，必须确认对应阶段的授权和安全 Gate。

## JA-01 本地 E2E 测试账号

`create_ja01_test_accounts.py` 与 `run_create_ja01_test_accounts.ps1` 用于在已批准的 `gametest_ai_e2e` 数据库中，为既有 `GameTest AI` 组织创建四个 JA-01 测试用户及 Membership。它们不创建组织、角色、权限、会话或业务数据，也不调用注册 API。

### 固定数据范围

| 邮箱 | 显示名称 | 已有系统角色 |
|---|---|---|
| `ja01.admin@gametest-ai.example.com` | JA01 Admin | `admin` |
| `ja01.testlead@gametest-ai.example.com` | JA01 Test Lead | `test_lead` |
| `ja01.tester@gametest-ai.example.com` | JA01 Tester | `tester` |
| `ja01.viewer@gametest-ai.example.com` | JA01 Viewer | `viewer` |

- 目标组织固定为 `GameTest AI`，ID `8e7fe89e-3b79-4f13-afff-e8162c151da1`。
- 四个用户和 Membership 均为 `active`；`email_verified_at` 保持 `NULL`，因为 `.example.com` 是测试保留域名，不代表可收信或已完成邮箱验证。
- 创建前必须显式提供已确认的现有 Owner 用户 UUID（`JA01_EXPECTED_OWNER_USER_ID`）；脚本同时核对组织唯一 Owner Membership、Owner 用户状态、Owner 角色和该 UUID，不能仅凭“组织只有一个 Owner”推断身份。
- 每个账号生成独立随机初始密码，数据库仅保存 Argon2id 哈希。
- 初始密码只写入 `artifacts/postgres-e2e/credentials/` 下的本机文件。包装脚本为本次运行创建独立目录，移除继承 ACL，仅授予当前 Windows 用户和 SYSTEM 完全控制。该目录已被 `.gitignore` 忽略；仍不得上传、提交或粘贴文件内容。

### 强制执行前提

1. 阅读权威实施记录，确认当前本地 E2E 状态允许本次写入。
2. 使用本次执行前刚生成的 `create_verified_backup.ps1 -ConfirmQuiesced` 备份；必须同时提供该备份的 `.dump`、`.sha256.txt`、`.acl.json` 和 `.acl.sha256.txt` 文件。包装脚本会校验两份 SHA256，并拒绝使用备份目录中较旧的归档。不能用历史备份替代。
3. 按环境切换脚本的既定方式停止 API / Worker，并停止其他手动或外部写入方。此包装脚本只检查当前和旧 Compose 项目的 API / Worker 已停止，不会替操作者停止服务，也不会启动服务。
4. PostgreSQL 容器必须保持运行；不得删除、重建或清空 `gametest-ai-local-e2e-pgdata` 数据卷。
5. 本机必须有 `.env.local-e2e`，且配置指向 `gametest_ai_e2e`、Migrator 用户 `gametest_e2e_migrator`。连接 URL 由包装脚本在进程环境中构造，不显示密码，不把密码放入命令行参数。
6. 必须先通过只读查询确认当前 `GameTest AI` 组织 Owner 的真实 `users.id`，然后在当前 PowerShell 会话中设置 `$env:JA01_EXPECTED_OWNER_USER_ID = "<confirmed-owner-user-uuid>"`。不得从 Membership 数量推断 UUID，不得使用组织 ID 代替用户 ID；包装脚本会校验 UUID 格式并在结束时恢复原进程环境值。
7. 本地 Python 环境需安装 backend 项目依赖，包括 `sqlalchemy[asyncio]`、`asyncpg`、`argon2-cffi` 和 `email-validator`。

### 执行命令

在仓库根目录运行，并将路径替换为本次刚生成的同一组备份证据：

```powershell
.\backend\scripts\postgres\e2e\run_create_ja01_test_accounts.ps1 `
  -BackupFile ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-<timestamp>.dump" `
  -BackupSha256File ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-<timestamp>.sha256.txt" `
  -AclManifestFile ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-<timestamp>.acl.json" `
  -AclManifestSha256File ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-<timestamp>.acl.sha256.txt"
```

运行前先在当前 PowerShell 会话设置经只读确认的 Owner 用户 UUID，例如 `$env:JA01_EXPECTED_OWNER_USER_ID = "<confirmed-owner-user-uuid>"`。包装脚本会先验证该 UUID、备份文件名、两份 SHA256、备份目录中的最新归档及当前 / 旧 Compose 项目的 API / Worker 停止状态，然后限制初始凭据目录 ACL，并通过 `Get-Acl` 验证目录仅含当前用户和 SYSTEM 两个 FullControl ACE 且未继承 ACL，再调用 Python 脚本。它不会调用环境切换脚本，不会停止或启动任何服务。

### 数据库安全与事务约束

Python 脚本使用本地 Host 端口连接，并强制验证：

- 当前数据库必须是 `gametest_ai_e2e`；登录身份必须是 `gametest_e2e_migrator`，初始 effective role 也必须是 Migrator。
- 连接必须能 `SET LOCAL ROLE gametest_e2e_owner`；写入前必须验证 effective role 已切换成功。
- 当前事务必须可写；`public.alembic_version` 必须存在且只有一个当前版本记录。脚本只读取版本，不运行 Alembic。
- 组织必须只有一条 Membership；其用户 UUID 必须与操作者通过只读查询确认并传入的 `JA01_EXPECTED_OWNER_USER_ID` 完全一致，Owner 用户和 Membership 均须 active，角色须为 `owner`。写入后再次核对原 Owner 用户和 Membership 未改变。
- 除脚本自身连接外，不允许存在其他数据库 Client Backend 连接。
- 目标组织必须存在且 active；当前 Membership 基线必须仍是已确认的唯一 Owner。
- 四个邮箱任意一个已存在（包括 disabled 用户）即整体中止；四个系统角色必须已存在且 `organization_id IS NULL`。
- 四个 User 与四个 Membership 在同一事务内创建并回读验证；任何失败均整体回滚。
- 不使用 `ON CONFLICT DO UPDATE`；不修改既有 Owner、角色、权限、组织、ACL 或用户会话。

### 预期写入边界

| 对象 | 预期变化 |
|---|---:|
| `users` | 新增 4 |
| `memberships` | 新增 4 |
| `user_sessions` | 新增 0 |
| `roles` | 新增 0 |
| `role_permissions` | 新增 0 |
| `organizations` | 新增 0 |

成功后，终端只输出汇总和受 ACL 保护的初始凭据文件路径，不输出密码。应在本机安全地读取并保存初始凭据；不要把凭据粘贴到聊天、终端记录或仓库。

如果明确的前置条件检查失败，凭据文件会被清理。如果发生一般数据库/运行时异常，或进程被中断，脚本会保留凭据文件并报告结果未确认；这是有意的保守策略，因为客户端无法总能判断提交是否已在服务器端完成。此时不得直接重跑：先通过只读查询核实四个账号及 Membership 是否已存在，再决定如何处理凭据文件。若创建成功，凭据文件会保留，避免提交后进程异常导致无法取得初始密码。已提交的数据如需回滚，必须先核查账号是否已被使用及其关联业务数据；不能直接级联删除或重建数据库。

### 纯单元测试

在 `backend` 目录运行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests\scripts\test_ja01_test_accounts.py -q
```

这些测试验证固定账号 / 角色矩阵、Pydantic `EmailStr` 校验、随机密码独立性、Argon2id 哈希，以及已确认 Owner UUID 的格式和身份匹配逻辑；不连接数据库，也不创建账号。
### 不执行的事项

本脚本不执行数据库备份、不停止或启动 API / Worker、不执行迁移、不创建角色、不修改 ACL、不启用 AI 配置写入 Gate、不调用真实 Provider，也不执行提交后的账号清理。

## 脚本索引

| 文件 | 用途 |
|---|---|
| `00_capture_acl_manifest.sql` | 只读采集 Database Owner / ACL、相关角色属性与成员关系、public Schema、关系对象（表 / 索引 / Sequence 等）、函数和 default privileges。 |
| `05_verify_catalog.sql` | 备份前只读安全基线检查；必须通过后才允许生成当前状态备份。 |
| `create_verified_backup.ps1` | 生成 PostgreSQL custom archive 与 ACL Manifest；要求显式确认停写，并检查备份前后 Manifest 一致性、归档可读性和校验摘要。 |
| `verify_backup_restore.ps1` | 将备份恢复到全新的隔离数据库，分别验证结构 / 数据和完整 ACL Manifest；失败时保留新建的部分恢复库，不自动删除。 |
| `inspect_restore_runtime.ps1` | 只读检查 Compose 服务状态、生效 API / Worker 数据库目标、PostgreSQL 状态，以及源库和恢复库的 Owner、权限能力和活动连接。 |
| `create_ja01_test_accounts.py` | 通过 Migrator → `SET LOCAL ROLE` Owner 的单事务创建四个 JA-01 测试 User / Membership；失败整体回滚。 |
| `run_create_ja01_test_accounts.ps1` | 验证最新备份证据、Compose 停止状态，建立受 ACL 保护的初始凭据目录并运行 JA-01 创建脚本。 |

## 当前状态备份

### 执行前置条件

1. 查看当前 Compose 服务状态：

   ```powershell
   docker compose -f docker-compose.local-e2e.yml ps
   ```

2. 按权威实施记录规定的流程有序停止 API / Worker，保留 PostgreSQL 容器运行；另行停止任何手动测试进程或外部写入方。不要停止 PostgreSQL，不要使用 `down -v`。
3. 确认没有其他 E2E 客户端连接。备份脚本会通过 `pg_stat_activity` 强制检查；任何 idle client session 也会阻止备份。
4. 只有在停写条件已满足、且当前阶段允许执行备份时，才运行：

   ```powershell
   .\backend\scripts\postgres\e2e\create_verified_backup.ps1 -ConfirmQuiesced
   ```

`-ConfirmQuiesced` 是操作者对停写状态的明确确认；脚本的数据库连接检查不能替代对外部写入方的运维确认。

### 输出文件

每次备份生成一组全新时间戳文件，并拒绝覆盖已有文件：

- `gametest_ai_e2e-<timestamp>.dump`
- `gametest_ai_e2e-<timestamp>.toc.txt`
- `gametest_ai_e2e-<timestamp>.sha256.txt`
- `gametest_ai_e2e-<timestamp>.acl.json`
- `gametest_ai_e2e-<timestamp>.acl.sha256.txt`
- `gametest_ai_e2e-<timestamp>.acl-statements.txt`

新备份与 ACL Manifest 是本机文件，不应提交到 Git。备份后应按权威实施记录要求复制到独立故障域的受控存储，并在目标端重新校验 SHA256。

## 隔离恢复

必须使用一个全新且不存在的隔离数据库名称；不要将源库或已存在的历史恢复库作为恢复目标。

示例：

```powershell
.\backend\scripts\postgres\e2e\verify_backup_restore.ps1 -BackupFile ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-<timestamp>.dump" -AclManifestFile ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-<timestamp>.acl.json" -RestoreDatabase "gametest_ai_e2e_restore_acl_<unique_suffix>"
```

恢复脚本会验证 Manifest SHA256，并比较恢复库与源库 Manifest 的完整 JSON。数据库名称不进入 Manifest，但数据库 Owner / ACL 仍参与比较。由于 per-database `pg_dump -Fc` 不备份数据库本身的 Owner / ACL，数据库级 CONNECT ACL 由恢复脚本按 E2E CONNECT allowlist 显式重建。

脚本不会自动删除失败后留下的部分恢复库。任何清理操作都必须依据权威实施记录中的状态和单独授权执行。

## 恢复后运行态只读检查

运行：

```powershell
.\backend\scripts\postgres\e2e\inspect_restore_runtime.ps1
```

该脚本只读取 Compose 服务状态、解析生效配置中的 API / Worker 数据库目标（不输出密码）、检查 PostgreSQL 容器状态，并查询源库与恢复库的 Owner、Runtime / Migrator 数据库权限能力及活动连接。它不会启动或停止服务，不会修改数据库、角色、ACL、卷或备份。

检查结果的解释边界：

- 应用数据库连接目标必须符合当前环境配置；不得指向恢复库。
- 恢复库保留与源库相同的 Runtime / Migrator CONNECT ACL，可能是 Manifest 精确恢复的预期结果；不能简单把“无 CONNECT”当作隔离要求。
- 运行态隔离应结合应用实际连接目标与恢复库活动连接情况判断。
- 只读盘点本身不等同于应用运行态验收 PASS，也不构成启动或恢复 API / Worker 的授权。

## 服务启停入口

当前 Dev / E2E 环境统一通过仓库环境切换脚本管理，不要照搬历史阶段的手工 Compose 启动命令：

```powershell
.\backend\scripts\switch-environment.ps1 -Environment dev
.\backend\scripts\switch-environment.ps1 -Environment e2e
```

具体执行顺序、迁移行为、ACL 检查、API Ready 和 Worker heartbeat 验收要求，以权威实施记录及环境切换脚本当前实现为准。启动服务前，先检查 Task / Attempt / Outbox 状态及当前阶段的运行态安全 Gate。

## CI

`postgres-e2e-role-isolation.yml` 在隔离 PostgreSQL 实例中执行 custom archive 与 ACL Manifest 的备份恢复 round-trip，并验证规范化 Manifest 一致性。CI 结果和对应验收提交必须记录在 `docs/implementation/E2E-PostgreSQL-Role-Isolation实施记录.md`，本 README 不重复记录具体 Run 结果。
