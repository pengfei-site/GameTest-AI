# Windows 本地 PostgreSQL + Docker Compose 环境部署指南

本文记录 GameTest AI V2.0.0 在 Windows 开发机上的本地数据库与容器环境准备过程，重点说明本机 PostgreSQL、Docker Desktop / WSL 2、E2E 数据库隔离和代理网络排障。

本文是**本地开发环境准备指南**。PR-05 隔离 E2E 环境的具体启动、迁移、健康检查、真实 Provider 调用和清理步骤，以 [PR-05 本地真实 Provider E2E 环境](./PR-05-local-provider-e2e.md) 为准，避免两份文档重复维护同一套验收命令。

## 1. 部署目标与环境边界

本地开发统一使用 **Docker PostgreSQL 16**，在同一个 PostgreSQL 实例 / named volume 中维护相互隔离的 Dev、Test、E2E 数据库。Windows 本机安装的 PostgreSQL 是历史环境，不再作为 GameTest AI V2.0.0 的 Dev 数据库连接目标，也不纳入本次 Docker 数据库建设。

1. **Dev**：日常手动开发、API / Worker 联调和开发数据。
2. **Test**：pytest 自动化测试专用数据库，独立于 Dev 和 E2E。
3. **E2E**：PR-05 / Local Provider E2E 专用数据库，保留现有严格 Runtime / Migrator / Owner 角色隔离。

三者是同一 PostgreSQL 实例内的三个独立 Database，不是三个 PostgreSQL 容器。任何环境都不得跨库复用连接身份或数据。

## 2. 本次环境基线

本次部署记录中的环境版本如下：

| 组件 | 版本或配置 |
|---|---|
| 操作系统 | Windows |
| PostgreSQL | 16.16 |
| Docker Desktop | 4.101.0 |
| Docker Engine | 29.10.1 |
| Docker Compose | v5.8.1 |
| WSL | WSL 2 |
| WSL 发行版 | Ubuntu-24.04 |
| 项目目录 | `D:\\MyProject\\GameTest-AI` |

以上是本次记录的环境基线，不代表所有开发机都必须使用完全相同的补丁版本。

## 3. Windows 本机 PostgreSQL

### 3.1 安装位置与 Windows 服务

本次 PostgreSQL 安装目录：

```text
D:\Program Files\PostgreSQL\16
```

数据目录：

```text
D:\Program Files\PostgreSQL\16\data
```

Windows 服务名称：

```text
postgresql-x64-16
```

在 PowerShell 中检查服务：

```powershell
Get-Service postgresql-x64-16
```

确认服务状态为 `Running`。

### 3.2 历史本机 PostgreSQL 的处理

Windows 服务 postgresql-x64-16、本机端口 5432 和历史数据库 gametest_ai 曾用于早期开发。它们不再是 V2.0.0 当前 Dev 数据库的连接目标。

**当前 Dev 数据库应连接 Docker PostgreSQL：**Windows 宿主机使用 127.0.0.1:55432，数据库 gametest_ai，Runtime 身份 gametest_dev。历史 Windows PostgreSQL 服务和数据目录保持原样，不自动迁移、删除或覆盖；不得因切换连接目标而对其执行清理操作。

## 4. Docker Desktop 与 WSL 2

本次环境使用 Docker Desktop、WSL 2 和 Ubuntu-24.04。

在 PowerShell 中检查 Docker CLI：

```powershell
docker version
docker compose version
docker info
```

如果 PowerShell 提示找不到 `docker` 命令，检查 Docker Desktop 是否已安装并运行，以及 Docker CLI 目录是否在 PATH 中。本次安装环境中的 CLI 目录为：

```text
C:\Program Files\Docker\Docker\resources\bin
```

如果只在当前 PowerShell 窗口临时修改 PATH，新开终端后可能需要重新配置；需要长期使用时应检查 Windows 用户 PATH。

## 5. Docker Compose E2E 数据库隔离

PR-05 使用仓库中的：

- `docker-compose.local-e2e.yml`
- `.env.local-e2e.example`
- 本机私有配置 `.env.local-e2e`

本地 Docker PostgreSQL 的数据库连接矩阵：

| 环境 | Database | Windows 宿主机连接 | Compose 网络连接 | 应用身份 |
|---|---|---|---|---|
| Dev | gametest_ai | 127.0.0.1:55432 | postgres:5432 | gametest_dev |
| Test | gametest_ai_test | 127.0.0.1:55432 | postgres:5432 | 测试专用身份（权限模型待专项核验） |
| E2E | gametest_ai_e2e | 127.0.0.1:55432 | postgres:5432 | gametest_e2e |

三库共享 Docker PostgreSQL 实例和 named volume，但数据库、角色、Schema 对象、数据及连接变量彼此隔离。

连接地址要根据执行位置区分：

- Windows 宿主机访问 E2E PostgreSQL：`127.0.0.1:55432`
- Dev / E2E API、Worker、Migration、Runtime ACL 容器访问 PostgreSQL：`postgres:5432`
- Windows 宿主机上的 pytest、验收脚本访问 PostgreSQL：`127.0.0.1:55432`

容器内不能把宿主机映射端口 `55432` 当作 PostgreSQL 服务端口使用，也不要在容器内部用 `127.0.0.1` 连接另一个容器。

E2E 使用独立身份：Bootstrap `postgres`（完成隔离后 NOLOGIN）、`gametest_admin`（恢复与维护）、`gametest_e2e_owner`（NOLOGIN 对象 Owner）、`gametest_e2e_migrator`（Alembic 登录，SET ROLE 到 Owner）和 `gametest_e2e`（API / Worker Runtime）。Dev / E2E 共用单一 Compose 项目和 PostgreSQL 容器；Compose 还定义唯一 API / Worker，以及短生命周期 DB preflight、Migration、Runtime ACL 服务。API 固定映射到 `127.0.0.1:8000`，容器内数据库地址统一为 `postgres:5432`。

## 6. E2E 环境变量与敏感信息

先在 PowerShell 中切换到项目根目录：

```powershell
Set-Location D:\MyProject\GameTest-AI
```

检查模板和本机配置文件：

```powershell
Test-Path .env.local-e2e.example
Test-Path .env.local-e2e
```

若本机配置文件尚不存在，可从模板复制：

```powershell
Copy-Item .env.local-e2e.example .env.local-e2e
```

然后在本机编辑 `.env.local-e2e`，按模板要求设置数据库密码、JWT Secret、AES 加密密钥、E2E 测试身份和 DeepSeek API Key 等值。

不要将真实密钥写入本文档、源代码、Issue、聊天记录或提交日志；不要把整个 `.env.local-e2e` 文件贴到聊天中。

检查该文件是否被 Git 忽略：

```powershell
git check-ignore -v .env.local-e2e
```

只需确认 Git 忽略规则生效，不要用命令把密钥值输出到终端或日志。

## 7. Docker Desktop 代理与网络排障

本次开发机使用快加速（Clash Meta 内核）作为代理软件，HTTP 代理端口为 `7892`。代理端口和宿主机局域网 IP 可能因设备或软件配置不同而变化，以下 IP 仅是本次排障时观察到的示例，不应直接复制到其他机器。

### 7.1 检查本机代理端口

```powershell
Test-NetConnection 127.0.0.1 -Port 7892
Get-NetTCPConnection -LocalPort 7892 -State Listen
```

如果代理只监听 `127.0.0.1`，Docker Desktop 通过宿主机网络访问代理时可能无法连接。需要在代理软件中检查 Allow LAN / 局域网访问及监听地址设置。

### 7.2 检查宿主机局域网地址上的代理

先从本机网络配置中确认当前宿主机局域网 IP，再执行端口检查。不要假定 IP 永远是本次记录中的地址。

```powershell
Test-NetConnection <宿主机局域网IP> -Port 7892
```

也可以用真实 curl 测试代理访问 Docker Hub OAuth 地址：

```powershell
curl.exe -x http://127.0.0.1:7892 https://auth.docker.io/
```

如需从宿主机局域网地址测试，将代理地址替换为当前实际 IP：

```powershell
curl.exe -x http://<宿主机局域网IP>:7892 https://auth.docker.io/
```

本次排障中，上述本机代理和局域网代理测试曾返回 HTTP 200。这只证明对应的宿主机 curl 请求可经代理访问目标，不等于 Docker daemon 的镜像拉取链路已验证成功。

### 7.3 Docker Desktop 代理设置

在 Docker Desktop 的 Settings → Resources → Proxies 中检查 HTTP / HTTPS Proxy。当前代理软件允许 Docker 通过宿主机访问时，可使用：

```text
HTTP Proxy:  http://host.docker.internal:7892
HTTPS Proxy: http://host.docker.internal:7892
```

应用配置并重启 Docker Desktop。若代理软件没有开放局域网访问，或监听地址不允许来自 Docker Desktop 的连接，仍可能出现连接被拒绝。

### 7.4 验证 Docker 镜像拉取

```powershell
docker pull postgres:16-alpine
docker pull python:3.12-slim
```

如果镜像拉取失败，检查 Docker Desktop 是否实际采用代理配置，并结合代理软件监听地址、Allow LAN 和 Docker Desktop 日志继续排查。

本次曾遇到 Docker Hub OAuth Token 请求失败，错误表现为访问 `auth.docker.io:443` 连接失败。虽然宿主机通过代理执行 curl 曾成功，但当时 Docker 镜像拉取仍未得到稳定成功验证。不要将宿主机 curl 成功等同于 Docker 镜像拉取成功。

