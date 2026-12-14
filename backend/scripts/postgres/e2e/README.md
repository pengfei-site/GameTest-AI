# PostgreSQL E2E scripts

本目录存放 PostgreSQL E2E 角色隔离、备份恢复与运行态检查所需的可执行 SQL、PowerShell 和 Shell 脚本。Runtime 对 `ai_tasks` 仅拥有任务运行字段的列级 UPDATE；`execution_snapshot` 由 ACL 与数据库触发器共同保护。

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

## 脚本索引

| 文件 | 用途 |
|---|---|
| `00_capture_acl_manifest.sql` | 只读采集 Database Owner / ACL、相关角色属性与成员关系、public Schema、关系对象（表 / 索引 / Sequence 等）、函数和 default privileges。 |
| `05_verify_catalog.sql` | 备份前只读安全基线检查；必须通过后才允许生成当前状态备份。 |
| `create_verified_backup.ps1` | 生成 PostgreSQL custom archive 与 ACL Manifest；要求显式确认停写，并检查备份前后 Manifest 一致性、归档可读性和校验摘要。 |
| `verify_backup_restore.ps1` | 将备份恢复到全新的隔离数据库，分别验证结构 / 数据和完整 ACL Manifest；失败时保留新建的部分恢复库，不自动删除。 |
| `inspect_restore_runtime.ps1` | 只读检查 Compose 服务状态、生效 API / Worker 数据库目标、PostgreSQL 状态，以及源库和恢复库的 Owner、权限能力和活动连接。 |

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
