# Ubuntu VPS + Docker Compose 部署基线（G8）

> 当前状态：G8-01 Compose 基线已建立；尚未在真实 Ubuntu VPS 执行部署。本文不代表 Staging 已上线或数据库迁移已执行。

## 1. 部署边界

目标环境为 Ubuntu VPS，使用 Docker Engine + Docker Compose Plugin。服务边界：

- PostgreSQL：独立容器与持久化 named volume；不发布公网端口。
- API：独立容器，仅加入 Compose 内部网络；不直接发布公网端口。
- Worker：独立容器，与 API 使用相同 Runtime 数据库身份和加密密钥。
- Migration：仅通过 `ops` profile 显式启动的一次性任务，使用专用 Migrator 身份；API / Worker 不执行自动迁移。
- Web：G8-02 生产镜像提供静态 SPA 与同源 `/api/v1` 反向代理，仅暴露 Compose 内部 8080 端口，不发布宿主机端口。
- HTTPS ingress：G8-03 提供 Caddy 自动 HTTPS 模板，作为 `ingress` profile 可选服务；默认不启动、不绑定宿主机端口。首轮使用 VPS 公网 IP + Caddy Local CA，不要求域名、DNS、ICP备案或 ACME；仍须完成 G8-04 / 备份门禁、VPS 网络冲突检查并经运维批准后才可显式启用。

Worker 继续使用 PostgreSQL Outbox、LISTEN/NOTIFY 和 Polling；本部署不引入 Redis。

## 2. Ubuntu 主机准备

建议使用受支持的 Ubuntu LTS。通过具有 sudo 权限的运维账号执行；不要将 SSH 私钥、密码或 Secret 放入仓库。

安装 Docker Engine 与 Compose Plugin 时，遵循 Docker 官方 Ubuntu 安装说明，并确认：

```bash
docker --version
docker compose version
```

将部署目录放在专用路径（例如 `/opt/gametest-ai`），由受控部署账号拥有。防火墙只允许管理所需 SSH，以及后续由 G8-03 明确开放的 80/443；PostgreSQL 5432、API 8000 不对公网开放。

## 3. 配置准备

从仓库根目录：

```bash
cp .env.staging.example .env.staging
chmod 600 .env.staging
```

填入独立生成的 Bootstrap、Runtime、Migrator、JWT 和 AI Secret 加密密钥。`DATABASE_RUNTIME_PASSWORD` 与 `DATABASE_MIGRATION_PASSWORD` 必须各使用 64 位小写十六进制随机值（32 bytes），Compose 会据此构造 SQLAlchemy URL，避免 URL 保留字符转义问题。不要复用 Dev / E2E / Test 的数据库账号或密钥。

数据库固定身份：Bootstrap `gametest_bootstrap`（仅 ops 使用）、Owner `gametest_staging_owner`（NOLOGIN）、Migrator `gametest_staging_migrator`（LOGIN / NOINHERIT / 可 SET ROLE Owner）、Runtime `gametest_staging_runtime`（LOGIN / NOINHERIT）。API / Worker 连接串只使用 Runtime；Migration 只使用 Migrator 并通过 `DATABASE_MIGRATION_ROLE` 切换到 Owner。

## 4. Compose 基线

先验证 Compose 配置展开（不会启动容器）：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml config --quiet
```

查看服务定义：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml config --services
```

**首次 Staging 空库**必须严格按以下顺序执行；任何一步失败都停止，不要删除数据库或卷后重试：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml up -d postgres
docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm db-preflight
```

只有只读 preflight 输出 `STAGING_DATABASE_PREFLIGHT_PASS`，确认 PostgreSQL 16、Bootstrap 身份、目标数据库 Owner、角色不存在且 public schema 为空后，才允许执行一次性角色初始化：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm db-provision
```

`db-provision` 是非幂等首次初始化任务。若目标数据库已有表、角色已存在或 owner 不匹配，必须停止并人工审查，不能套用首次初始化脚本。

Migration 前必须完成数据库备份，并在隔离目标验证可恢复性。确认备份、目标数据库身份和迁移版本后，才允许执行：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm migrate
docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm runtime-acl
```

Runtime ACL 验收成功标记为 `STAGING_RUNTIME_ACL_AND_CATALOG_VERIFICATION_PASS`，并包含 Migrator SET ROLE 与 Runtime 新 TCP 登录权限验证。完成 G8-04 与备份门禁后，才启动 API / Worker / Web：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml up -d --build api worker web
docker compose --env-file .env.staging -f docker-compose.staging.yml ps
```

当前 Web 容器只在 Compose 内部网络提供服务，未映射宿主机端口。Caddy `ingress` profile 默认关闭；G8-04 数据库准入和备份门禁完成前，不能启动完整公网 Staging。

## 5. 卷与恢复安全

- PostgreSQL named volume：`gametest-ai-staging-pgdata`。
- 文件 named volume：`gametest-ai-staging-files`。
- 绝对禁止使用 `docker compose down -v`、`docker volume prune` 或删除上述卷作为常规升级 / 回滚步骤。
- 备份必须包含 PostgreSQL 数据及文件对象，并复制到 VPS 之外的独立故障域；恢复必须先在隔离目标验证。
- 应用回滚不等于数据库回滚。数据库迁移成功后优先向前修复；不得自动 downgrade 或重建数据库。