## 8. Compose 启动、API 检查与 E2E 验收

本节不重复 PR-05 的具体启动和验收命令。请按 [PR-05 本地真实 Provider E2E 环境](./PR-05-local-provider-e2e.md) 执行：

1. 准备 `.env.local-e2e`；Dev 还需准备 `backend/.env.dev`。
2. 使用 `scripts/switch-environment.ps1 -Environment dev|e2e` 切换环境。
3. 切换器自动检查 PostgreSQL、DB preflight、Alembic 和 Runtime ACL。
4. 检查 API Ready 与 Worker active heartbeat。
5. E2E 执行 `scripts/local_provider_e2e.py`。
6. 通过 Docker Compose 查看 API / Worker 容器日志；用 `-StopOnly` 停止应用但保留 PostgreSQL。

### 8.1 Windows PowerShell 的 curl 别名

Windows PowerShell 中的 `curl` 默认是 `Invoke-WebRequest` 的别名，并不是真正的 curl。直接使用类 Unix 参数（例如 `curl --fail ...`）可能出现参数绑定错误。

检查 API health endpoint 时，使用 PowerShell 原生命令：

```powershell
Invoke-WebRequest -Uri "http://127.0.0.1:8000/health/ready" -Method Get
```

或者明确调用 curl 可执行程序：

```powershell
curl.exe --fail http://127.0.0.1:8000/health/ready
```

需要只查看 HTTP 状态码时：

```powershell
(Invoke-WebRequest -Uri "http://127.0.0.1:8000/health/ready" -Method Get).StatusCode
```

后续文档中的 curl 命令在 Windows PowerShell 下也应使用 `curl.exe`，或改用对应的 PowerShell 命令。

## 9. 停止环境与数据卷保护

PR-05 Compose 环境的停止命令和清理边界以 E2E 文档为准。

普通 `docker compose down` 会停止并移除容器，但通常保留 named volume。带 `-v` 的清理命令会删除 Compose 管理的数据卷，可能造成 E2E 数据不可恢复。

**不要在未确认数据可删除前执行 `docker compose down -v`。** 尤其要确认当前目录、Compose 文件和项目名称，避免误删其他环境的数据卷。

## 10. 常见问题速查

| 现象 | 常见原因 | 检查方向 |
|---|---|---|
| `docker` 命令找不到 | Docker CLI 不在 PATH 或 Docker Desktop 未安装 | 检查安装状态、PATH 和终端会话 |
| 找不到 `.env.local-e2e` | 当前目录不是仓库根目录 | 先切换到项目根目录 |
| Docker Hub OAuth Token 失败 | Docker daemon 代理链路未打通 | 检查 Docker Desktop 代理、Allow LAN 和监听地址 |
| `host.docker.internal` 连接被拒绝 | 代理未监听可供 Docker 访问的地址 | 检查代理监听和局域网访问设置 |
| `curl --fail` 参数报错 | PowerShell 将 curl 解析为 Invoke-WebRequest | 使用 `curl.exe` 或 `Invoke-WebRequest` |
| API health 检查失败 | API 未启动、启动失败或端口映射异常 | 检查 Compose 服务状态及 API 日志 |
| 容器连接数据库失败 | 使用了错误的主机名或端口 | 容器间使用 `postgres:5432` |

## 11. 本次部署验证记录

### 已验证

- [x] Windows PostgreSQL 16.16 已安装。
- [x] PostgreSQL Windows 服务正常运行。
- [x] 本机开发数据库 `gametest_ai` 已创建。
- [x] 开发用户 `f` 的数据库 owner、CONNECT 和 CREATE 权限已验证。
- [x] Docker Desktop、Docker Engine 和 Compose 已安装。
- [x] Docker daemon 曾成功响应 `docker info` 检查。
- [x] 本机代理端口可访问。
- [x] 宿主机通过代理访问 Docker Hub OAuth 地址曾返回 HTTP 200。

### 尚待最终验证

- [ ] Docker Desktop 代理配置能够稳定支持 Docker 镜像拉取。
- [ ] 所需 Docker 镜像均成功拉取。
- [ ] Docker Compose E2E 环境完整启动。
- [ ] PostgreSQL 容器健康检查通过。
- [ ] Migrate 服务成功执行迁移。
- [ ] API health endpoint 返回成功。
- [ ] Worker 正常运行。
- [ ] `scripts/local_provider_e2e.py` 执行通过。

以上状态反映本文整理时已知的实际验证结果。未勾选项目不能视为已部署成功；完成验证后再更新本节。

## 12. 环境隔离原则

1. Dev、Test、E2E 分别使用 gametest_ai、gametest_ai_test、gametest_ai_e2e 三个独立 Database；均位于同一个本地 Docker PostgreSQL 实例。
2. Windows 宿主机访问 Docker PostgreSQL 使用 127.0.0.1:55432；Compose 容器间使用 postgres:5432。
3. Dev / Test / E2E 使用各自的连接变量和角色，不得把 DATABASE_URL 与 TEST_DATABASE_URL 指向同一数据库。
4. E2E 的 Runtime / Migrator / Owner 身份不得用于 Dev 或 Test；Dev 角色不得访问 E2E 数据库。
5. Windows 本机 PostgreSQL 是历史遗留实例，不是当前 Dev/Test/E2E 的连接目标；保留其数据，不在本次范围内迁移或清理。
6. 不提交 .env、.env.local-e2e 或任何真实密钥。
7. 不随意删除 Docker named volume；不得执行 docker compose down -v、docker volume prune 或删除 gametest-ai-local-e2e-pgdata。
8. 环境启动失败时先检查服务状态、日志和网络依赖，不通过删除数据卷或绕过迁移来解决问题。


## 13. Docker PostgreSQL 角色隔离设计（E2E 迁移准备）

> 状态：设计与只读盘点已完成；角色创建、对象所有权迁移、ACL 变更和应用连接切换均**尚未执行**。本节不得作为已完成部署记录。

### 13.1 当前 E2E 数据库基线

- Docker PostgreSQL：`gametest-ai-local-postgres-1`，PostgreSQL 16.16。
- 数据库：`gametest_ai_e2e`；现有登录角色：`gametest_e2e`。
- 数据库包含 34 张业务表和 `alembic_version`，当前 revision 为 `0016_auth_refresh_sessions`。
- 已盘点 11 个 public trigger functions、13 个启用的业务 Trigger、75 条已验证外键；无 Sequence。
- 旧 `gametest_e2e` 当前是 SUPERUSER / CREATEDB / CREATEROLE / LOGIN。迁移前不得直接降权或删除。
- 现有有效 ACL：数据库 PUBLIC 有 CONNECT、TEMPORARY；public Schema 的 PUBLIC 有 USAGE；表没有 PUBLIC 表级权限；11 个函数均对 PUBLIC 开放 EXECUTE。

### 13.2 目标角色分层

每个数据库使用独立角色组：

| 环境 | NOLOGIN Owner | LOGIN Migrator | LOGIN Runtime |
|---|---|---|---|
| Dev | `gametest_dev_owner` | `gametest_dev_migrator` | `gametest_dev` |
| Test | `gametest_test_owner` | `gametest_test_migrator` | `gametest_test` |
| E2E | `gametest_e2e_owner` | `gametest_e2e_migrator` | `gametest_e2e`（现有账号，待安全迁移后降权） |

`gametest_admin` 是集群管理身份；Owner 不允许 LOGIN。Migrator 通过显式成员关系获得 `SET ROLE` 能力，不继承 Owner 权限；Runtime 不得拥有数据库、Schema、表或函数对象，也不得创建角色或数据库。API 与 Worker 共用该环境 Runtime 身份。

### 13.3 数据库隔离

目标为同一 Docker PostgreSQL 实例中的三个独立数据库：gametest_ai（Dev）、gametest_ai_test（Test）、gametest_ai_e2e（现有 E2E）。gametest_ai_docker_test 属于 GitHub Actions CI Docker Worker recovery 专用数据库，不纳入本机三库。Windows 本机 PostgreSQL 仅作为历史遗留实例保留，不承担当前 Dev 连接。

### 13.4 E2E 迁移顺序与保护

1. 先备份并验证备份可读；停止所有 E2E 写入客户端；确认管理员可独立登录。
2. 创建并校验 Owner、Migrator 角色及受控成员关系。
3. 在维护数据库单独转移 E2E Database Owner；再在 E2E 数据库事务中迁移 public Schema、35 张表（含 Alembic 表）和 11 个函数的 Owner。
4. 对比表结构、函数定义、Trigger 定义/启用状态、外键和 Alembic revision。
5. 收紧 PUBLIC Database / Schema / Table / Function ACL，并按逐表矩阵授予 Runtime。
6. 以非超级用户验证 Migrator `SET ROLE`、Runtime 正反向权限；最后才降级旧 `gametest_e2e` 超级用户属性。
7. API / Worker 改用 Runtime 凭据，完成启动和 E2E 验收后再记录实施完成。

**数据保护：**不得执行 `docker compose down -v`、`docker volume prune` 或任何删除 E2E named volume 的操作。不得重建或清空 `gametest_ai_e2e`，不得改写现有 Alembic 历史。

### 13.5 当前状态

