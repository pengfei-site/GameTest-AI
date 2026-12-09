# Ubuntu VPS + Docker Compose 部署基线（G8）

> 当前状态：G8-01 Compose 基线已建立；尚未在真实 Ubuntu VPS 执行部署。本文不代表 Staging 已上线或数据库迁移已执行。

## 1. 部署边界

目标环境为 Ubuntu VPS，使用 Docker Engine + Docker Compose Plugin。服务边界：

- PostgreSQL：独立容器与持久化 named volume；不发布公网端口。
- API：独立容器，仅加入 Compose 内部网络；不直接发布公网端口。
- Worker：独立容器，与 API 使用相同 Runtime 数据库身份和加密密钥。
- Migration：仅通过 `ops` profile 显式启动的一次性任务，使用专用 Migrator 身份；API / Worker 不执行自动迁移。
- Web：G8-02 生产镜像提供静态 SPA 与同源 `/api/v1` 反向代理，仅暴露 Compose 内部 8080 端口，不发布宿主机端口。
- HTTPS ingress：G8-03 后续增加公网反向代理、证书与 Host / Origin 透传；当前不开放 HTTP/HTTPS 公网入口。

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

填入独立生成的数据库密码、JWT Secret 和 AI Secret 加密密钥。数据库连接密码中的 URL 保留字符必须进行 URL 编码。不要复用 Dev / E2E / Test 的数据库账号或密钥。

数据库角色名称是 G8-04 的契约预留值。当前 Compose 不会自动创建 Owner / Migrator / Runtime 角色；在 G8-04 的只读准入和初始化脚本交付前，不得把 API / Worker 配置为 Bootstrap 超级用户，也不得运行迁移任务。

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

完成 G8-04 门禁后，才启动 API / Worker：

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml up -d --build api worker web
docker compose --env-file .env.staging -f docker-compose.staging.yml ps
```

当前 Web 容器只在 Compose 内部网络提供服务，未映射宿主机端口。G8-03 HTTPS ingress、G8-04 数据库准入和备份门禁完成前，不能作为可供公网浏览器访问的 Staging 部署。

## 5. 卷与恢复安全

- PostgreSQL named volume：`gametest-ai-staging-pgdata`。
- 文件 named volume：`gametest-ai-staging-files`。
- 绝对禁止使用 `docker compose down -v`、`docker volume prune` 或删除上述卷作为常规升级 / 回滚步骤。
- 备份必须包含 PostgreSQL 数据及文件对象，并复制到 VPS 之外的独立故障域；恢复必须先在隔离目标验证。
- 应用回滚不等于数据库回滚。数据库迁移成功后优先向前修复；不得自动 downgrade 或重建数据库。

## 6. 当前已知限制 / 阻塞

1. **G8-02 Web 镜像构建与容器冒烟 CI 已通过**（Staging Compose Validation #48231578690，HEAD `6b6b433c001bdb340de86297feb82decc80bd9f6`）；真实 VPS 部署仍未执行：`frontend/Dockerfile`、`frontend/nginx.conf`、Compose `web` 服务；服务仅 `expose: 8080`，无宿主机端口映射。
2. G8-03 尚需交付 HTTPS 反向代理、域名与证书配置、可信 Host / Origin / X-Forwarded-* 透传及防火墙步骤；当前不开放公网入口。
3. G8-04 尚需交付 Staging PostgreSQL Owner / Migrator / Runtime 角色初始化、只读 preflight、ACL 与 catalog 验证。现有 `apply-runtime-acl.sh` 不支持 staging，禁止绕过。
4. 当前文件适配器只有 `LocalFilesystemStorage`，代码注释明确其为 Development adapter。Staging 文件上传 / 下载不能因 Compose named volume 存在就视为生产级存储已验收；需要在后续存储阶段交付 S3 兼容适配器，或明确批准单机持久化的临时验收边界。
5. 本文件和 Compose 尚未在真实 Ubuntu 主机执行；真实 VPS 部署、备份恢复与 HTTPS 浏览器验收均未宣称通过。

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
- 本阶段不开放公网端口、不配置 HTTPS / HSTS / 域名 / 证书；这些属于 G8-03。
