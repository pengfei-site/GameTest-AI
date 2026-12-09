# G8-03 HTTPS Ingress 与可信代理链建设记录

## 1. 目标与交付边界

在 G8-02 内部 Web 服务之上提供可配置的 HTTPS 入口，明确 Caddy → Web/Nginx → API 的转发信任边界。当前只交付配置资产、Compose 网络隔离和 CI 静态/配置验收；不申请证书、不启用公网端口、不访问 VPS。

本 PR 是 G8-02 的 stacked follow-up，目标 base 为 `feat/g8-02-production-web-container`。PR #6 保持 Draft / Open / Unmerged。

## 2. 实现内容

- `deploy/caddy/Caddyfile`：Caddy 2.10 自动 HTTPS 模板，域名和 ACME 联系邮箱通过环境变量注入；HTTP→HTTPS 由 Caddy 自动处理；HTTPS 添加 HSTS（不含 includeSubDomains）。
- Compose 新增 `ingress` profile：仅显式启用时启动 Caddy 并绑定 80/tcp、443/tcp、443/udp；默认 Compose 不启动该服务。
- Caddy 数据与配置分别持久化到 `gametest-ai-staging-caddy-data`、`gametest-ai-staging-caddy-config`。
- 网络隔离：
  - `app_internal`：internal network，连接 PostgreSQL、Migration、API、Worker。
  - `worker_egress`：仅 Worker 连接，用于调用外部 AI Provider；数据库与 API 不具备该网络出站路径。
  - `api_web`：internal network，仅 API 与 Web 连接。
  - `ingress`：Caddy 与 Web 连接。
- Web 固定在 `api_web` 的 `172.30.240.10`；Uvicorn 仅信任此地址的 Forwarded Headers，不使用通配信任。
- Caddy 删除客户端输入的 Forwarded / Real-IP 头后，以实际 TLS 请求上下文重建 Host、X-Forwarded-* 与 X-Real-IP；Nginx 原样传递已清洗的客户端地址，避免把 Caddy 容器 IP 追加成客户端 IP。
- API、PostgreSQL、Worker 均无宿主机端口映射；API / Worker 不加入公网 ingress network。
- Caddy 以非 root UID、只读根文件系统、drop ALL capabilities 后仅添加 NET_BIND_SERVICE、tmpfs、no-new-privileges 运行。

## 3. 配置与启用门禁

- `.env.staging.example` 只包含 `staging.example.invalid` 和 `ops@example.invalid` 示例占位值，不能签发真实证书。
- 真实启用前必须满足域名 DNS、适用的 ICP 备案及接入商要求、80/443 网络可达、G8-04 数据库准入、备份/恢复门禁与运维批准。
- `AUTH_COOKIE_SECURE=true` 保持不变；不得通过关闭 Secure Cookie 绕过 HTTPS。
- `api_web` 固定子网 `172.30.240.0/24`，部署前检查与 VPS 现有 Docker 网络无重叠；如冲突必须同步修改子网、Web 地址、Uvicorn allowlist 与 CI。
- 当前不执行 `docker compose --profile ingress up`，不申请证书、不打开防火墙、不进行 DNS 解析或公网访问。

## 4. CI 验收

Staging Compose Validation 新增：
- 默认 Compose model config 与启用 ingress profile 后的 model config 校验。
- 校验 API Uvicorn allowlist 固定为 Web 的 `172.30.240.10`。
- 使用示例域名/邮箱执行 Caddyfile adapter validation。
- 检查 Caddy 代理配置重建 X-Forwarded-Proto / X-Forwarded-Host。
- 保留 G8-02 Web 镜像构建与容器 HTTP 冒烟测试。

- Staging Compose Validation [#48232943860](https://github.com/pengfei-site/GameTest-AI/actions/runs/48232943860)，代码 HEAD `7a403c46a6d4e0a85534d75d5c60a43bfc26e27e`：Success。默认 Compose 与 ingress profile 配置校验、默认服务列表不含 ingress、Caddyfile adapter validation、精确 Uvicorn allowlist / Worker egress / Nginx sanitized forwarding 断言、API / Worker / Migration / Web 镜像构建及 Web 容器冒烟均通过。
- Shell Script Line Endings [#48232943983](https://github.com/pengfei-site/GameTest-AI/actions/runs/48232943983)：Success。
- CI 仅证明 Compose/Caddy 配置可解析、镜像可构建和 Web 容器行为；不代表 ACME 证书、DNS、真实 HTTPS、VPS、备案或浏览器验收通过。

## 5. 未完成与后续

- 真实 VPS Docker 网络冲突检查与部署。
- 真实域名、备案/接入合规、DNS 与 ACME 证书签发/续期。
- 80/443 防火墙和公网 HTTPS 浏览器验收。
- TLS 终止后的真实 Cookie、Origin、Forwarded Headers、认证 refresh/logout 与 SSE 行为验证。
- G8-04 Owner / Migrator / Runtime、ACL / catalog、只读 preflight 和备份恢复准入。

本 PR 的 CI 通过不代表真实 HTTPS、证书、备案、VPS 部署或 Slice 03 Browser Acceptance 已完成。
