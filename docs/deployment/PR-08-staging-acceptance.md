# PR-08 Slice 03 — HTTPS Staging 联合验收运行手册

> 状态（2026-12-09）：目标部署形态为 **VPS / 客户自有服务器 + Docker Compose**。G8-02 Web 容器与 G8-03 Caddy ingress 配置资产已在独立 Draft PR 中交付并通过 CI；首轮入口采用 VPS 公网 IP + Caddy Local CA，不需要购买域名、DNS 或 ICP 备案。尚未访问 VPS、启动 ingress、导出 / 安装 Local CA 根证书、执行备份或数据库迁移。本文不是部署成功记录。

## 1. 目标与范围

本手册只用于完成 G8 / PR-08 Slice 03 的真实 Staging 联合验收。目标是验证已合并的项目管理与 Refresh Session 持久化代码在 HTTPS、真实 PostgreSQL、真实浏览器和反向代理组合下的行为。

代码验收基线：
- 分支：`refactor/v2.0.0-architecture`
- 本次核对主线 HEAD：`b95635fc138a3333337974a7685acfedb9dff261`（文档同步前）
- Slice 03 代码验收 HEAD：`d35532416d24c2f43bcb4580d37923d90e0cc8d8`
- Backend CI：[#47689383180](https://github.com/pengfei-site/GameTest-AI/actions/runs/47689383180)
- Frontend CI：[#47689383108](https://github.com/pengfei-site/GameTest-AI/actions/runs/47689383108)
- OpenAPI Contract CI：[#47689383137](https://github.com/pengfei-site/GameTest-AI/actions/runs/47689383137)

CI 通过只证明该代码验收 HEAD 的自动化门禁通过，不证明 Staging 已部署或真实浏览器已联调。

## 2. 已核实的部署资产与缺口

### 2.1 架构已经确定

《GameTest-AI V2.0 整体架构重建方案》第 8.1 节明确规定：通过 **Docker Compose 在客户服务器或私有环境独立部署**。因此本项目 Staging / 独立部署的目标形态按 VPS + Docker Compose 推进，不再把 Kubernetes / 托管容器平台作为待选项。

架构文档列出的完整目标服务为 web、api、worker、postgres，以及 Redis、MinIO（或外部 S3）。但必须区分目标架构与当前代码交付：当前 Worker 以 PostgreSQL Outbox + LISTEN/NOTIFY + Polling 工作，不依赖 Redis；当前文件存储仅实现 LocalFilesystemStorage，生产 S3 / MinIO 适配器尚未交付。

### 2.2 当前仓库实际资产

- `backend/Dockerfile`：可构建 FastAPI 后端镜像，默认启动 Uvicorn，监听容器 8000。
- `frontend/Dockerfile`、`frontend/nginx.conf`：G8-02 已交付 Node 多阶段构建与 Nginx 静态服务、SPA fallback、同源 `/api/v1` 代理；CI 已通过。
- `docker-compose.local-e2e.yml`：仅用于本机 E2E，包含 PostgreSQL、一次性迁移 / ACL 服务、API、Worker；不能作为 Staging Compose 直接复用。
- `docker-compose.staging.yml`：G8-01 / G8-02 / G8-03 已形成 VPS Compose 基线，含 PostgreSQL、API、Worker、Migration、Web 和默认关闭的 Caddy `ingress` profile；CI 已验证 Compose model 与镜像构建。
- `backend/alembic/`：包含 0001～0016 迁移；Slice 03 目标 revision 为 `0016_auth_refresh_sessions`。
- 后端 Settings 支持 `APP_ENV=staging`，`AUTH_COOKIE_SECURE` 未显式设置时，Staging / Production 自动启用 Secure Cookie。
- `backend/scripts/docker/apply-runtime-acl.sh` 与 `preflight-database.sh`：仅供 Dev / E2E，保留其环境边界，不直接用于 Staging。
- `backend/scripts/postgres/staging/`：G8-04 新增 Staging 专用只读 preflight、首次角色 provisioning、Migrator SET ROLE 验证、Runtime 精确 ACL 与 catalog 验证脚本；CI 将在一次性 PostgreSQL 16 空库中实际执行全流程。
- `frontend/vite.config.ts`：其中代理只用于 Vite 开发服务器，目标为 `127.0.0.1:8000)，不是生产反向代理配置。
- `docs/development/文件存储与对象存储边界.md`：当前 LocalFilesystemStorage 明确仅用于开发 / 测试；生产 S3 / MinIO 适配器尚待实现。

### 2.3 Staging 部署文件交付状态

**已交付并通过 CI：**
- VPS 专用 `docker-compose.staging.yml`，包含 Web / API / Worker / PostgreSQL / 显式 Migration。
- 前端生产镜像与 Nginx 静态资源服务。
- Caddy HTTPS ingress 模板、默认关闭的 `ingress` profile、可信代理头和 Compose 网络隔离。
- `.env.staging.example` 非 Secret 模板及部署运行手册。

**仍待建设 / 验收：**
- G8-04 Staging DB role / ACL 已具备 disposable PostgreSQL 16 CI 验收路径。主线已补齐独立 DBA 生命周期：首次使用 gametest_bootstrap 创建 gametest_staging_admin，验证新 TCP 登录，转移数据库与 public Schema Owner，最后禁用 Bootstrap；后续 preflight / provisioning / ACL / backup / restore 全部改用 DBA。本次 Staging Compose Validation #48283430158、Shell Script Line Endings #48283430241 均通过；Backend CI #48283151291 通过。真实 VPS 尚未执行。
- 数据库与文件备份、隔离恢复和正式部署准入门禁。
- 真实 VPS 网络冲突检查、部署 / 迁移 / 健康检查 / 回滚实操。
- 真实域名、ICP备案及接入要求、DNS、ACME 证书签发 / 续期与公网浏览器验收（当前按用户决定暂挂）。

本机 E2E Compose 与 named volume `gametest-ai-local-e2e-pgdata` 完全独立；任何 Staging 工作不得复用、清空或修改该卷。

## 3. 开始部署前必须确认

由环境负责人在部署平台中确认以下信息；不要把密码、Token、私钥或完整数据库连接串粘贴到聊天或提交到仓库。

1. **VPS 入口**：确认 VPS 的非敏感主机标识 / SSH 登录用户名、系统发行版与版本、Docker Engine / Compose Plugin 版本，以及当前是否已有反向代理或其他站点占用 80 / 443。不要在聊天中发送私钥或密码。
2. **访问入口**：前端 HTTPS 域名、API 对外路径（优先同源 `/api/v1`）及证书终止位置。
3. **数据库**：既有 Staging PostgreSQL 的实例、数据库名、当前 Alembic revision、Owner / Migrator / Runtime 身份；确认这是 Staging 数据库而非 Dev / E2E / Test。
4. **持久化资源**：文件存储挂载 / 对象存储配置、备份范围和保留策略。
5. **Secrets**：通过部署平台 Secret 管理器注入数据库凭据、JWT 密钥、AI Secret 加密密钥；禁止写入镜像、前端 `VITE_*` 变量、普通配置文件或日志。
6. **运行单元**：API 与 Worker 的独立启动 / 健康检查方式；Worker 必须使用 Staging Runtime 身份和 Staging 数据库。
7. **代理行为**：HTTPS 终止后向 API 转发时保留原始 `Host` 与 `Origin`，不得把外部 HTTPS 请求降格为应用可见的错误 Origin。

## 4. 数据库迁移门禁

以下操作只能在已确认的 Staging 环境中，由有权限的环境负责人执行。

### 4.1 迁移前只读核验

- 通过 Secret 管理器向一次性迁移 Job 注入 Staging Migrator 连接和 Owner 角色配置。
- 连接后核对数据库名、Host、Port、当前用户、`current_user`、`session_user`，确保目标是 Staging。
- 执行 `alembic current` 与 `alembic heads`，记录当前 revision 和目标 head；本次 Slice 03 目标必须包含 `0016_auth_refresh_sessions`。
- 核对 API / Worker 使用 Runtime 身份，不得使用 Admin 或 Migrator 身份。
- 确认已完成数据库备份，并验证备份文件可读、大小合理且恢复流程可用。仅“备份命令返回成功”不足以作为可恢复证据。
- 记录备份标识、时间、数据库身份、迁移前 revision 和审批人；不记录任何密码或连接串。

### 4.2 执行迁移

确认以上门禁全部通过后，使用部署平台的一次性 migration Job，按仓库锁定依赖构建迁移镜像，并执行：

```bash
alembic upgrade head
alembic current
alembic check
```

迁移连接必须使用 Staging 专属 Migrator，并按数据库角色设计设置 `DATABASE_MIGRATION_ROLE` 指向对应 Owner。不得让 API / Worker 在启动时自动迁移。

预期迁移版本为 `0016_auth_refresh_sessions`。若实际 head 与预期不一致、数据库身份不符、备份不可验证或迁移失败，立即停止后续发布步骤，保留现场并调查；不要自动执行 downgrade、DROP、重建数据库或删除卷。迁移后的恢复优先采用向前修复；数据库恢复只能按已审批的备份恢复流程执行。

## 5. HTTPS / Cookie / Reverse Proxy 验收

部署后先验证：
- 前端仅通过 HTTPS 访问；HTTP 应被重定向到 HTTPS。
- Refresh Cookie 为 HttpOnly、Secure、SameSite Strict，并设置正确 Path / 有效期；浏览器脚本不可读取 Refresh Token。
- API 看到的 Host / Origin 与浏览器实际 HTTPS 来源一致，认证刷新和登出同源校验不误拒绝。
- `/api/v1` 代理路径正确转发到 API；请求体、状态码、Set-Cookie、Cookie 请求头均不被代理丢弃或改写。
- API Ready 健康检查成功；Worker heartbeat 正常；文件存储读写路径持久化。
- 浏览器控制台、API 日志和代理日志不暴露 Token、Cookie、密码或数据库连接串。

不得仅凭配置文件宣称 Secure Cookie 生效；必须从真实 HTTPS 浏览器响应检查 Cookie 属性。

## 6. 真实浏览器验收矩阵

使用至少两个属于不同组织的真实测试账号；测试数据必须是 Staging 专用数据。

| 编号 | 操作 | 通过标准 |
|---|---|---|
| AUTH-01 | HTTPS 登录 | 登录成功；Refresh Cookie 存在且属性符合第 5 节 |
| AUTH-02 | 页面 reload | 页面恢复已登录状态；Access Token 不从 localStorage / sessionStorage 读取 |
| AUTH-03 | Access Token 过期 / 失效 | 前端 refresh 成功并仅重试原请求一次；用户操作不丢失 |
| AUTH-04 | Refresh Session 轮换 | 旧 Refresh Token 不能再次使用；新 Cookie 正常生效 |
| AUTH-05 | 登出后 reload | 服务端 Session 已撤销；刷新页面仍保持登出，旧 Cookie 不可恢复会话 |
| PRJ-01 | 创建 / 查询 / 更新项目 | 仅当前组织可见和操作 |
| PRJ-02 | Archive / Unarchive | 状态变化正确，列表与详情一致 |
| PRJ-03 | Soft delete | 项目从活动列表移除并进入已删除列表 |
| PRJ-04 | Restore | 恢复后还原删除前状态：active 仍为 active，archived 仍为 archived |
| ACL-01 | 第二组织账号查询列表 | 不泄露第一组织的项目或已删除项目 |
| ACL-02 | 第二组织账号访问详情 / 恢复 | 跨组织访问按 API 契约返回不可访问结果，不泄露资源存在性 |

记录浏览器、测试账号所属组织（使用非敏感别名）、请求路径、响应状态、关键 Cookie 属性和结果。不得记录 Cookie 值、Token 或个人真实数据。

## 7. 回滚与失败处理

- 发布前记录当前应用镜像 / 前端静态产物版本和部署配置版本。
- 应用层异常可按平台既有发布流程回滚到上一个兼容版本；先确认旧版本是否兼容已应用的 0016 Schema。
- 迁移失败时保留日志和数据库现场，不自动 downgrade 或重建数据库。
- 迁移成功后如发现问题，优先发布向前修复版本。只有在已审批、已验证备份和明确数据丢失影响后，才执行数据库恢复。
- 不执行 `docker compose down -v`、volume prune、数据库 DROP / recreate 或任何未经批准的数据清理。

## 8. 验收交付记录

Slice 03 关闭前必须补齐：
- Staging 部署平台、部署版本 / commit、前端与后端实际运行版本。
- 备份标识与可恢复性验证结果。
- 迁移前 / 后 Alembic revision、迁移身份和结果。
- HTTPS、Cookie 属性、Host / Origin 代理检查结果。
- AUTH-01～05、PRJ-01～04、ACL-01～02 的逐项结果和可追溯证据。
- 未通过项、风险、修复提交和复验结果。

**当前阻塞项：**G8-02 Web 镜像和 G8-03 ingress 配置资产已交付并通过 CI；G8-04 Staging DB Owner / Migrator / Runtime 初始化、只读 preflight、事务化 provisioning、ACL / catalog、Bootstrap NOLOGIN / 独立 DBA、备份与隔离恢复已在 disposable PostgreSQL 16 Staging Compose Validation #48283430158 全流程通过（代码 HEAD：a7322f598da6e4c5684c8f6df1b8aed674c44f76）。Shell Script Line Endings #48283430241 与 Backend CI #48283151291 通过。真实 VPS 部署、Local CA 根证书信任安装与 HTTPS 浏览器验收尚未执行；公共 CA 域名 / ICP / DNS / ACME 属于第二阶段。真实 VPS IP 部署、Local CA 根证书信任安装与 HTTPS 浏览器验收尚未执行；公共 CA 域名 / ICP / DNS / ACME 属于第二阶段。Slice 03 在真实部署与浏览器证据全部通过前保持未验收，不得将 CI 结果写成 Staging PASS。