本次只读 ACL 盘点已完成；函数 ACL 查询确认 11 个函数均有 PUBLIC EXECUTE。角色初始化 SQL、E2E 迁移/回滚 SQL 仍处于待审查设计阶段。未创建角色、未更改 ACL、未迁移对象 Owner、未修改 Compose 凭据。后续实施每完成一个阶段，应立即更新本节状态和对应验收证据。


## 14. 数据库连接端点审计（2026-12-07）

本节为 2026-12-07 的数据库端点历史审计快照；API / Worker 运行位置已在后续统一运行时调整，当前以本文第 5 节及 PR-05 E2E 文档为准。本节核对 Docker Compose、GitHub Actions、应用配置、pytest 数据库校验和 Alembic 连接方式。结论：**本地 Docker 宿主机端口 55432 与 GitHub Actions Runner 端口 5432 不一致是预期设计，不需要为了统一数字而修改端口。**

### 14.1 端口与执行位置矩阵

| 环境 / 工作流 | 执行进程所在位置 | Host | Port | Database | 说明 |
|---|---|---|---:|---|---|
| 本地 Docker Dev（Windows 宿主机） | Windows 宿主机 | 127.0.0.1 | 55432 | gametest_ai | 当前本地开发数据库 |
| 本地 Docker E2E（宿主机访问） | Windows 宿主机 | 127.0.0.1 | 55432 | gametest_ai_e2e | Compose 映射 55432:5432 |
| 本地 E2E API / Worker（Compose 容器） | Docker Compose | postgres | 5432 | gametest_ai_e2e | API 固定映射到宿主机 8000；容器间使用 Compose DNS |
| GitHub Backend CI | GitHub Actions Runner | localhost | 5432 | gametest_ai | 空库 Alembic upgrade / check |
| GitHub Backend CI pytest | GitHub Actions Runner | localhost | 5432 | gametest_ai_test | TEST_DATABASE_URL 专用测试库 |
| GitHub Backend CI Docker Worker recovery | GitHub Actions Runner / Docker host network | localhost | 5432 | gametest_ai_docker_test | 独立 Docker Worker 恢复验收库 |
| GitHub Worker Docker Soak | GitHub Actions Runner / Docker host network | localhost | 5432 | gametest_ai_test | 独立 Workflow 的专用 PostgreSQL Service |
| GitHub PostgreSQL Role Isolation Drill | GitHub Actions Runner | 127.0.0.1 | 5432 | gametest_ai_e2e | 专项创建数据库并执行角色 / ACL 前向与回滚演练 |

**解释：**GitHub Actions 的 PostgreSQL Service 运行在独立 Runner 环境中，端口映射到 Runner 的 5432；它不会连接开发者 Windows 的 PostgreSQL，也不会占用开发者本机的 5432 或 55432。Docker Compose 的 55432:5432 左侧是宿主机映射端口，右侧是容器监听端口；容器内部始终连接 postgres:5432。两套端口数字无需相同。

### 14.2 配置来源核对

- docker-compose.local-e2e.yml：通过 LOCAL_E2E_POSTGRES_PORT 控制宿主机映射端口，默认 55432；PostgreSQL 容器内部固定 5432；API / Worker / Migrator 的连接地址使用 postgres:5432。
- .env.local-e2e.example：默认 LOCAL_E2E_POSTGRES_PORT=55432、LOCAL_E2E_POSTGRES_DB=gametest_ai_e2e。真实密码和密钥只存在本机未跟踪的 .env.local-e2e，本次审计没有读取或记录该私有文件。
- .github/workflows/backend-ci.yml：PostgreSQL Service 映射 5432；分别使用 gametest_ai（空库迁移）、gametest_ai_test（pytest）和 gametest_ai_docker_test（Docker Worker recovery）隔离目标。
- .github/workflows/worker-docker-soak.yml：独立 PostgreSQL Service 映射 5432，连接 gametest_ai_test。
- .github/workflows/postgres-e2e-role-isolation.yml：独立 PostgreSQL 16.16 Service 映射 5432，专项创建 gametest_ai_e2e 并验证 Alembic 0016、Runtime / Migrator 权限及回滚。
- backend/app/core/config.py：应用连接从 DATABASE_URL 读取；backend/app/infrastructure/db/session.py 使用该 URL 创建 SQLAlchemy AsyncEngine。
- backend/alembic/env.py：Alembic 同样从 Settings 的 DATABASE_URL 读取连接，并可应用 DATABASE_MIGRATION_ROLE；backend/alembic.ini 中的 localhost/unused 是占位 URL，不是运行时连接目标。
- backend/tests/db_config.py：pytest 集成测试必须显式提供 TEST_DATABASE_URL，驱动必须是 postgresql+asyncpg，数据库名必须以 _test 结尾。

### 14.3 必须保持的数据库隔离边界

1. 本地 Docker Dev gametest_ai、Test gametest_ai_test、E2E gametest_ai_e2e 是不同用途的独立数据库；CI 专用 gametest_ai_docker_test 不属于本机三库。
2. **不要将 TEST_DATABASE_URL 指向 gametest_ai_e2e。** 该数据库名不满足 get_test_database_url() 的 _test 校验；E2E 数据库也承载独立角色 / ACL 和真实 Provider 验收数据。
3. 从 Windows 宿主机运行 Dev API、Alembic 或 pytest 时，访问本地 Docker PostgreSQL 使用 127.0.0.1:55432；从 Compose 网络中的容器运行时使用 postgres:5432。不可把 postgres:5432 当作 Windows 宿主机地址，也不可在容器间使用宿主机映射端口 55432。
4. Alembic 执行目标由当前进程的 DATABASE_URL 决定。执行迁移前应确认目标数据库名、Host、Port 和迁移角色，不能仅凭当前工作目录或 alembic.ini 判断目标。
5. 不要为消除端口数字差异而修改 CI Service 映射、Compose 映射、数据库名或角色。端口一致并不能替代数据库隔离。

### 14.4 本机运行前的无密码连接目标自检

在 Windows PowerShell 的 backend 目录中，可用以下命令只输出连接目标，不打印用户名或密码：

~~~powershell
@'
import os
from sqlalchemy.engine import make_url
from app.core.config import get_settings

database_url = get_settings().database_url.get_secret_value()
for name, value in (
    ("DATABASE_URL (effective Settings: process env or APP_SETTINGS_FILE)", database_url),
    ("TEST_DATABASE_URL (process environment)", os.environ.get("TEST_DATABASE_URL")),
):
    if not value:
        print(f"{name}: NOT SET")
        continue
    url = make_url(value)
    print(
        f"{name}: driver={url.drivername}, host={url.host}, "
        f"port={url.port}, database={url.database}"
    )
'@ | .\.venv\Scripts\python.exe -
~~~

核对结果时：
- TEST_DATABASE_URL 必须显示 postgresql+asyncpg，数据库名以 _test 结尾。
- 当前本地 Dev、Test、E2E 均应连接 Docker PostgreSQL，Windows 宿主机侧使用 127.0.0.1:55432；按用途选择对应 Database。
- TEST_DATABASE_URL 必须指向专用 _test 数据库 gametest_ai_test，不能使用 Dev 或 E2E。
- 不要把完整 URL、密码或 .env 内容粘贴到聊天、CI 日志或提交记录。

### 14.5 审计结论与未覆盖范围

- **端口映射：PASS（静态配置审计）**。本机 Docker 55432 → 容器 5432；GitHub Actions Runner 5432 → PostgreSQL Service 5432；Compose 内部服务统一连接 postgres:5432，配置相互一致。
- **应用与迁移连接来源：PASS（静态代码审计）**。应用和 Alembic 均从 Settings / DATABASE_URL 取连接；Alembic INI 的占位 URL 不会覆盖运行时配置。
- **pytest 测试库保护：PASS（静态代码审计）**。get_test_database_url() 强制要求 TEST_DATABASE_URL、postgresql+asyncpg 和 _test 数据库后缀。
- **本机私有环境变量：未验证**。仓库不跟踪的 .env、.env.local-e2e 及当前 PowerShell 会话变量无法从 GitHub 读取；需要在本机运行 14.4 的只输出目标信息自检，才能确认当前实际连接目标。
- **真实连接与迁移：本次未执行**。本次没有连接、修改或迁移任何数据库，没有更改端口、凭据、角色、ACL 或数据卷；本记录属于 GitHub 配置静态审计，不是 PostgreSQL 连通性 / Migration 执行证据。

**最终判断：无需统一 GitHub CI 与本地 Docker 的端口。该历史章节的 14.4 自检已由后续 Dev / Test / E2E 三库设计与实施步骤承接；当前 Dev 数据库实施以第 15 节和 `backend/scripts/postgres/dev/README.md` 为准。**


## 15. 本地 Docker PostgreSQL Dev / Test / E2E 三库设计（2026-12-07）

> **设计与脚本状态：目标架构已明确；Dev 专属建库 / 角色 / Owner / Runtime ACL SQL 已提交至 `backend/scripts/postgres/dev/` 并完成静态审查，但尚未在数据库执行。Dev / Test 数据库、角色和权限的实际状态以本机执行结果为准；本阶段未修改 Compose、.env 或任何数据库。** 本节是当前本地数据库拓扑的权威设计，若与本文早期历史部署记录存在冲突，以本节为准。历史 Windows PostgreSQL 不做数据迁移或清理。

### 15.1 总体拓扑

