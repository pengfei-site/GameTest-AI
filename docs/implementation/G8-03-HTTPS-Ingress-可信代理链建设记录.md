# G8-03 HTTPS Ingress 与可信代理链建设记录

## 1. 目标与交付边界

在 G8-02 内部 Web 服务之上提供可配置的 HTTPS 入口，明确 Caddy → Web/Nginx → API 的转发信任边界。当前交付配置资产、Compose 网络隔离及 CI 配置 / Local CA 证书签发验收；不访问 VPS、不代表真实公网入口或浏览器验收已完成。

本 PR 是 G8-02 的 stacked follow-up，目标 base 为 `feat/g8-02-production-web-container`。PR #6 保持 Draft / Open / Unmerged。

## 2. 实现内容

- `deploy/caddy/Caddyfile`：Caddy 2.10 使用显式 `tls internal`；`STAGING_DOMAIN` 在首轮设置为 VPS 公网 IP，由 Caddy Local CA 签发 IP SAN 证书；不依赖 ACME、域名、DNS 或 ACME Email。HTTP→HTTPS 由 Caddy 自动处理；HTTPS 添加 HSTS（不含 includeSubDomains）。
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

- `.env.staging.example` 使用文档保留网段 IP `203.0.113.10` 作为模板值；真实部署时替换为 VPS 公网 IP。不得将该模板 IP 当作真实入口。
- 首轮 IP + Local CA 不要求域名、DNS、ICP备案或 ACME Email。真实启用仍须满足 VPS 网络冲突检查、80/443 网络可达、G8-04 数据库准入、备份/恢复门禁与运维批准。
- 客户端默认不信任 Caddy Local CA。须通过受控通道仅导出 `/data/caddy/pki/authorities/local/root.crt` 并在测试客户端显式安装；绝不导出或分发 `root.key`。
- `AUTH_COOKIE_SECURE=true` 保持不变；不得通过关闭 Secure Cookie 绕过 HTTPS。
- `api_web` 固定子网 `172.30.240.0/24`，部署前检查与 VPS 现有 Docker 网络无重叠；如冲突必须同步修改子网、Web 地址、Uvicorn allowlist 与 CI。
- 当前不执行 `docker compose --profile ingress up`，不申请证书、不打开防火墙、不进行 DNS 解析或公网访问。

## 4. CI 验收

Staging Compose Validation 新增：
- 默认 Compose model config 与启用 ingress profile 后的 model config 校验。
- 校验 API Uvicorn allowlist 固定为 Web 的 `172.30.240.10`。
- 使用文档保留网段 IP 执行 Caddyfile adapter validation。
- 运行 Caddy 容器，验证 Local CA 实际生成根证书、签发证书的 issuer 为 Caddy Local Authority，且 Subject Alternative Name 包含配置 IP。
- 检查 Caddy 代理配置重建 X-Forwarded-Proto / X-Forwarded-Host。
- 保留 G8-02 Web 镜像构建与容器 HTTP 冒烟测试。

- Staging Compose Validation [#48232943860](https://github.com/pengfei-site/GameTest-AI/actions/runs/48232943860)，代码 HEAD `7a403c46a6d4e0a85534d75d5c60a43bfc26e27e`：Success。默认 Compose 与 ingress profile 配置校验、默认服务列表不含 ingress、Caddyfile adapter validation、精确 Uvicorn allowlist / Worker egress / Nginx sanitized forwarding 断言、API / Worker / Migration / Web 镜像构建及 Web 容器冒烟均通过。
- Shell Script Line Endings [#48232943983](https://github.com/pengfei-site/GameTest-AI/actions/runs/48232943983)：Success。
- CI 仅证明 Compose/Caddy 配置可解析、镜像可构建、Web dotfile 拒绝行为及 CI 容器内 Local CA IP 证书签发；不代表真实 VPS、客户端 CA 信任安装、真实浏览器 Cookie / Origin、或公网域名验收通过。

## 5. 未完成与后续

- 真实 VPS Docker 网络冲突检查与部署。
- 真实 VPS 公网 IP 部署、Local CA 根证书受控导出与客户端信任安装。
- 如未来需要公共 CA 信任，再单独建设域名、备案/接入合规、DNS 与 ACME 证书签发/续期第二阶段。
- 80/443 防火墙和公网 HTTPS 浏览器验收。
- TLS 终止后的真实 Cookie、Origin、Forwarded Headers、认证 refresh/logout 与 SSE 行为验证。
- G8-04 Owner / Migrator / Runtime、ACL / catalog、只读 preflight 和备份恢复准入。

本 PR 的 CI 通过不代表真实 HTTPS、证书、备案、VPS 部署或 Slice 03 Browser Acceptance 已完成。
