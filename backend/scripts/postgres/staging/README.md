# Staging PostgreSQL role / ACL scripts

本目录仅用于 VPS Staging 的首次空库初始化与迁移后权限验收；不适用于 Dev、E2E 或任意已有数据的数据库。

## 固定身份

| 用途 | PostgreSQL role | 权限 |
|---|---|---|
| Bootstrap | \`gametest_bootstrap\` | 仅 ops 使用的 LOGIN SUPERUSER |
| Owner | \`gametest_staging_owner\` | NOLOGIN；拥有数据库、public schema、Migration 对象 |
| Migrator | \`gametest_staging_migrator\` | LOGIN、NOINHERIT；仅能 SET ROLE 到 Owner |
| Runtime | \`gametest_staging_runtime\` | LOGIN、NOINHERIT；按 33 张业务表精确授权 |

Runtime 不得拥有 Owner / Migrator 成员关系、数据库 CREATE/TEMP、schema CREATE、Alembic version 访问、Sequence 直接 ACL 或函数 EXECUTE。

## 必须遵循的首次初始化顺序

1. 先通过受控备份流程建立可验证备份。确认目标是全新 \`gametest_ai_staging\` 数据库；本脚本会拒绝非空 \`public\` schema 或已经存在的目标角色。
2. 启动 PostgreSQL 容器后，执行只读 preflight：
   \`\`\`bash
   docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm db-preflight
   \`\`\`
3. 只有 preflight 输出 \`STAGING_DATABASE_PREFLIGHT_PASS\` 才能继续首次角色初始化：
   \`\`\`bash
   docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm db-provision
   \`\`\`
4. 执行 Migration（Migrator 通过 PostgreSQL 16 的 INHERIT FALSE / SET TRUE membership 切换到 Owner）：
   \`\`\`bash
   docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm migrate
   \`\`\`
5. Migration 成功后应用 Runtime ACL，并使用全新 TCP 登录分别验证 Migrator 与 Runtime：
   \`\`\`bash
   docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm runtime-acl
   \`\`\`

## 安全与失败边界

- \`db-preflight\` 是只读操作；它核对 PostgreSQL 16、Bootstrap SUPERUSER 身份、数据库 owner、目标角色不存在、public schema owner 与空库条件。
- \`db-provision\` 是**非幂等的一次性初始化**。角色已存在、目标数据库 owner 改变或 public schema 非空时必须停止并人工审查；不得删除角色、数据库或卷后重试。
- 密码从进程环境由 psql \`\\getenv\` 读取，不作为命令行参数传递；Runtime / Migrator 密码建议使用 64 位小写十六进制随机值，避免 URL 转义问题。
- \`runtime-acl\` 只允许对固定数据库 \`gametest_ai_staging\` 执行；应用精确 33 张表权限矩阵并验证 75 个 FK、13 个启用业务 Trigger、11 个 public function 的目录基线。
- Runtime 验证必须使用新建 TCP 登录，不得用 Bootstrap SUPERUSER 的 \`has_*_privilege\` 结果替代。
- 不要在真实 Staging 执行任何初始化或 ACL 写操作，除非已完成备份 / 恢复准入并由环境负责人批准。
- 禁止 \`docker compose down -v\`、\`docker volume prune\`、DROP DATABASE、删除 PostgreSQL named volume 或自动 downgrade。