本地只运行一个 PostgreSQL 16 Docker 实例，复用现有 `gametest-ai-local-e2e-pgdata` named volume（Compose 中声明为 `external: true`，不由项目创建或删除）和宿主机端口映射 127.0.0.1:55432 -> postgres:5432。在该实例中建立三个逻辑隔离数据库：

| 环境 | Database | 目的 | 当前状态 |
|---|---|---|---|
| Dev | gametest_ai | 日常开发、手动调试、API / Worker 联调 | 设计已确定，待创建 / 配置 |
| Test | gametest_ai_test | pytest 集成测试和迁移测试 | 命名及用途已确定；本机 Docker 实例是否存在、角色权限未核实 |
| E2E | gametest_ai_e2e | PR-05 / Local Provider E2E，严格角色隔离 | 已存在；E2E 专属角色隔离已实施 |

gametest_ai_docker_test 仅供 GitHub Actions Docker Worker recovery workflow 使用，不纳入本机三库；CI 自身的 PostgreSQL Service 是临时独立实例，不连接开发者本机 Docker。

三库共享 PostgreSQL Server 进程和 named volume，但分别拥有独立 Database ACL、Schema、对象、迁移版本和角色授权。该方案提供数据库级逻辑隔离，不等价于独立 PostgreSQL Server 的资源隔离，也不能抵御集群管理员或超级用户的跨库操作。

### 15.2 Dev 数据库身份模型

Dev 使用与 E2E 一致的 Owner / Migrator / Runtime 分层原则，但采用完全独立的角色名：

| 角色 | 类型 | 职责 |
|---|---|---|
| gametest_dev_owner | NOLOGIN | Dev Database、public Schema、迁移对象和函数的所有者 |
| gametest_dev_migrator | LOGIN / NOINHERIT | 执行 Alembic；仅通过显式成员关系获得 SET ROLE gametest_dev_owner 能力 |
| gametest_dev | LOGIN / NOINHERIT | 本地 API / Worker 日常运行身份 |

约束：

- Dev Runtime 不得是 SUPERUSER、CREATEDB、CREATEROLE，不得拥有 Schema / 表 / 函数，不得拥有 Owner 或 Migrator 的成员关系。
- Dev Migrator 不得自动继承 Owner 权限；只允许在执行迁移时显式 SET ROLE。
- Owner 不允许 LOGIN。集群维护操作由现有独立恢复管理员 gametest_admin 执行。
- Dev Runtime 只获得应用运行所需的 CONNECT、Schema USAGE、逐表 DML、必要 Sequence 权限及明确列入 allowlist 的函数 EXECUTE；不得获得 CREATE、TRUNCATE、REFERENCES、TRIGGER、对象所有权或 Alembic 表写权限。最终表 / 函数 allowlist 必须根据当前 ORM 模型、业务 SQL 和触发器依赖生成并验证，不凭空复制 E2E 的表清单。
- Dev 与 E2E 角色绝不共享；Dev Runtime / Migrator 对 gametest_ai_e2e 不授予 CONNECT。

### 15.3 连接变量与迁移运行规则

| 场景 | URL 中的数据库身份 | 环境变量 |
|---|---|---|
| 本地 API / Worker | gametest_dev Runtime | DATABASE_URL |
| Dev Alembic migration | gametest_dev_migrator | 临时覆盖 DATABASE_URL，并设置 DATABASE_MIGRATION_ROLE=gametest_dev_owner |
| pytest | 独立 Test 身份，目标 gametest_ai_test | TEST_DATABASE_URL |
| E2E Compose API / Worker | gametest_e2e Runtime | E2E Compose 内部的 DATABASE_URL |
| E2E Compose migration | gametest_e2e_migrator + gametest_e2e_owner | E2E Compose 内部的 DATABASE_URL + DATABASE_MIGRATION_ROLE |

应用配置和 Alembic 都从显式 DATABASE_URL 读取连接。统一切换脚本将 Dev / E2E Runtime URL 与 Migration URL 分别注入对应 Compose 服务；API / Worker 只获得 Runtime 身份，Migration 容器才获得 Migrator URL 和 Owner role。禁止把 Migrator URL 注入 API / Worker。

建议的目标格式（仅示意，不含真实密码）：

- Dev Runtime：postgresql+asyncpg://gametest_dev:<secret>@127.0.0.1:55432/gametest_ai
- Dev Migrator：postgresql+asyncpg://gametest_dev_migrator:<secret>@127.0.0.1:55432/gametest_ai
- Test：postgresql+asyncpg://<test-role>:<secret>@127.0.0.1:55432/gametest_ai_test

### 15.4 Test 数据库边界（待单独核验）

Test 数据库必须满足现有 backend/tests/db_config.py 的强制约束：TEST_DATABASE_URL 必须使用 postgresql+asyncpg，且数据库名以 _test 结尾。目标名称固定为 gametest_ai_test。

CI 当前在临时 PostgreSQL Service 中使用测试专用数据库，并在测试前执行 Alembic upgrade；CI 的超级用户连接不能直接作为本机 Test 角色设计的依据。实施本机 Test 角色前，必须审查 pytest 对建表、迁移、TRUNCATE、Sequence、函数和测试夹具的真实权限需求，再决定 Test Owner / Migrator / Runner 的最小权限模型。不得直接将 Dev Runtime 或 E2E Runtime 用作 Test 账号，也不得把 Test URL 指向 E2E。

### 15.5 创建和启用顺序（本节不授权直接执行）

1. 只读盘点现有 Docker PostgreSQL 实例、数据库、角色、数据库 Owner、ACL、Alembic revision；确认当前 E2E 数据库及其命名卷不受影响。
2. 确认最近一次 E2E 备份和隔离恢复验证证据仍有效；任何写入前先评估备份增量和恢复风险。
3. 先审查并形成 Dev 专属、可重复执行且带断言的数据库 / 角色 / Owner / ACL SQL；不得复用或重跑 E2E 的角色迁移脚本。
4. 由 gametest_admin 创建 gametest_ai 和 Dev 专属角色；设置数据库 Owner、Schema / 对象 Owner、Migrator 成员关系和 Runtime ACL。
5. 使用新鲜 TCP 登录分别验证 Runtime 与 Migrator；验证 Migrator SET ROLE，并验证 Runtime 对 DDL、Alembic 表、E2E 数据库的拒绝权限。
6. 用 Dev Migrator 执行 Alembic upgrade / check；再以 Dev Runtime 启动 API / Worker，确认 SQLAlchemy 身份为 session_user=current_user=gametest_dev 且 current_database()=gametest_ai。
7. 单独完成 Test 权限模型和数据库初始化；最后更新 .env / 本地运行文档并进行 Dev、Test、E2E 三环境连接冒烟。

### 15.6 明确禁止事项

- 不创建第二个 PostgreSQL Docker 容器，不新建 gametest_ai_dev 或第三套命名体系；Dev 数据库名称沿用现有计划中的 gametest_ai。
- 不修改、重建、清空或恢复覆盖 gametest_ai_e2e；不删除现有 Docker named volume。
- 不执行 docker compose down -v、docker volume prune 或删除 PostgreSQL 数据目录。
- 不把 gametest_ai_test、gametest_ai_e2e 当作 Dev；不把 Dev 当作 pytest 测试库。
- 不在 Dev 建库设计阶段顺带执行角色创建、数据库创建、迁移或 ACL 写入。
- 不把真实密码写入 Git、文档或聊天记录。

### 15.7 本阶段结论

Dev 数据库正式定义为现有 Docker PostgreSQL 实例中的 gametest_ai，宿主机入口为 127.0.0.1:55432，运行角色为 gametest_dev，迁移角色为 gametest_dev_migrator，对象 Owner 为 gametest_dev_owner。本次只完成设计与文档同步；尚未创建数据库、角色、SQL 脚本或修改连接配置。下一阶段先做 Dev/Test 现状只读盘点和权限需求审查，再编写可审计的 Dev 初始化 / ACL 脚本。

## 16. Dev Runtime 权限需求审查（2026-12-07）

> **审查状态：代码 / 迁移 / 现有 E2E ACL 静态审查完成；Dev 数据库尚不存在，未执行任何数据库写操作。** 本节形成 Dev 初始化 SQL 的权限设计依据。真实 Dev 登录验收仍须在数据库创建后完成。

### 16.1 审查范围与证据

本次审查核对了：

- SQLAlchemy AsyncEngine / AsyncSession 创建入口：`backend/app/infrastructure/db/session.py`。
- 全量 ORM Metadata 导入入口：`backend/app/infrastructure/db/models.py`。
- Alembic 连接及迁移身份切换：`backend/alembic/env.py`。
- 当前全部迁移链：`backend/alembic/versions/0001_*.py` 至 `0016_auth_refresh_sessions.py`。
- E2E 现行逐表 Runtime ACL 与目录断言：`backend/scripts/postgres/e2e/04_apply_runtime_acl.sql`、`05_verify_catalog.sql`。
- pytest 测试数据库 URL 防护：`backend/tests/db_config.py`。

运行时连接由 Settings 的 `DATABASE_URL` 创建 AsyncEngine；Alembic 也读取该 URL，并在配置 `DATABASE_MIGRATION_ROLE` 时执行显式 `SET ROLE`。因此 Dev 应维持 Runtime URL 与 Migrator URL 分离，不能将 Migrator 凭据放入 API / Worker 的常驻配置。

### 16.2 Dev 目标权限主体

