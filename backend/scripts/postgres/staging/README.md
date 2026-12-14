# Staging PostgreSQL DBA / role / ACL scripts

本目录仅用于 VPS Staging 的首次空库初始化、数据库角色配置和迁移后权限验收；不适用于 Dev、E2E 或任意已有数据的数据库。

## 固定身份

| 用途 | PostgreSQL role | 权限 |
|---|---|---|
| Initial Bootstrap | gametest_bootstrap | 仅用于首次创建 DBA；初始化完成后 NOLOGIN |
| Controlled DBA | gametest_staging_admin | LOGIN / SUPERUSER；仅受控运维使用 |
| Owner | gametest_staging_owner | NOLOGIN；拥有数据库、public schema、Migration 对象 |
| Migrator | gametest_staging_migrator | LOGIN、NOINHERIT；仅能 SET ROLE 到 Owner |
| Runtime | gametest_staging_runtime | LOGIN、NOINHERIT；按 33 张业务表精确授权 |

Runtime 不得拥有 Owner / Migrator 成员关系、数据库 CREATE/TEMP、schema CREATE、Alembic version 访问、Sequence 直接 ACL 或函数 EXECUTE。对 `ai_tasks` 仅授予 `status`、进度、时间和错误字段的列级 UPDATE；`execution_snapshot` 不可原地修改，并由数据库触发器纵深保护。Controlled DBA 不得用于 API / Worker / Migration。

## 初始化前置条件

1. 确认这是独立、全新的 Staging PostgreSQL volume。已有数据库或角色时停止，不得运行一次性 Bootstrap 转换。
2. .env.staging 从模板创建并设置为仅运维账号可读（chmod 600）。
3. 分别生成 Bootstrap、DBA、Migrator、Runtime 的独立高熵密码；不要复用密码。DBA 密码使用独立的 POSTGRES_ADMIN_PASSWORD。
4. 确认 Compose 目标数据库固定为 gametest_ai_staging，PostgreSQL 版本为 16。
5. 禁止 docker compose down -v、docker volume prune、DROP DATABASE、删除 PostgreSQL named volume 或自动 downgrade。

## 1. 启动 PostgreSQL

从仓库根目录：

    docker compose --env-file .env.staging -f docker-compose.staging.yml config --quiet
    docker compose --env-file .env.staging -f docker-compose.staging.yml up -d postgres
    docker compose --env-file .env.staging -f docker-compose.staging.yml ps postgres

暂不启动 API、Worker、Web 或 ingress。

## 2. 创建独立 DBA 并禁用 Bootstrap

确认目标是新建空库后，执行一次性转换：

    docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm db-bootstrap-admin

该入口按严格顺序执行：

1. 使用镜像初始化时的 gametest_bootstrap 创建独立 gametest_staging_admin。
2. 使用新 DBA 密码建立全新的 TCP 登录，验证 DBA 真实可登录。
3. 将 gametest_ai_staging 数据库 Owner 转移给 DBA。
4. 将 public Schema Owner 转移给 DBA。
5. 最后才将 gametest_bootstrap 设为 NOLOGIN。

只有全部步骤成功才会输出 STAGING_BOOTSTRAP_LOGIN_PROTECTION_PASS。若中途失败，脚本不会执行最后的禁用操作；保留现场并人工审查，不要删除角色、数据库或卷后重试。

从这一步开始，所有日常 DBA 操作、预检、角色 provisioning、ACL、备份和恢复均使用 gametest_staging_admin。不得再尝试使用初始 Bootstrap 登录。

## 3. 只读预检、角色初始化、迁移与 ACL

只读预检必须先通过：

    docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm db-preflight

预检输出 STAGING_DATABASE_PREFLIGHT_PASS 后，首次创建应用角色：

    docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm db-provision

该脚本是非幂等的一次性初始化；角色已存在、目标数据库 Owner 改变或 public schema 非空时必须停止并人工审查。

执行 Alembic Migration：

    docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm migrate

Migration 使用 gametest_staging_migrator，并通过 PostgreSQL 16 的 INHERIT FALSE / SET TRUE membership 切换到 Owner；API / Worker 不执行 Migration。

Migration 成功后应用 Runtime ACL，并使用新 TCP 登录分别验证 Migrator 与 Runtime：

    docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm runtime-acl

必须通过目录 ACL、Migrator SET ROLE、Runtime 登录和 catalog 验证后，才允许启动应用服务。

## 4. 备份与恢复

scripts/deploy/backup-staging.sh、verify-staging-backup.sh 和 restore-staging-backup.sh 均使用 Compose 注入的 Controlled DBA 身份，不再使用 Bootstrap。备份前必须满足停写条件并显式传入 --confirm-quiesced；恢复只允许写入全新的隔离数据库和文件卷。

## 安全边界

- Bootstrap 密码只用于首次转换，不能进入 API / Worker、Migration、备份或常规运维流程。
- DBA 密码不得进入 Git、镜像构建参数、日志或聊天；只保存在 VPS 的权限受限 .env.staging / Secret 管理器中。
- 密码从进程环境由 psql \getenv 读取，不作为命令行参数传递。
- Runtime 验证必须使用新建 TCP 登录，不得用 DBA SUPERUSER 的 has_*_privilege 结果替代。
- 所有预检和初始化脚本只针对固定数据库 gametest_ai_staging；不得连接 Dev / E2E / Test 数据库。
- 不得将真实 Staging 数据库初始化或 ACL 写操作当作 CI 验收；CI 仅使用 disposable PostgreSQL。
