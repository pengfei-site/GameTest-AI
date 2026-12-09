# Ubuntu VPS + Docker Compose 部署基线（G8）

> 当前状态：G8-01 Compose 基线已建立；尚未在真实 Ubuntu VPS 执行部署。本文不代表 Staging 已上线或数据库迁移已执行。

## 1. 部署边界

目标环境为 Ubuntu VPS，使用 Docker Engine + Docker Compose Plugin。服务边界：

- PostgreSQL：独立容器与持久化 named volume；不发布公网端口。
- API：独立容器，仅加入 Compose 内部网络；不直接发布公网端口。
- Worker：独立容器，与 API 使用相同 Runtime 数据库身份和加密密钥。
- Migration：仅通过 `ops` profile 显式启动的一次性任务，使用专用 Migrator 身份；API / Worker 不执行自动迁移。
- Web / HTTPS ingress：`web` 使用 `frontend/Dockerfile` 构建 Nginx 静态镜像；`ingress` 使用 Caddy 自动签发 / 续期 HTTPS 证书，并将同源 `/api/v1` 转发到 API。仅 ingress 发布 80 / 443。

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

将 `STAGING_DOMAIN` 替换为 VPS 公网 IP 即可先进行 HTTPS 浏览器验收，不要求先购买域名或备案：Caddy 会为 IP 使用自己的 Local CA；必须将 Caddy 根证书安全地导入执行验收的浏览器设备信任库。该方式适用于受控 Staging 验收，不是面向公众的受信任证书。以后如配置真实 DNS A / AAAA 域名，Caddy 会自动申请 / 续期公共 ACME 证书。无论哪种模式，公网入口都只开放 80 / 443。

填入独立生成的数据库密码、JWT Secret 和 AI Secret 加密密钥。数据库连接密码中的 URL 保留字符必须进行 URL 编码。不要复用 Dev / E2E / Test 的数据库账号或密钥。

G8-04 Staging 专用角色 / ACL SQL 已交付于 `backend/scripts/postgres/staging/`，并通过独立 PostgreSQL 16 Contract CI。它们只允许在新建且专用的 Staging 数据库卷上按运行手册执行；不得直接套用到已有数据库卷。API / Worker 绝不能使用 Bootstrap 或 DBA 超级用户身份。

## 4. Compose 基线

先验证 Compose 配置展开（不会启动容器）：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml config --quiet
```

查看服务定义：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml config --services
```

完成 G8-04 数据库角色初始化及备份准入后，才允许启动服务：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml up -d postgres
docker compose --env-file .env.staging -f docker-compose.staging.yml ps
```

Migration 必须由运维人员在确认目标数据库、身份和备份后显式执行：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm migrate
```

完成 G8-04 门禁后，才启动 API / Worker / Web / HTTPS ingress：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml up -d --build api worker web ingress
docker compose --env-file .env.staging -f docker-compose.staging.yml ps
```

当前 Compose 已包含 Web / Caddy ingress；在 G8-04 数据库准入完成、真实 VPS 公网 IP / 防火墙 / TLS 信任配置完成前，仍不能作为可供浏览器访问的 Staging 部署。

若使用 IP + Caddy Local CA，启动 ingress 后从 Caddy 数据卷导出公开根证书，并导入测试设备的受信任根证书存储：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml cp ingress:/data/caddy/pki/authorities/local/root.crt ./caddy-staging-root.crt
```

只导出 `root.crt` 公钥证书，严禁导出或分发 CA 私钥；测试设备完成验收后可移除该根证书。Caddy Local CA 只在安装该根证书的设备上受信任。

## 5. 卷与恢复安全

- PostgreSQL named volume：`gametest-ai-staging-pgdata`。
- 文件 named volume：`gametest-ai-staging-files`。
- 绝对禁止使用 `docker compose down -v`、`docker volume prune` 或删除上述卷作为常规升级 / 回滚步骤。
- 备份必须包含 PostgreSQL 数据及文件对象，并复制到 VPS 之外的独立故障域；恢复必须先在隔离目标验证。
- 应用回滚不等于数据库回滚。数据库迁移成功后优先向前修复；不得自动 downgrade 或重建数据库。

## 6. 当前已知限制 / 阻塞

1. G8-02 / G8-03 代码资产已在独立分支新增：前端生产镜像、Nginx SPA 静态服务、Caddy HTTPS ingress、同源 API 代理及 Compose 服务；对应 CI 尚待执行结果。
2. 真实 VPS 仍需确认公网 IP、80 / 443 防火墙和所选 TLS 信任模式（IP + Local CA 或域名 + 公共 ACME）；必须验证 HTTPS 下 Cookie 和 Host / Origin，而不能以 Caddyfile 静态校验代替。
3. G8-04 Staging PostgreSQL 专用脚本已在 `backend/scripts/postgres/staging/` 建立，并通过独立 PostgreSQL 16 Role / ACL Contract CI；真实 VPS 上仍需在新建且专用的 Staging 数据库环境执行准入、备份 / 空库确认、迁移与 catalog / Runtime TCP 验证。通用 `apply-runtime-acl.sh` 不支持 staging，`preflight-database.sh` 仍硬编码本机管理员身份，禁止绕过或复用。
4. 当前文件适配器只有 `LocalFilesystemStorage`，代码注释明确其为 Development adapter。Staging 文件上传 / 下载不能因 Compose named volume 存在就视为生产级存储已验收；需要在后续存储阶段交付 S3 兼容适配器，或明确批准单机持久化的临时验收边界。
5. 本文件和 Compose 尚未在真实 Ubuntu 主机执行；`docker compose config`、镜像构建、容器健康、备份恢复与真实 HTTPS 浏览器验收均未宣称通过。

## 7. G8-01 验收标准

- Compose 仅包含隔离的 postgres / api / worker 与显式 migration job。
- 数据库和 API 不发布宿主机公网端口。
- API / Worker 使用独立 Runtime 身份；Migration 使用独立 Migrator 身份。
- 数据库与文件数据均有持久化卷。
- API Ready healthcheck 存在；Worker 与 API 分离运行。
- 不依赖 Redis；不在应用启动时自动迁移。
- 配置校验、镜像构建及真实 VPS 验收结果必须单独记录，未运行不得标记 PASS。