## 6. 当前已知限制 / 阻塞

1. **G8-02 Web 镜像构建与容器冒烟 CI 已通过**（Staging Compose Validation #48231578690，HEAD `6b6b433c001bdb340de86297feb82decc80bd9f6`）；真实 VPS 部署仍未执行：`frontend/Dockerfile`、`frontend/nginx.conf`、Compose `web` 服务；服务仅 `expose: 8080`，无宿主机端口映射。
2. **G8-03 配置资产与 CI 验证已完成，真实 VPS IP / Local CA 与浏览器验收待执行**：`deploy/caddy/Caddyfile`、可选 `ingress` profile、Caddy 数据/配置持久化卷、隔离网络与 Uvicorn 可信代理 IP 已加入；Staging Compose Validation #48232943860 与 Shell Script Line Endings #48232943983 均 Success（代码 HEAD `7a403c46a6d4e0a85534d75d5c60a43bfc26e27e`）。CI 在隔离容器内验证 Local CA 根证书生成和 IP SAN 签发；不启动真实 VPS ingress。
3. **G8-04 Staging DB role / ACL 与 G8-03 IP + Local CA 集成 CI 已通过**（Staging Compose Validation #48264612727，HEAD `f08b6eeb57ec6005a1df93f5a56115fc27303bb7`）：空库 preflight（包含额外 Schema / public 函数负向拒绝）、事务化 Owner / Migrator / Runtime 创建、Alembic SET ROLE 升级至 0016、33 张表精确 ACL、Migrator / Runtime fresh TCP 登录、catalog 验证、Caddy Local CA IP 证书签发和 Web dotfile 拒绝全部通过；真实 VPS 尚未执行。
4. **G8-05 备份 / 隔离恢复 CI 已通过**（Staging Compose Validation #48267072478，代码 HEAD `117620d744720236e115cc83a2861aacf85c0c74`）：PostgreSQL custom dump、SHA256 / archive 校验、隔离数据库与文件卷恢复、ACL / ownership、Alembic revision、33 张业务表行数和文件 SHA256 对比全部通过。真实环境备份、加密异地副本、独立故障域恢复演练及 RPO / RTO 尚未完成。
5. 当前文件适配器只有 `LocalFilesystemStorage`，代码注释明确其为 Development adapter。Staging 文件上传 / 下载不能因 Compose named volume 存在就视为生产级存储已验收；需要在后续存储阶段交付 S3 兼容适配器，或明确批准单机持久化的临时验收边界。
6. 本文件和 Compose 尚未在真实 Ubuntu 主机执行；真实 VPS 部署、备份恢复与 HTTPS 浏览器验收均未宣称通过。

## 7. G8-01 验收标准

- Compose 仅包含隔离的 postgres / api / worker 与显式 migration job。
- 数据库和 API 不发布宿主机公网端口。
- API / Worker 使用独立 Runtime 身份；Migration 使用独立 Migrator 身份。
- 数据库与文件数据均有持久化卷。
- API Ready healthcheck 存在；Worker 与 API 分离运行。
- 不依赖 Redis；不在应用启动时自动迁移。
- 配置校验、镜像构建及真实 VPS 验收结果必须单独记录，未运行不得标记 PASS。


## 8. G8-02 Web 容器验收标准

- 前端镜像使用 Node 26 + `npm ci` 构建，运行阶段只包含 Nginx 与静态产物。
- Nginx 以非 root UID 运行，监听 8080；Compose 只声明内部 `expose`，不得配置宿主机 `ports`。
- Web 根文件系统只读，丢弃全部 Linux capabilities，使用临时 `/tmp` 和 `no-new-privileges`。
- `/_web/health` 返回成功；SPA history 路由可回退到 `index.html`；带 hash 的静态资源可访问。
- `/api/v1` 同源代理至 API；代理关闭 buffering 并设置足够读取超时，避免 SSE 事件被代理缓冲。
- 返回 CSP、nosniff、frame、referrer 与 permissions 等安全响应头；HTML 不长期缓存，hash 静态资源可长期缓存。
- CI 必须构建 Web 镜像并在只读 / drop-capabilities 容器约束下执行 HTTP 冒烟测试。
- G8-02 本身不开放公网端口；G8-03 已提供默认关闭的 Caddy HTTPS ingress 与 IP + Local CA 配置。只有 G8-04、备份恢复门禁、VPS 网络检查和运维批准完成后才可启用。


## 9. G8-03 HTTPS ingress 与可信代理

### 9.1 默认安全状态

- Caddy 服务位于 Compose profile `ingress`；普通 `docker compose up` 不启动它，因而不会绑定宿主机 80 / 443。
- 首轮 `.env.staging` 的 `STAGING_DOMAIN` 必须设置为 VPS 公网 IP；不要求域名、DNS、ICP备案或 ACME Email。
- Caddy 使用 `tls internal`，客户端必须显式信任从 Caddy 数据卷受控导出的 `root.crt`；不得导出或分发 CA 私钥。
- 不要为了 CI 验收开放真实 VPS 防火墙或启动真实公网入口。
- `AUTH_COOKIE_SECURE=true` 保持不变；禁止通过关闭 Secure Cookie 绕过 HTTPS 前置条件。