| 主体 | 数据库权限 | Schema / 对象权限 | 禁止事项 |
|---|---|---|---|
| `gametest_dev_owner` | Dev 数据库 Owner | public Schema、业务对象、函数和 Trigger Owner | NOLOGIN |
| `gametest_dev_migrator` | CONNECT；通过角色成员关系可显式 SET ROLE | 未切换前不直接拥有业务对象权限 | NOINHERIT；不得作为 API / Worker 身份 |
| `gametest_dev` | CONNECT | public USAGE；按 16.3 逐表授予 | 不得 CREATE / TEMP / TRUNCATE / REFERENCES / TRIGGER；不得拥有对象或获得 Owner / Migrator 成员关系 |

Migrator 的成员关系只用于显式切换 Owner。Alembic 执行后应 RESET ROLE；API / Worker 始终以 `gametest_dev` 连接。

### 16.3 Runtime 逐表授权基线

现有 E2E ACL 已针对 33 张业务表建立逐表权限矩阵。Dev 与 E2E 运行同一套 API / Worker 代码，因此将该矩阵作为 Dev Runtime 的初始授权基线；这不是给 Runtime 全库 DML，也不是授予所有表相同权限。

| 授权范围 | 表 |
|---|---|
| SELECT | `users`, `roles`, `permissions`, `role_permissions`, `ai_provider_catalog` |
| SELECT, INSERT | `organizations`, `memberships`, `requirement_documents`, `requirement_document_versions`, `requirement_questions`, `question_resolution_events`, `prompt_versions`, `ai_task_events`, `test_point_versions`, `test_point_snapshots`, `test_case_versions` |
| SELECT, INSERT, UPDATE | `user_sessions`, `projects`, `requirement_analyses`, `ai_provider_configs`, `ai_model_configs`, `prompt_templates`, `ai_tasks`, `ai_task_attempts`, `outbox_events`, `ai_worker_heartbeats`, `stored_files`, `test_point_generation_batches`, `test_points`, `test_case_generation_batches`, `test_case_generation_items`, `test_cases` |
| SELECT, INSERT, DELETE | `idempotency_records` |

合计 33 张业务表。Runtime 不得获得未列出的表权限；尤其不得获得 UPDATE / DELETE 历史版本、事件和快照表的权限，也不得获得物理删除其他业务实体的权限。表名或权限矩阵发生变化时，必须同步更新 ACL 脚本及目录断言。

### 16.4 Sequence、函数和 Trigger

- **Sequence：不需要 Runtime 权限。** 当前迁移的业务主键采用 UUID；E2E 当前对象目录也没有 Sequence。Dev 初始化后仍须以目录查询验证不存在新 Sequence；若未来迁移引入 Sequence，必须先审查使用点，再单独列入授权矩阵，不能自动授予 ALL SEQUENCES。
- **直接函数 EXECUTE：不需要 Runtime 权限。** 现有 E2E 运行时 ACL 明确不授予业务函数 EXECUTE；现有 11 个 public Trigger Functions 由表上的 Trigger 调用。Trigger 执行不要求 DML 调用者另行拥有 Trigger Function 的直接 EXECUTE 权限。
- **PUBLIC 函数默认权限：必须撤销。** 初始化时应以 `gametest_dev_owner` 为目标执行 `ALTER DEFAULT PRIVILEGES FOR ROLE gametest_dev_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC`，并对已存在函数撤销 PUBLIC EXECUTE。不能把函数 EXECUTE 误授予 Runtime 来“修复”Trigger。
- **Trigger / Function Owner：** 迁移创建的函数与 Trigger 应归 `gametest_dev_owner` 所有。Runtime 仅通过获准表上的 DML 触发数据库约束和 Trigger，不拥有函数、不能创建 Trigger、不能修改函数定义。
- 当前 E2E 迁移目录记录 11 个业务 Trigger Functions、13 个启用的业务 Trigger；Dev fresh migration 完成后应核对函数定义、Trigger 数量、定义与启用状态，不得只核对数量。

### 16.5 Schema、Database 与 Alembic 权限

Dev Runtime 最终应满足：

- Database：仅 CONNECT；不得 CREATE、TEMP。
- Schema `public`：仅 USAGE；不得 CREATE。
- Tables：仅 16.3 列出的逐表 DML。
- Sequences：无直接权限。
- Functions：无直接 EXECUTE。
- `alembic_version`：无 SELECT / INSERT / UPDATE / DELETE。
- Ownership：不拥有 Database、Schema、Table、Sequence、Function 或 Trigger。
- Role membership：不属于 Owner / Migrator 或其他能扩大权限的角色。
- 不允许 TRUNCATE、REFERENCES、TRIGGER 等表级额外权限。

Migrator 在连接后通过 `DATABASE_MIGRATION_ROLE=gametest_dev_owner` 显式 SET ROLE，迁移对象和 `alembic_version` 由 Owner 创建和拥有。Migrator 的连接凭据不得作为 API / Worker 的运行凭据。

### 16.6 迁移后的 ACL 漂移控制

当前 E2E 采用显式逐表授权和目录断言。Dev 应保持同样的 fail-closed 原则：

1. 在首次 fresh migration **之前**，先为 `gametest_dev_owner` 配置函数默认权限（撤销 PUBLIC EXECUTE），避免迁移新建函数时短暂留下 PUBLIC 执行权；随后由 Migrator 执行 fresh migration。迁移完成后，再撤销现存函数的 PUBLIC EXECUTE 并应用 Dev Runtime 逐表 ACL。
2. 不给未来所有新表设置宽泛的默认 DML 授权；新增表默认不向 Runtime 开放。
3. 每次引入新表或改变表访问方式时，必须审查 API / Worker 使用点，更新 ACL allowlist、验证断言和本节文档。
4. 每次迁移后运行 ACL drift 检查；新表未纳入 allowlist 时，Runtime 应默认无权限，验证应明确报告待审查对象。
5. 保留 Owner 对未来对象的默认 Owner 行为；对函数维持 PUBLIC EXECUTE 默认撤销。

### 16.7 审查结论与未覆盖事项

- **连接身份分离：PASS（静态代码审查）**。应用与 Alembic 均从 Settings 的 DATABASE_URL 读取连接；Alembic 支持显式 SET ROLE。
- **33 张业务表逐表授权：PASS（现有 E2E ACL 基线）**。Dev 可将现有矩阵作为初始基线，创建后仍需用 Dev Runtime 实际运行 API / Worker 与集成场景验证。
- **Sequence：当前不需要授权（迁移静态审查 + E2E 目录基线）**。Dev 创建后需再做目录确认。
- **函数 EXECUTE：当前不需要 Runtime 直接授权（E2E ACL / Trigger 设计）**。PUBLIC 默认 EXECUTE 必须撤销。
- **Owner / Migrator / Runtime：PASS（设计与 Alembic 机制匹配）**。实际角色成员关系和 SET ROLE 仍待 Dev 建库后验证。
- **Dev 数据库实测：未执行**。本次没有创建数据库或角色，没有运行迁移，没有改动 ACL、Compose、环境变量或 Docker volume。
- **运行时完整覆盖：待验证**。本次静态审查不能替代 Dev API / Worker 的真实连接和业务操作验证；未来新增模块、脚本或后台任务若直接访问数据库，必须纳入权限审查。

**结论：Dev Runtime 的初始最小权限矩阵已明确，可进入 Dev 初始化 SQL 编写阶段。下一步先形成带前置断言、Owner/Migrator/Runtime 分离、33 表逐表授权、PUBLIC 函数默认权限撤销和 ACL 目录验证的独立脚本；在备份与恢复证据核查、用户授权之前，不执行数据库写操作。**

## 17. Dev 数据库初始化 SQL 与可执行性审查（2026-12-07）

> **状态：脚本已形成并完成静态审查；未在本机 Docker PostgreSQL 执行。** 当前 `gametest_ai` 和三个 Dev 角色仍不存在。本节不构成数据库写入授权。

### 17.1 已形成的脚本文件

新增目录 `backend/scripts/postgres/dev/`：

| 文件 | 用途 | 是否写数据库 |
|---|---|---|
| `README.md` | 前置条件、执行顺序、密码设置和停止规则 | 否 |
| `01_preflight.sql` | 只读检查管理员身份、E2E Owner、目标 DB / 角色冲突 | 否 |
| `02_create_roles.sql` | 创建 Owner / Migrator / Runtime，授予显式 SET ROLE 成员关系 | 是 |
| `03_create_database.sql` | 创建 `gametest_ai` 并指定 Owner | 是 |
| `04_configure_owner_defaults.sql` | public Schema Owner、DB / Schema ACL、撤销函数 PUBLIC 默认 EXECUTE | 是 |
| `05_apply_runtime_acl.sql` | Alembic 完成后应用 33 张表逐表 Runtime ACL | 是 |
| `06_verify_catalog.sql` | 只读验证角色、DB / Schema / 表 / 函数 ACL、Owner、FK、Trigger 和 revision | 否 |

所有文件已提交到 `refactor/v2.0.0-architecture`。脚本使用 `psql -X -v ON_ERROR_STOP=1`，并在关键步骤加入目标数据库、执行身份、Owner、角色属性和对象目录断言。写入脚本不包含密码；Migrator / Runtime 密码通过交互式 `psql \\password` 单独设置。

### 17.2 执行顺序与迁移身份

