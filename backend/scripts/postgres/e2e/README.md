# PostgreSQL E2E scripts

本目录存放 PostgreSQL E2E 角色隔离与运行验收所需的可执行 SQL、PowerShell、Shell 脚本。

## 实施记录

实施背景、身份与权限设计、迁移过程、实际执行证据、CI/本地验收结果及未完成事项统一维护在：

- [E2E PostgreSQL Role Isolation 实施记录](../../../../docs/implementation/E2E-PostgreSQL-Role-Isolation实施记录.md)

## 执行约束

- 执行任何写操作前，先阅读上述实施记录中的当前状态、安全边界和执行顺序。
- 不要按历史记录中的旧命令或旧阶段提示重复执行已完成的角色/所有权/ACL迁移。
- 不要提交本地备份、环境变量文件、密码、密钥或包含敏感数据的验收产物。
- 不得删除 PostgreSQL 数据卷；不得使用 `docker compose down -v` 或 `docker volume prune`。


## 当前状态备份与 ACL Manifest（2026-12-07）

### 文件

- `00_capture_acl_manifest.sql`：只读采集 Database Owner/ACL、相关角色属性与成员关系、public Schema、关系对象（表/索引/Sequence 等）、函数和 default privileges。
- `05_verify_catalog.sql`：备份前的只读安全基线验收；必须通过后才允许生成当前状态备份。
- `create_verified_backup.ps1`：要求显式传入 `-ConfirmQuiesced`，检查 E2E 没有任何 client backend 连接；备份前后各采集一次 ACL Manifest，要求完全一致；验证 custom archive 可读且 schema-only SQL 中存在 ACL 语句；生成 dump、TOC、SHA256、ACL Manifest、Manifest SHA256 和 ACL SQL 证据。
- `verify_backup_restore.ps1`：要求同时提供 dump 和 ACL Manifest；只恢复到一个不存在的 `gametest_ai_e2e_*` 数据库；补齐 custom archive 不包含的数据库级 CONNECT ACL；分别验收结构/数据和完整 ACL Manifest。失败时保留新建的部分恢复库，不自动删除。

### 执行前置条件

1. 先查看当前 Compose 服务：`docker compose -f docker-compose.local-e2e.yml ps`。
2. 统一 Compose 的 API / Worker 是持续连接方。执行 `scripts/switch-environment.ps1 -Environment e2e -StopOnly` 有序停止二者；保留 `postgres` 容器运行。另行停止任何手动测试进程 / 外部写入方。不要停止 PostgreSQL，不要使用 `down -v`。
3. 确认没有其他 E2E 客户端连接。备份脚本会通过 `pg_stat_activity` 强制检查；任何 idle client session 也会阻止备份。
4. 仅在已完成停写后执行：

~~~powershell
.\backend\scripts\postgres\e2e\create_verified_backup.ps1 -ConfirmQuiesced
~~~

### 输出与恢复验收

每次生成一组全新时间戳文件，拒绝覆盖已有文件：

- `gametest_ai_e2e-<timestamp>.dump`
- `gametest_ai_e2e-<timestamp>.toc.txt`
- `gametest_ai_e2e-<timestamp>.sha256.txt`
- `gametest_ai_e2e-<timestamp>.acl.json`
- `gametest_ai_e2e-<timestamp>.acl.sha256.txt`
- `gametest_ai_e2e-<timestamp>.acl-statements.txt`

使用新且不存在的隔离数据库名称进行恢复；不要使用已存在的历史恢复库：

~~~powershell
.\backend\scripts\postgres\e2e\verify_backup_restore.ps1 -BackupFile ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-<timestamp>.dump" -AclManifestFile ".\artifacts\postgres-e2e\backups\gametest_ai_e2e-<timestamp>.acl.json" -RestoreDatabase "gametest_ai_e2e_restore_acl_<unique_suffix>"
~~~

恢复脚本会验证 Manifest SHA256，并比较恢复库与源库 Manifest 的完整 JSON（数据库名称不进入 Manifest；数据库 Owner / ACL 仍会比较）。数据库级 ACL 由恢复脚本按 E2E CONNECT allowlist 显式重建，因为 per-database `pg_dump -Fc` 不备份数据库本身的 Owner / ACL。

### 安全边界

- 以上脚本不会自动停止 API/Worker，不会删除旧备份，不会覆盖数据库，也不会删除部分恢复库。
- 新备份与 ACL Manifest 是本机文件；不要提交 dump、manifest、TOC 或任何包含项目数据的本地证据文件。
- 备份完成后应将 dump、manifest、两个 SHA256 文件复制到独立故障域的受控存储，并在目标位置重新校验 SHA256。当前本机 Docker volume 与工作站磁盘仍不构成独立灾难恢复副本。
- `-ConfirmQuiesced` 是操作者对停写状态的确认；脚本还会检查数据库 client sessions。它不会替代对外部写入方的运维确认。


