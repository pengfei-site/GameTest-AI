# G8-05 Staging PostgreSQL 与文件卷备份 / 隔离恢复建设记录

## 1. 目标与边界

为 VPS + Docker Compose Staging 建立可重复的 PostgreSQL custom-format 备份、ACL / ownership 与业务数据清单、文件卷归档、校验及隔离恢复流程。脚本只在用户明确启动后运行；不会自动停止服务、不会覆盖现有恢复目标、不会删除源数据库或源卷。

本切片只交付代码、CI disposable PostgreSQL 演练和操作文档；不连接真实 VPS / Staging，不读取 Secret，不执行真实备份、恢复或停机。

## 2. 新增资产

- `backend/scripts/postgres/staging/06_capture_acl_manifest.sql`：只读采集数据库 Owner / ACL、四个 Staging 角色属性及 memberships、public schema、relations、functions 和 default privileges。
- `backend/scripts/postgres/staging/07_capture_data_manifest.sql`：只读采集 Alembic revision 与 33 张业务表 row counts；固定要求 `gametest_bootstrap` SUPERUSER。
- `scripts/deploy/backup-staging.sh`：要求显式 `--confirm-quiesced`，检查 API / Worker / Web / Ingress 已停止、PostgreSQL 仍运行且无其它数据库连接；生成 PostgreSQL custom dump、archive TOC、ACL manifest、业务行数清单、文件 named volume tar 与 SHA256 manifest；如 Caddy state volumes 已存在也会归档。
- `scripts/deploy/verify-staging-backup.sh`：检查 SHA256、归档非空、文件 tar 可读及 PostgreSQL archive TOC。
- `scripts/deploy/restore-staging-backup.sh`：只恢复到调用者指定的全新隔离数据库和文件卷；预先拒绝已存在目标，恢复后比较 ACL / ownership、Alembic revision、33 张业务表行数和文件 SHA256；可选恢复 Caddy state 到独立命名卷。
- `scripts/deploy/README-staging-backup-restore.md`：维护窗口、命令、加密、异地副本和恢复安全说明。
- Staging Compose Validation 增加 disposable PostgreSQL 备份、归档校验和隔离恢复步骤；Pull Request 触发分支覆盖 G8-04 stacked base。

## 3. 安全约束

- 操作者必须先在维护窗口停止 API / Worker / Web / Ingress；脚本只检查，不替操作者停服务。
- 拒绝存在其它 PostgreSQL client session 的备份；拒绝已有数据库、文件卷或 Caddy 恢复卷的目标。
- 备份目录内可能包含个人数据、用户上传文件、Caddy 私钥 / 证书；目录权限 0700。必须加密静态存储、复制到独立故障域，并在复制后重新校验 SHA256。
- 恢复目标不接入应用服务，不自动切换连接串，不删除失败现场。
- 禁止 `docker compose down -v`、`docker volume prune`、DROP DATABASE、删除源卷、自动 downgrade 或自动重启服务。
- 脚本不会自行完成异地复制、加密密钥管理、RPO / RTO 测量或真实 VPS 恢复演练；这些仍是环境运维责任。

## 4. 当前验证状态

- GitHub Actions 将在一次性 PostgreSQL 16 容器执行完整链：角色与迁移初始化 → 备份 → archive / checksum 验证 → 隔离数据库恢复 → ACL / ownership / row-count / 文件 SHA256 对比。
- 代码和文档已提交至 `feat/g8-05-staging-backup-restore`；CI 结果待本 PR 创建后实际运行。
- 未宣称真实 Staging 备份或恢复成功；未访问真实 VPS，未触碰真实 named volumes。

## 5. 验收门槛与未完成项

1. Staging Compose Validation 必须完整通过，失败则修复脚本并重新运行。
2. 环境负责人需选定仓库外输出目录和加密静态存储方式，创建真实备份并复制到独立故障域。
3. 从独立故障域取回副本，在真实隔离目标完成恢复演练，并确认 DB manifest、文件 manifest、RPO / RTO。
4. 以上未完成前，G8-05 不得标记为真实环境验收完成；G8-04 后续真实 VPS provisioning / Migration 仍被备份恢复门禁阻断。