1. 以 `gametest_admin` 连接维护库 `postgres`，执行只读 `01_preflight.sql`，必须看到 `DEV_PREFLIGHT_PASS`。
2. 获得明确执行授权并确认备份 / 恢复证据有效后，执行 `02_create_roles.sql`。
3. 交互式设置 `gametest_dev_migrator` 和 `gametest_dev` 密码；Owner 保持 NOLOGIN。
4. 执行 `03_create_database.sql`。
5. 以管理员连接 `gametest_ai` 执行 `04_configure_owner_defaults.sql`。该脚本将 fresh PostgreSQL 16 的 `public` Schema Owner 显式转为 `gametest_dev_owner`，并在 Alembic 创建函数前撤销 Owner 的函数 PUBLIC 默认 EXECUTE。
6. 以 Migrator 连接执行 Alembic，设置 `DATABASE_MIGRATION_ROLE=gametest_dev_owner`；迁移创建的对象和 `alembic_version` 必须属于 Owner。
7. 迁移到 `0016_auth_refresh_sessions` 后，以管理员执行 `05_apply_runtime_acl.sql` 和只读 `06_verify_catalog.sql`。
8. 最后使用独立、新鲜的 TCP 连接分别验证 Runtime 与 Migrator；超级用户目录检查不能替代真实 Runtime 验收。

### 17.3 静态可执行性审查发现与修正

- **CREATE DATABASE 不能在事务块中执行。** 已单独放入 `03_create_database.sql`，前置 DO 断言结束后再执行 CREATE DATABASE。
- **fresh PostgreSQL 16 的 public Schema Owner 不能假定已是应用 Owner。** `04_configure_owner_defaults.sql` 先接受预期的 `pg_database_owner` / `gametest_dev_owner` 初始状态，再显式 ALTER SCHEMA OWNER；随后才运行默认权限配置。
- **函数默认 PUBLIC EXECUTE 必须在迁移前撤销。** 该操作位于 `04_configure_owner_defaults.sql`，而现有函数 ACL 的 PUBLIC 撤销位于迁移后的 `05_apply_runtime_acl.sql`。
- **Runtime ACL 采用 fail-closed。** 只授权经审查的 33 张业务表；Alembic 表无 Runtime 权限；出现额外普通表、Sequence、PUBLIC relation / function ACL 或权限漂移时，脚本报错。
- **Migrator 仅显式 SET ROLE。** 角色为 NOINHERIT，成员关系使用 PostgreSQL 16 的 `INHERIT FALSE, SET TRUE, ADMIN FALSE` 选项；Runtime 不加入任何角色。
- **角色创建具备事务原子性。** `02_create_roles.sql` 将三个角色和成员关系放在同一事务中；`01_preflight.sql` 明确限制 PostgreSQL 16，避免在不支持成员关系选项的版本上执行。
- **目录验收覆盖跨库隔离和 Migrator 未切换状态。** `06_verify_catalog.sql` 检查 Dev Runtime / Migrator 均不能 CONNECT E2E、Migrator 未 SET ROLE 前无业务表 DML / 函数 EXECUTE，并检查 Owner / Migrator 成员关系没有额外扩张。
- **授权矩阵一致性已做静态比对。** `05_apply_runtime_acl.sql` 与 `06_verify_catalog.sql` 均包含相同的 33 张业务表及相同 SELECT / INSERT / UPDATE / DELETE 组合；脚本未通过本机 PostgreSQL 实际执行。
- **脚本不提供自动 DROP / 重建回滚。** 任一步骤失败必须停止并保留现场，禁止通过删库、重建或删除 named volume 处理。

### 17.4 尚未验证的内容与执行 Gate

本轮只有 GitHub 文件静态审查，无法从 GitHub 执行或证明用户 Windows Docker PostgreSQL 上的实际 SQL 语义和认证行为。以下事项仍未完成：

- [ ] 在与目标 PostgreSQL 16.16 相同的隔离验证环境中执行 SQL 语法 / 顺序演练。
- [ ] 确认 `gametest_admin` 的交互式 psql 密码设置流程可用；不输出或记录密码。
- [ ] 确认 Alembic 使用 Migrator 登录后能 SET ROLE Owner，且全部对象 Owner 正确。
- [ ] 确认 33 表权限矩阵与 API / Worker 真实 SQL 路径一致。
- [ ] 使用 Runtime TCP 登录验证允许的 DML 成功、DDL / TRUNCATE / Alembic 表 / Function EXECUTE / Sequence / E2E CONNECT 均被拒绝。
- [ ] 使用 Migrator TCP 登录验证未 SET ROLE 前不具备业务对象 DML / DDL 权限，SET ROLE 后迁移成功。
- [ ] 完成 Dev API / Worker smoke 后再确认最终权限矩阵。

**当前 Gate：脚本文件已提交，但数据库执行 Gate 仍关闭。** 在备份 / 恢复安全核查完成并取得明确授权之前，不执行 `02_create_roles.sql`、`03_create_database.sql`、`04_configure_owner_defaults.sql`、Alembic 或任何 ACL 写入。


## 18. E2E 备份时间点与权限恢复核查（2026-12-07）

> **结论：本次恢复演练的 ACL 差异由备份时间点早于 Runtime ACL 收紧造成，不应据此认定 pg_restore 丢失了归档中已有的权限。** 该历史归档不能代表当前 E2E 数据库的权限安全状态。

### 18.1 历史备份证据

- 归档：`artifacts/postgres-e2e/backups/gametest_ai_e2e-20261207-151138.dump`
- 备份时间：2026-12-07 15:11:38 UTC。
- 大小：166,642 bytes。
- SHA256：`06334708DC81000C1F53768D25D05C0B18A44CDE5B93D4D29DC8F45FE99D8182`。
- TOC：299 entries，PostgreSQL 16.16 / pg_dump 16.16，Custom format。
- 操作者确认：这份备份生成时使用的对象 Owner 名称为 `gametest_e2e`；备份生成之后，源库对象 Owner 名称才改为 `postgres`。因此归档中的 `OWNER TO gametest_e2e` 与当前源库 Owner 不同是时间点差异，不是恢复损坏证据。

### 18.2 ACL 差异及根因

备份之后，原始 `gametest_ai_e2e` 才完成 Runtime ACL 收紧：撤销 PUBLIC Database / Schema / Function 权限，并按 33 张业务表的矩阵授权 Runtime。故该历史备份早于上述安全变更。

对归档执行 `pg_restore --schema-only` 后，输出包含对象 Owner 语句，但未检出 `GRANT`、`REVOKE` 或 `ALTER DEFAULT PRIVILEGES` 语句；TOC 清单也未显示独立 ACL / DEFAULT ACL 项目。该证据与“备份生成时 ACL 收紧尚未实施”的时间线一致。不能把这次差异归咎于 pg_restore 未应用归档中已有的 ACL。

恢复演练库的只读 ACL 查询结果：

- public Schema ACL 展开显示 PUBLIC USAGE；`pg_database_owner` 有 CREATE / USAGE。
- 34 张普通表均只显示对象 Owner `postgres` 的默认所有者权限；没有 `gametest_e2e` 的 Runtime DML 授权。
- 无 Sequence。
- 11 个 public functions 均显示 PUBLIC EXECUTE 和 Owner EXECUTE。

与当前源库此前的 ACL 核查相比，恢复库不具备当前 Runtime 逐表 DML allowlist，且 Schema PUBLIC USAGE / Function PUBLIC EXECUTE 未按当前策略撤销。

### 18.3 本次恢复演练的正确解释

本次历史备份恢复通过了归档可读性、34 张普通表、11 个 public functions、75/75 validated FKs、13 个启用的业务 Trigger 和 Alembic revision `0016_auth_refresh_sessions` 检查。这些结果只证明该历史快照的结构 / 数据可恢复，不证明它包含备份之后实施的 ACL 安全状态。

因此：
- 历史结果保留为 **结构与数据恢复演练 PASS**。
- **当前权限模型恢复验收 NOT PASS / NOT REPRESENTATIVE**，因为备份早于 ACL 收紧。
- 不得将该历史恢复演练描述为当前 ACL 的恢复验证，也不得据此断言 pg_restore 有 ACL 回归缺陷。
- 原始 E2E 数据库和现有恢复演练库在本次核查中均未被修改。

### 18.4 后续备份 / 恢复要求

下一份代表当前安全状态的备份，必须在源库 ACL 收紧完成之后生成，并同时保留可审查的权限基线证据。恢复验收应分开检查：

1. 数据库级 Owner 与连接权限。
2. public Schema Owner / ACL。
3. 34 张表（含 `alembic_version`）Owner 与逐表 ACL，明确 33 张业务表 Runtime allowlist、Alembic 表无 Runtime 权限。
4. Sequence 数量及 ACL（当前基线为 0）。
5. 11 个函数 Owner、PUBLIC EXECUTE 撤销和 Owner 的默认函数 ACL。
6. 角色属性、成员关系及 Runtime / Migrator 跨库 CONNECT 隔离。

备份脚本应在备份后生成并保存只读 ACL manifest；恢复脚本应将结构 / 数据检查与 ACL 检查分别报告，缺少 manifest 或 ACL 对比不通过时不得输出“完整恢复 PASS”。不要通过在旧恢复库上临时补 GRANT 来伪造历史备份曾包含当前 ACL 的证据。

### 18.5 安全边界与未完成项