### 9.2 网络与可信代理边界

- `app_internal` 是 internal network，仅连接 PostgreSQL、Migration、API、Worker；数据库和 API 不获得公网出站路径。
- `worker_egress` 仅连接 Worker，为调用外部 AI Provider 提供出站访问；Worker 不加入 Web / ingress 网络，也不发布入站端口。
- `api_web` 是 internal network，API 与 Web 通过该网络通信。Web 固定地址为 `172.30.240.10`；API 的 Uvicorn 仅信任该地址的 Forwarded Headers，不使用 `*`。
- `ingress` 网络只连接 Caddy 与 Web。Caddy 清除客户端传入的 Forwarded / Real-IP 头，再以实际连接信息重建 Host、X-Forwarded-Host、X-Forwarded-Proto、X-Forwarded-For 和 X-Real-IP。
- Nginx 将 Caddy 已清洗的转发头传递给 API，不再追加 Caddy 容器地址。API 不对宿主机发布端口。
- `api_web` 使用固定子网 `172.30.240.0/24`；部署前必须检查 VPS / Docker 网络无重叠，冲突时应统一修改 Compose 子网、Web 静态地址和 Uvicorn allowlist，并同步 CI。

### 9.3 TLS 与证书

- Caddyfile 显式使用 `tls internal`，由 Caddy Local CA 为 `STAGING_DOMAIN` 指定的 VPS IP 签发内部证书；不调用 ACME / 公信 CA。
- `gametest-ai-staging-caddy-data` 与 `gametest-ai-staging-caddy-config` 保存证书及运行状态；备份策略必须覆盖这两个卷，但不得将其与 PostgreSQL 数据备份混为一谈。
- Caddy 自动将 HTTP 请求重定向到 HTTPS；HTTPS 响应添加 HSTS `max-age=31536000`，未启用 `includeSubDomains`。
- 只有 G8-04、备份恢复门禁、VPS 网络冲突检查、80/443 入站可达和运维批准完成后，才考虑启用。

### 9.4 仅在所有部署门禁通过后执行

先将私有 `.env.staging` 中的 `STAGING_DOMAIN` 设置为 VPS 公网 IP，确认配置与网络：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ingress config --quiet
```

只有 G8-04 数据库准入、备份恢复门禁、VPS 网络检查和运维批准全部完成后，才可执行：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ingress up -d --build ingress

docker compose --env-file .env.staging -f docker-compose.staging.yml ps
```

该命令会通过 `depends_on` 启动 Web、API 与 PostgreSQL 依赖。首轮使用 IP + Local CA；启动后须安全导出 `root.crt` 并安装到测试客户端信任库，再检查 HTTP→HTTPS、证书 IP SAN / Local CA issuer、Host / Origin、Forwarded headers、Secure / HttpOnly / SameSite Cookie、登录刷新与退出。


## 10. G8-04 Staging DB 角色与 ACL 验收

- `db-preflight` 必须只读，验证数据库名、Bootstrap SUPERUSER、PostgreSQL 16、Owner 与 public schema 空库条件。
- `db-provision` 只允许对首次空库执行，创建 NOLOGIN Owner、NOINHERIT Migrator（INHERIT FALSE / SET TRUE / ADMIN FALSE membership）和 NOINHERIT Runtime。
- Alembic 仅通过 Migrator 登录并 SET ROLE Owner；API / Worker 仅使用 Runtime。
- `runtime-acl` 执行精确 33 张业务表 ACL 矩阵，并使用新 TCP 登录分别验证 Migrator 与 Runtime，最后只读核验目录对象、75 个 FK、13 个启用 Trigger、11 个函数及 Alembic revision。
- 真实数据库写操作前必须确认目标、备份与恢复验证；首次初始化脚本非幂等，失败时禁止删除数据库 / 卷后重试。

## 10. G8-04 Staging DB 角色与 ACL 验收

- `db-preflight` 必须只读，验证数据库名、Bootstrap SUPERUSER、PostgreSQL 16、Owner 与 public schema 空库条件。
- `db-provision` 只允许对首次空库执行，创建 NOLOGIN Owner、NOINHERIT Migrator（INHERIT FALSE / SET TRUE / ADMIN FALSE membership）和 NOINHERIT Runtime。
- Alembic 仅通过 Migrator 登录并 SET ROLE Owner；API / Worker 仅使用 Runtime。
- `runtime-acl` 执行精确 33 张业务表 ACL 矩阵，并使用新 TCP 登录分别验证 Migrator 与 Runtime，最后只读核验目录对象、75 个 FK、13 个启用 Trigger、11 个函数及 Alembic revision。
- 真实数据库写操作前必须确认目标、备份与恢复验证；首次初始化脚本非幂等，失败时禁止删除数据库 / 卷后重试。