CI 的 `postgres-e2e-role-isolation.yml` 现在也会在隔离 PostgreSQL 16.16 实例中执行 custom archive + ACL Manifest 的备份恢复 round-trip，并逐字节比较规范化 JSON Manifest。该 workflow 已纳入 `refactor/v2.0.0-architecture` push trigger；本地实际备份仍须等待停写 Gate。


## E2E 恢复后运行态验收（2026-12-08）

新增只读脚本：`inspect_restore_runtime.ps1`。

执行：

~~~powershell
.\backend\scripts\postgres\e2e\inspect_restore_runtime.ps1
~~~

脚本只读取 Compose 服务状态、解析生效配置中的 API / Worker 数据库目标（密码不输出）、检查 PostgreSQL 容器状态，并查询源库与两个已验证恢复库的 Owner、Runtime / Migrator 数据库权限能力及活动连接。它不会启动或停止服务，不会修改数据库、角色、ACL、卷或备份。

判定边界：

- API / Worker 必须保持停止；脚本不会替操作者启动服务。
- 源库和两个恢复库必须存在；两个恢复库 Owner 应为 `gametest_e2e_owner`，且无 client sessions。
- API / Worker 的生效 `DATABASE_URL` 必须只指向 `gametest_ai_e2e`，不得指向任一恢复库。
- 恢复库保留与源库相同的 Runtime / Migrator CONNECT ACL 是 Manifest 精确恢复的预期结果；不能把“无 CONNECT”当作隔离要求。隔离验证重点是应用配置目标与实际连接归属。
- 本脚本完成只读盘点，不等同于应用运行态验收 PASS。只有审阅输出并确认所有 Gate 后，才讨论是否恢复 API / Worker。

## API / Worker 受控恢复后的运行态复核（2026-12-08）

> **历史记录说明：**本节以下记录的是 2026-12-08 当时旧 Compose 运行形态下的恢复过程和命令，保留作历史证据，不再作为当前启动操作手册。当前 Dev / E2E 统一使用 `scripts/switch-environment.ps1 -Environment dev|e2e`；该脚本负责迁移、ACL、API Ready 与 Worker heartbeat 检查。不要直接执行本节历史的 `docker compose up api/worker` 命令。

恢复服务前先只读检查 Outbox / Task / Attempt，确认没有待消费 Task 或活动 lease。历史 `dispatched` Outbox 即使 `next_attempt_at` 已到期，也不属于 Dispatcher 的领取集合；不要手工改写该记录。

受控恢复顺序：

~~~powershell
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d api
# 确认 /health/live HTTP 200 且 Compose API healthy 后，再启动 Worker
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml up -d worker
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml ps
docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml logs --since=2m worker
~~~

Worker 的 `AI worker process started` 仅证明进程到达启动日志；还需在源库检查 `ai_worker_heartbeats` 中配置的 Worker ID 是否为 `active`、`last_seen_at` 是否持续刷新，并检查 `pg_stat_activity` 中 Runtime 会话的数据库与用户。

2026-12-08 本机实际复核结果：

- API Compose `healthy`，`/health/live` 返回 HTTP 200 / `{"status":"ok"}`。
- Worker Compose `Up`，启动日志出现 `AI worker process started`。
- `ai_worker_heartbeats`：`local-provider-e2e-worker` 为 `active`，PID 1，查询时心跳年龄约 9.6 秒，`stopped_at IS NULL`。
- 源库 `gametest_ai_e2e` 的 Runtime 连接用户为 `gametest_e2e`；专用 listener 会话的 application name 为 `gametest-ai-listener-cebad64ec36ddc52`。
- 两个恢复库 `gametest_ai_e2e_restore_acl_20261208`、`gametest_ai_e2e_restore_usb_20261208` 在本次 `pg_stat_activity` 查询中均无 client backend 连接。
- Task 仍为 1 条 `succeeded`；Outbox 仍为 1 条 `dispatched`，没有观察到任务重放或重新派发。

以上为进程、心跳、Runtime 连接目标和恢复库隔离证据；不替代真实 Provider 新任务执行、三个 task-type polling loop 分别验收或 fresh Outbox dispatch smoke test。连接池中未设置 `application_name` 的会话不得仅凭本次汇总查询强行归属到 API 或 Worker。