- 当前历史 dump 与 TOC 位于工作站；Docker named volume 和工作站备份仍处于同一主机故障域，独立存储副本尚无证据。
- API / Worker 在此前现场核查时仍运行；单次 `pg_stat_activity` 无活动事务不等于持续停写。
- 本节记录的是只读调查结论；没有重新生成备份、重新执行恢复、修改源库或恢复库 ACL、删除数据库 / volume，亦未更改应用配置。
- Dev 数据库初始化 Gate 仍关闭；后续任何数据库写操作须另行确认备份、停写状态和明确授权。


## 19. 当前 E2E 状态备份与 ACL Manifest 机制（2026-12-07）

> **实现状态：脚本和只读 Manifest 已提交；尚未在本机执行新备份或新恢复。** 不得把脚本已提交误记为备份验收已通过。

### 19.1 本次新增的可执行资产

- `backend/scripts/postgres/e2e/00_capture_acl_manifest.sql`：只读采集数据库 Owner / ACL、相关角色属性与成员关系、public Schema Owner / ACL、public 关系对象 Owner / ACL（包括表和索引清单）、函数 Owner / ACL、Sequence 和 default privileges。Manifest 不包含数据库名称，以便与不同名称的隔离恢复库比较；数据库 Owner 与 ACL 仍参与比较。
- `create_verified_backup.ps1`：增加显式 `-ConfirmQuiesced` 门槛；要求使用 `gametest_admin`；检查 E2E 没有任何 client backend 连接；先执行只读 `05_verify_catalog.sql`；备份前后采集 Manifest 并要求完全一致；检查 custom archive 可读、schema-only SQL 含 ACL 语句；生成 dump、TOC、SHA256、ACL Manifest、Manifest SHA256 和 ACL SQL 证据。
- `05_verify_catalog.sql`：补充检查 PUBLIC Database / Schema / Relation / Function 权限以及 Migrator 直接表 ACL、PUBLIC 默认函数 EXECUTE。
- `verify_backup_restore.ps1`：要求 dump 与 ACL Manifest 同时提供；拒绝使用已有数据库；只允许新的 `gametest_ai_e2e_*` 隔离库；根据源 Manifest 校验 RestoreOwner；显式重建 per-database dump 不包含的 Database CONNECT ACL；结构 / 数据验收与完整 Manifest 比对分开报告；失败保留恢复库，不自动清理。
- `backend/scripts/postgres/e2e/README.md`：补充停写前置条件、命令、产物和安全边界。

### 19.2 本机执行顺序

1. 检查 Compose 服务；本地 Compose 的持续连接方为 `api` / `worker`。执行 `docker compose --env-file .env.local-e2e -f docker-compose.local-e2e.yml stop api worker`，并停止其他手动测试进程 / 外部写入方；保留 `postgres` 容器运行。
2. 通过 `pg_stat_activity` 确认 E2E 不存在任何 client backend。脚本会再次强制检查，idle 连接也会阻止备份。
3. 在仓库根目录执行：

~~~powershell
.\backend\scripts\postgres\e2e\create_verified_backup.ps1 -ConfirmQuiesced
~~~

4. 核对新生成的 dump、TOC、ACL SQL、ACL Manifest 及两份 SHA256。
5. 选择一个此前不存在的 `gametest_ai_e2e_*` 数据库名进行恢复，执行 README 中的 `verify_backup_restore.ps1` 命令。
6. 只有同时得到 `RESTORE_STRUCTURE_DATA_PASS` 和 `RESTORE_ACL_MANIFEST_PASS`，才可认定该快照的结构 / 数据 / ACL 恢复验收通过。

### 19.3 关键技术边界

- per-database `pg_dump -Fc` 不包含数据库本身的 Owner / ACL；恢复脚本按 E2E Database CONNECT allowlist 显式重建，再由 Manifest 对比验证。
- Manifest 包含 Database Owner / ACL、角色属性和相关角色成员关系、Schema、关系对象、函数及 default ACL；不采集密码哈希或应用数据行。
- Manifest 在 dump 前后各采集一次并要求完全一致，且前后检查无 E2E client backend。该机制建立在受控停写窗口上，不替代停止所有外部写入方的运维确认。
- 归档、Manifest 和 ACL SQL 证据只保存在本机 artifacts；不得提交 Git。应另行复制到独立故障域存储并重新校验 SHA256。

### 19.4 当前 Gate 状态

| Gate | 状态 |
|---|---|
| Manifest SQL / PowerShell 脚本已提交 | PASS（GitHub 文件提交） |
| PostgreSQL 16.16 CI 归档 / Manifest round-trip | PASS（Run #197；custom archive 恢复后 Manifest 完整比较通过，Role Isolation 回滚也通过） |
| 备份前源库安全基线检查 | 待本机执行 |
| API / Worker 等写入方有序停机 | 待用户现场执行 |
| E2E client backend = 0 | 待脚本现场验证 |
| 新 dump 与 ACL Manifest 生成 | 未执行 |
| 新 dump 归档可读性与 ACL SQL 检查 | 未执行 |
| 新隔离库结构 / 数据恢复 | 未执行 |
| 新隔离库 ACL Manifest 全量比较 | 未执行 |
| 独立存储副本 | 待完成 |

**安全声明：**本次只提交和审查脚本 / 文档，没有连接或修改任何数据库，没有停止或重启容器，没有创建恢复库，没有生成新备份，也没有删除旧备份、恢复库或 PostgreSQL volume。


## 20. 当前 E2E 备份的本机隔离恢复验收（2026-12-08）

> **结果：本机真实 PostgreSQL 16.16 隔离恢复 PASS；结构 / 数据与完整 ACL Manifest 两项均通过。** 本节是对第 19 节“尚未执行”状态的后续更新，以本节记录为准。

### 20.1 本机备份证据

- 源数据库：`gametest_ai_e2e`；备份前已停止 Compose `api` / `worker`，保留 PostgreSQL 容器运行。
- Dump：`artifacts/postgres-e2e/backups/gametest_ai_e2e-20261208-001531.dump`，180,127 bytes。
- Dump SHA256：`0C1BDCF3684C100240B2E7CBEF784C0DD7256031142302328A5281F3CA1C998C`。
- ACL Manifest：`gametest_ai_e2e-20261208-001531.acl.json`。
- Manifest SHA256：`197AEF1A7700447561DA4238FACEE8F55006B569FB857161BAA6C81CCC2A736A`。
- Manifest 中 Database Owner 为 `gametest_e2e_owner`；数据库级 ACL 为 Owner 的 CONNECT / CREATE / TEMPORARY，以及 Migrator / Runtime 各自仅 CONNECT；未记录 PUBLIC 数据库授权。
- Manifest 与 dump 均通过各自 SHA256 sidecar 校验；备份前后 ACL Manifest 稳定，归档可读。

### 20.2 恢复脚本修正与 CI

- GitHub Actions Run #199（[47864715824](https://github.com/pengfei-site/GameTest-AI/actions/runs/47864715824)）Success：Windows PowerShell 7 Parser job 对备份与恢复脚本解析通过；PostgreSQL 角色隔离前向 / 回滚与 Manifest 往返检查通过。
- 在本机恢复前，复核发现恢复脚本若由集群管理员直接 GRANT CONNECT，会使 ACL grantor 与源 Manifest 的 `gametest_e2e_owner` 不同。已修正为管理员先清理目标库授权，再 `SET ROLE gametest_e2e_owner` 执行 CONNECT GRANT 并 RESET ROLE。
- 修正提交：`d2c1634bc6660654b07ea74510da6e4579d54465`（`fix(e2e): preserve database ACL grantor during restore`）。

### 20.3 本机隔离恢复结果

执行 `verify_backup_restore.ps1`，目标为全新数据库 `gametest_ai_e2e_restore_acl_20261208`。脚本先验证 dump / Manifest SHA256，确认目标数据库不存在后创建；没有覆盖源库或既有恢复库。

实际终端输出确认：

- `RESTORE_STRUCTURE_DATA_PASS`：34 张表、11 个 public functions、75/75 validated FKs、13 个启用的用户 Trigger，Alembic revision `0016_auth_refresh_sessions`。
- `RESTORE_ACL_MANIFEST_PASS`：恢复库 ACL Manifest 与源 Manifest 完全一致。
- 源数据库 `gametest_ai_e2e` 未被作为恢复目标。
- 恢复库保留用于检查；实际 Manifest 证据：`artifacts/postgres-e2e/backups/gametest_ai_e2e_restore_acl_20261208.actual-acl.json`。

### 20.4 当前安全边界与后续工作

- 本机隔离恢复验收已通过；旧历史备份与旧恢复演练库仍保留，未删除。
- 本次没有执行 `docker compose down -v`、volume prune 或 named volume 删除。
- API / Worker 在备份前已停止；本次恢复结束后没有记录到重新启动它们的操作。重新启动前仍应确认后续 E2E 工作安排。
- Dump / Manifest 目前仍在工作站 artifacts，和 Docker named volume 处于同一主机故障域。**独立故障域副本尚未完成**；需复制到独立存储并在目标端重新校验 SHA256，不能把本机恢复 PASS 等同于灾难恢复副本已建立。
- 本次验收只证明该 E2E 快照的结构、数据对象和 Manifest 权限状态可恢复；不代表 Dev 数据库初始化 Gate 已开放，也不构成 Dev 建库授权。


## 21. E2E 备份独立物理磁盘副本验收（2026-12-08）

### 21.1 故障域核对

本机通过 Windows 物理磁盘与分区映射核对 Docker Desktop WSL 数据盘和备份目标：

