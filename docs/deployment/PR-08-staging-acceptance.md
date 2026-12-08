# PR-08 Slice 03 — HTTPS Staging 联合验收运行手册

> 状态（2026-12-08）：验收准入与步骤已整理；**尚未获得 Staging 部署平台 / 主机入口，尚未执行部署、备份或数据库迁移**。本文不是部署成功记录。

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

仓库当前具备：
- `backend/Dockerfile`：可构建 FastAPI 后端镜像，容器监听 8000。
- `frontend/`：Vite / React 前端；`npm ci` 与 `npm run build` 可生成静态产物。
- `docker-compose.local-e2e.yml`：仅用于本机 E2E，包含 PostgreSQL、迁移、API、Worker；不是 Staging / Production Compose。
- `backend/alembic/`：Alembic 迁移；Slice 03 目标迁移为 `0016_auth_refresh_sessions`。
- 后端配置支持 `APP_ENV=staging`，并支持 `DATABASE_URL`、`DATABASE_MIGRATION_ROLE`、`AUTH_COOKIE_SECURE` 等环境配置。

当前未发现：
- Staging / Production 专用 Compose 或 Kubernetes / 平台部署清单。
- Staging 部署 GitHub Actions workflow。
- 前端生产容器 / Web Server 配置。
- Nginx / Caddy / Traefik 等反向代理配置。
- 仓库内可确认的 Staging 域名、数据库端点或部署平台说明。

因此禁止直接复用本地 E2E Compose：它的数据库卷、端口映射、默认 Cookie 设置和凭据边界均为本机用途。不得为填补缺口而猜测 Staging 地址、创建新数据库、覆盖现有数据库或更改现有卷。

## 3. 开始部署前必须确认

由环境负责人在部署平台中确认以下信息；不要把密码、Token、私钥或完整数据库连接串粘贴到聊天或提交到仓库。

1. **部署目标**：Staging 使用 VPS / Docker Compose、Kubernetes，还是托管容器 / 静态站点平台；对应部署入口和回滚操作。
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

**当前阻塞项：**尚未确认 Staging 的部署平台 / 主机入口和 HTTPS 域名。获得这些非秘密信息后，才能把本手册进一步落实为平台专用部署文件与实际执行命令。Slice 03 在上述证据全部通过前保持“代码已合并、CI 通过、Staging 待验收”。
