# Staging backup / restore drill

## Scope

这些脚本仅用于 Staging PostgreSQL 与本地文件卷的受控备份及隔离恢复演练。它们不会自动停止应用、不会覆盖现有恢复目标、不会删除源库 / 源卷，也不会清理失败后留下的隔离恢复库或卷。

## Backup prerequisites

1. 先确认 .env.staging、Compose 项目名、数据库身份和当前 Alembic revision。
2. 在维护窗口有序停止 API、Worker、Web 与可选 Ingress；脚本只检查，不替操作者 stop 服务。
3. 确认 `ingress` 与 `ops` profiles 下的应用 / 迁移 / preflight / provisioning / ACL 任务均已停止，并确认 PostgreSQL 全集群没有其它 client backend。
4. 确认应用文件卷 gametest-ai-staging-files 存在。
5. 为备份选择仓库外、权限受控的输出目录；备份包括数据库 dump、ACL / ownership manifest、33 张业务表 row-count manifest、文件卷 tar 与文件 SHA256 manifest。若 Caddy volumes 已存在，也会一并归档。

## Create and verify backup

从仓库根目录执行：

~~~bash
bash scripts/deploy/backup-staging.sh --confirm-quiesced --output-root /var/backups/gametest-ai
~~~

备份目录会以 UTC 时间戳创建，权限为 0700。然后执行：

~~~bash
bash scripts/deploy/verify-staging-backup.sh --backup-dir /var/backups/gametest-ai/gametest_ai_staging-<timestamp>
~~~

备份目录含 SHA256SUMS，并验证 PostgreSQL custom archive TOC、文件 tar、ACL manifest 与 row-count manifest。

**备份目录包含数据库内容、用户上传文件以及可能存在的 Caddy 私钥 / 证书。必须加密静态存储，并复制到独立故障域；复制后再次运行 SHA256 校验。不要提交到 Git，也不要放入 Web 可访问目录。**

## Restore to isolated targets

恢复演练必须使用全新的、从未存在过的数据库名与 Docker volume：

~~~bash
bash scripts/deploy/restore-staging-backup.sh \
  --backup-dir /var/backups/gametest-ai/gametest_ai_staging-<timestamp> \
  --restore-db gametest_ai_staging_restore_<unique_suffix> \
  --restore-files-volume gametest-ai-staging-files-restore-<unique_suffix>
~~~

脚本会：
- 拒绝覆盖已存在的数据库 / 文件卷 / Caddy 恢复卷。
- 创建独立恢复数据库并设置 Owner。
- 使用 PostgreSQL custom archive 恢复结构与数据。
- 重建数据库级 CONNECT ACL。
- 比较恢复库与备份源的 ACL / ownership manifest。
- 比较 33 张业务表的 row-count manifest 与 Alembic revision。
- 将文件卷恢复到独立 volume，并逐文件比较 SHA256。
- 如备份包含 Caddy data/config，则恢复到新的隔离 Caddy volumes。

成功输出 STAGING_BACKUP_RESTORE_VERIFICATION_PASS。恢复数据库和卷会保留供人工检查；**不得把应用指向恢复库或恢复卷，也不要自动删除它们**。

## Safety gates

- --confirm-quiesced 是操作者确认；脚本另外检查 API / Worker / Web / Ingress 已停止及无其他数据库 client session。
- 脚本不执行 docker compose down -v、docker volume prune、DROP DATABASE、源卷删除、自动 downgrade 或服务自动重启。
- 如果任何步骤失败，保留备份与部分恢复目标，记录错误并人工调查；不要通过删除卷来“重试”。
- 这些脚本的 CI 演练只证明一次性 PostgreSQL 16 容器可完成归档与隔离恢复，不替代真实 VPS 的离线副本、加密、RPO / RTO 和定期恢复演练。