| 盘符 / 路径 | 物理设备 | 用途 |
|---|---|---|
| C: | Disk 0 — YMTC YMSS2CB08D25MC（NVMe） | Windows 与 Docker Desktop WSL 数据 |
| D: | Disk 0 — YMTC YMSS2CB08D25MC（NVMe） | 项目工作目录 / 数据 |
| E: | Disk 1 — WD Elements SE SSD（USB） | E2E 独立备份副本 |

Docker Desktop WSL 数据文件位于 `C:\Users\55169\AppData\Local\Docker\wsl\disk\docker_data.vhdx`；其所在 C: 分区与 E: 分属不同物理磁盘。因此 E: 副本跨越了当前 Docker 数据所在物理设备的故障域。

该副本属于**独立物理设备副本**，但 USB 设备仍位于同一地点；它不是异地 / 离线 / 不可变备份，也不覆盖火灾、盗窃、勒索软件或同地点灾害风险。

### 21.2 副本与 SHA256 验收

- 源目录：`artifacts/postgres-e2e/backups`
- 目标设备：`WD Elements SE SSD（USB，Disk 1）`
- 目标目录：`E:\GameTest-AI-Backups\PostgreSQL-E2E\2026-12-08`
- 备份批次：`gametest_ai_e2e-20261208-001531`
- 复制内容：custom dump、dump SHA256 sidecar、ACL Manifest、Manifest SHA256 sidecar、TOC、ACL SQL evidence，共 6 个文件。
- 操作者执行源盘 / 目标盘逐文件 SHA256 比较，6 / 6 全部匹配。
- 目标端校验收据：`COPY-SHA256-VERIFICATION.txt`。
- 终端验收标记：`BACKUP_COPY_SHA256_PASS`。

**结果：PASS。** 本机隔离恢复与独立物理磁盘副本校验均已完成。原始 artifacts、USB 副本、恢复数据库和 PostgreSQL named volume 均保留；没有执行覆盖、删除或卷清理操作。

### 21.3 当前保护边界

- API / Worker 仍保持停止；除非后续明确安排，不要擅自启动。
- 不删除源备份、USB 副本、恢复数据库或 Docker named volume。
- 不执行 `docker compose down -v`、`docker volume prune`。
- USB 盘应安全弹出并妥善保管；再次使用副本前重新校验 SHA256。
- 后续可补充真正异地或云端独立账户 / 不可变存储副本；在完成前不得宣称异地灾备已完成。


## 22. USB 独立备份副本真实恢复验收（2026-12-08）

操作者直接使用 E: USB 设备上的备份文件执行 `verify_backup_restore.ps1`，没有先将备份复制回工作站：

- Dump：`E:\GameTest-AI-Backups\PostgreSQL-E2E\2026-12-08\gametest_ai_e2e-20261208-001531.dump`
- ACL Manifest：`E:\GameTest-AI-Backups\PostgreSQL-E2E\2026-12-08\gametest_ai_e2e-20261208-001531.acl.json`
- 新恢复库：`gametest_ai_e2e_restore_usb_20261208`

操作者提供的实际终端输出包含：

```text
RESTORE_STRUCTURE_DATA_PASS
RESTORE_ACL_MANIFEST_PASS
Source database was not targeted: gametest_ai_e2e
```

结构 / 数据验收：34 张表、11 个 public functions、75/75 validated FKs、13 个 enabled user triggers，Alembic revision `0016_auth_refresh_sessions`。恢复后的 ACL Manifest 与指定备份 Manifest 精确一致。

恢复库保留用于检查；实际 Manifest 位于 E: 备份目录，文件名为 `gametest_ai_e2e_restore_usb_20261208.actual-acl.json`。

**结果：PASS。** 本次证明 USB 独立物理设备上的副本可以直接被 PostgreSQL 读取并成功恢复。该结果与前述 6 / 6 SHA256 副本校验共同构成独立设备副本的完整性及可恢复性证据。

安全边界不变：不删除原始备份、USB 副本、两个恢复数据库或 Docker named volume；API / Worker 继续保持停止。USB 设备仍在同一地点，本结果不代表异地、离线或不可变备份已完成。


## 18. Dev PostgreSQL 初始化与最小权限验收结果（2026-12-08）

### 18.1 目标与实际状态

Dev 数据库已在现有 Docker PostgreSQL 16.16 实例中完成创建和初始化：

| 项目 | 实际状态 |
|---|---|
| Database | `gametest_ai` |
| Object Owner | `gametest_dev_owner`（NOLOGIN） |
| Migration login | `gametest_dev_migrator` |
| Application Runtime login | `gametest_dev` |
| Alembic revision | `0016_auth_refresh_sessions` |
| Ordinary tables | 34，全部由 Owner 持有 |
| Public protection functions | 11，全部由 Owner 持有 |
| Runtime 对 Alembic 元数据表 | 无表级 DML 权限 |
| Runtime 函数 EXECUTE | 无授权 |

### 18.2 实际执行与验收

- `04_configure_owner_defaults.sql` 成功提交。
- Migrator 通过 PostgreSQL TCP / SCRAM 密码认证，并成功验证可显式 SET ROLE 为 Owner。
- Alembic 通过 Migrator 登录并设置 `DATABASE_MIGRATION_ROLE=gametest_dev_owner`，从空库升级至 head：`0016_auth_refresh_sessions`。
- `05_apply_runtime_acl.sql` 成功提交。
- `06_verify_catalog.sql` 返回 `DEV_CATALOG_VERIFY_PASS`；34 张表 Owner、逐表 Runtime ACL、11 个函数 Owner / EXECUTE 权限均通过检查。
- Runtime 使用新鲜 TCP 密码连接成功。实测 `gametest_dev` 可使用 public Schema、可 SELECT users、可 UPDATE outbox_events；不能 INSERT users、不能 SET ROLE Owner、不能读取 alembic_version。

### 18.3 Gate 状态

| Gate | 状态 |
|---|---|
| Dev 角色 / 数据库创建 | PASS |
| Owner / Schema / 默认权限配置 | PASS |
| Migrator TCP 认证与 SET ROLE | PASS |
| Alembic upgrade head | PASS |
| Runtime ACL 写入 | PASS |
| Catalog 只读验收 | PASS |
| Runtime 新鲜 TCP 登录与权限实测 | PASS |
| API / Worker 使用 Dev 数据库启动验收 | 尚未执行，属于后续独立阶段 |

**结论：Dev PostgreSQL 数据库及角色隔离初始化 Gate 已通过。** 不要将本次数据库验收等同于 API / Worker Dev 运行态验收。E2E 数据库、恢复库及 Docker named volume 均保持原状；严禁使用卷清理命令处理后续问题。

## 19. Dev API / Worker 应用配置接入（2026-12-08）

Dev 应用进程在 Windows 宿主机运行，连接现有 Docker PostgreSQL：`127.0.0.1:55432/gametest_ai`，登录身份仅为 `gametest_dev`。应用配置与 E2E Compose 完全分离。环境变量文件统一规范见 [环境变量文件规范](./environment-files.md)。

### 19.1 代码配置入口
- `backend/app/core/config.py` 的 `get_settings()` 通过 `APP_SETTINGS_FILE` 显式选择环境文件；未设置时不读取任何 `.env` 文件，只使用进程环境变量和代码默认值。
- 操作系统进程环境变量优先于所选文件中的值。
- API 和 Worker 都调用同一个 `get_settings()` 与 `create_engine()`，因此使用一致的配置加载规则。
- `.gitignore` 默认忽略所有 `.env` / `.env.*` 私有文件，仅放行 `backend/.env.dev.example` 和根目录 `.env.local-e2e.example`。

### 19.2 本机私有配置与启动脚本
- `backend/.env.dev.example` 是模板；本机复制为 `backend/.env.dev` 后填入独立 Dev Runtime 数据库 URL、JWT Secret、AES-256 Base64 key 和 Worker 参数。
- `scripts/switch-environment.ps1 -Environment dev` 会执行 Dev 数据库预检、Alembic、Runtime ACL / catalog 验收，再启动唯一 API / Worker 并检查 Ready / heartbeat。旧 `backend/run-dev-api.ps1` / `run-dev-worker.ps1` 仅为兼容宿主机入口，不用于常规运行态。
- Dev 连接必须使用 `gametest_dev`；不得使用 Migrator / Owner 登录身份。应用配置中不设置 `DATABASE_MIGRATION_ROLE`。
- API / Worker 必须使用同一稳定的 `AI_SECRET_ENCRYPTION_KEY`，否则一方创建的 Provider 密文可能无法由另一方解密。

### 19.3 当前状态

| Gate | 状态 |
|---|---|
| 显式环境文件选择代码与单元测试 | 已提交，待 CI / 本机 pytest |
| Dev 环境模板与忽略规则 | 已提交 |
| API / Worker 启动脚本 | 已提交 |
| 本机 `.env.dev` 私有配置 | 待操作者创建 |
| API health / 实际数据库连接 | 待本机验收 |
| Worker 连接 / 心跳 | 待本机验收 |

**边界：**本次仅交付应用配置接入代码和本机启动入口，不代表服务已启动或已连接数据库。现有 `docker-compose.local-e2e.yml`、`.env.local-e2e`、E2E 数据库及恢复库均未修改；没有创建新 PostgreSQL 容器，也没有执行任何数据卷操作。
