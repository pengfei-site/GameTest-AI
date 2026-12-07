# Windows 本地 PostgreSQL + Docker Compose 环境部署指南

本文记录 GameTest AI V2.0.0 在 Windows 开发机上的本地数据库与容器环境准备过程，重点说明本机 PostgreSQL、Docker Desktop / WSL 2、E2E 数据库隔离和代理网络排障。

本文是**本地开发环境准备指南**。PR-05 隔离 E2E 环境的具体启动、迁移、健康检查、真实 Provider 调用和清理步骤，以 [PR-05 本地真实 Provider E2E 环境](./PR-05-local-provider-e2e.md) 为准，避免两份文档重复维护同一套验收命令。

## 1. 部署目标与环境边界

本地开发环境包含两套相互独立的 PostgreSQL：

1. **Windows 本机 PostgreSQL**：用于本地开发和手动调试。
2. **Docker Compose PostgreSQL**：用于 PR-05 Local Provider E2E，使用独立数据库、用户和 Docker named volume。

两套数据库不得混用。E2E 测试不应连接本机开发数据库，更不能连接共享或生产数据库。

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

### 3.2 本机开发数据库

本次本机开发数据库配置：

| 配置项 | 值 |
|---|---|
| Host | `127.0.0.1` |
| Port | `5432` |
| Database | `gametest_ai` |
| User | `f` |

开发用户 `f` 不是 PostgreSQL 超级用户。已验证该用户对开发数据库具备 CONNECT、CREATE 权限，并且是该数据库的 owner。

不要将 E2E 专用用户或 E2E 数据库配置复用到本机开发数据库。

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

E2E 数据库与本机 PostgreSQL 的连接参数不同：

| 项目 | Windows 本机开发库 | Docker E2E 数据库 |
|---|---|---|
| PostgreSQL | Windows 服务 | Docker 容器 |
| 宿主机地址 | `127.0.0.1` | `127.0.0.1` |
| 宿主机端口 | `5432` | `55432` |
| 容器内部端口 | 不适用 | `5432` |
| Database | `gametest_ai` | `gametest_ai_e2e` |
| User | `f` | `gametest_e2e`（应用 Runtime） |
| 数据存储 | 本机 PostgreSQL 数据目录 | Docker named volume `gametest-ai-local-e2e-pgdata` |

连接地址要根据执行位置区分：

- Windows 宿主机访问 E2E PostgreSQL：`127.0.0.1:55432`
- Compose 网络内的 API、Worker、Migration 服务访问 PostgreSQL：`postgres:5432`

容器内不能把宿主机映射端口 `55432` 当作 PostgreSQL 服务端口使用，也不要在容器内部用 `127.0.0.1` 连接另一个容器。

E2E 使用独立身份：Bootstrap `postgres`（仅初始化/受控管理，完成隔离后 NOLOGIN）、`gametest_admin`（恢复与维护）、`gametest_e2e_owner`（NOLOGIN 对象 Owner）、`gametest_e2e_migrator`（Alembic 登录，SET ROLE 到 Owner）和 `gametest_e2e`（API / Worker Runtime）。E2E Compose 服务按 PostgreSQL → Migrator 执行 Alembic → Runtime ACL / Bootstrap NOLOGIN 锁定与目录验证 → API / Worker 的顺序启动。现有命名卷不会重新执行 init 脚本；不要为应用角色调整删除或重建现有卷。具体配置以仓库 Compose 文件和 E2E README 为准。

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

1. 准备 `.env.local-e2e`。
2. 从项目根目录启动隔离 Compose 环境。
3. 检查 PostgreSQL 健康状态和迁移结果。
4. 检查 API health endpoint。
5. 执行 `scripts/local_provider_e2e.py`。
6. 查看 API / Worker 日志并按文档要求停止环境。

### 8.1 Windows PowerShell 的 curl 别名

Windows PowerShell 中的 `curl` 默认是 `Invoke-WebRequest` 的别名，并不是真正的 curl。直接使用类 Unix 参数（例如 `curl --fail ...`）可能出现参数绑定错误。

检查 API health endpoint 时，使用 PowerShell 原生命令：

```powershell
Invoke-WebRequest -Uri "http://127.0.0.1:18000/health/live" -Method Get
```

或者明确调用 curl 可执行程序：

```powershell
curl.exe --fail http://127.0.0.1:18000/health/live
```

需要只查看 HTTP 状态码时：

```powershell
(Invoke-WebRequest -Uri "http://127.0.0.1:18000/health/live" -Method Get).StatusCode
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

1. 本机开发数据库 `gametest_ai` 与 Docker E2E 数据库 `gametest_ai_e2e` 始终隔离。
2. 不将 E2E 的 `DATABASE_URL` 指向正式、共享或本机开发数据库。
3. 不提交 `.env.local-e2e` 或任何真实密钥。
4. 容器内部通过 Compose 服务名访问 PostgreSQL，不使用宿主机映射端口。
5. 不随意删除 Docker named volume。
6. 环境启动失败时先检查服务状态、日志和网络依赖，不通过删除数据卷或绕过迁移来解决问题。


## 13. Docker PostgreSQL 角色隔离设计（E2E 迁移准备）

> 状态：设计与只读盘点已完成；角色创建、对象所有权迁移、ACL 变更和应用连接切换均**尚未执行**。本节不得作为已完成部署记录。

### 13.1 当前 E2E 数据库基线

- Docker PostgreSQL：`gametest-ai-local-e2e-postgres-1`，PostgreSQL 16.16。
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

目标为三个独立数据库：`gametest_ai`（Dev）、`gametest_ai_test`（Test）、`gametest_ai_e2e`（现有 E2E）。`gametest_ai_docker_test` 属于 CI Docker Worker 测试用途，不自动纳入本机三库计划。Windows 本机 PostgreSQL 保持独立，不在本次迁移范围内。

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

本节核对当前主线的 Docker Compose、GitHub Actions、应用配置、pytest 数据库校验和 Alembic 连接方式。结论：**本地 Docker 宿主机端口 55432 与 GitHub Actions Runner 端口 5432 不一致是预期设计，不需要为了统一数字而修改端口。**

### 14.1 端口与执行位置矩阵

| 环境 / 工作流 | 执行进程所在位置 | Host | Port | Database | 说明 |
|---|---|---|---:|---|---|
| Windows 本机开发 PostgreSQL | Windows 宿主机 | 127.0.0.1 | 5432 | gametest_ai | 本机 PostgreSQL Windows 服务 |
| 本地 Docker E2E（宿主机访问） | Windows 宿主机 | 127.0.0.1 | 55432 | gametest_ai_e2e | Compose 映射 55432:5432 |
| 本地 Docker E2E（API / Worker / Migrator 容器） | Compose 网络 | postgres | 5432 | gametest_ai_e2e | 容器间使用服务名和容器端口 |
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

1. Windows 本机开发库 gametest_ai、pytest 测试库 gametest_ai_test、Docker E2E 库 gametest_ai_e2e 和 Docker Worker recovery 库 gametest_ai_docker_test 是不同用途，不应互相替代。
2. **不要将 TEST_DATABASE_URL 指向 gametest_ai_e2e。** 该数据库名不满足 get_test_database_url() 的 _test 校验；E2E 数据库也承载独立角色 / ACL 和真实 Provider 验收数据。
3. 从 Windows 宿主机运行 pytest 时，连接本机 PostgreSQL 使用本机端口，连接 Docker PostgreSQL 使用映射端口 55432；从 Compose 网络中的容器运行时，使用 postgres:5432。不可把 postgres:5432 当作 Windows 宿主机地址，也不可在容器间使用宿主机映射端口 55432。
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
    ("DATABASE_URL (effective Settings/.env)", database_url),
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
- 如果连接本机 Windows PostgreSQL，Host / Port 应匹配本机实例（当前部署基线为 127.0.0.1:5432）。
- 如果连接本地 Docker PostgreSQL，Windows 宿主机侧应使用 127.0.0.1:55432；并且目标数据库仍须是专用 _test 数据库，不能使用 gametest_ai_e2e。
- 不要把完整 URL、密码或 .env 内容粘贴到聊天、CI 日志或提交记录。

### 14.5 审计结论与未覆盖范围

- **端口映射：PASS（静态配置审计）**。本机 Docker 55432 → 容器 5432；GitHub Actions Runner 5432 → PostgreSQL Service 5432；Compose 内部服务统一连接 postgres:5432，配置相互一致。
- **应用与迁移连接来源：PASS（静态代码审计）**。应用和 Alembic 均从 Settings / DATABASE_URL 取连接；Alembic INI 的占位 URL 不会覆盖运行时配置。
- **pytest 测试库保护：PASS（静态代码审计）**。get_test_database_url() 强制要求 TEST_DATABASE_URL、postgresql+asyncpg 和 _test 数据库后缀。
- **本机私有环境变量：未验证**。仓库不跟踪的 .env、.env.local-e2e 及当前 PowerShell 会话变量无法从 GitHub 读取；需要在本机运行 14.4 的只输出目标信息自检，才能确认当前实际连接目标。
- **真实连接与迁移：本次未执行**。本次没有连接、修改或迁移任何数据库，没有更改端口、凭据、角色、ACL 或数据卷；本记录属于 GitHub 配置静态审计，不是 PostgreSQL 连通性 / Migration 执行证据。

**最终判断：无需统一 GitHub CI 与本地 Docker 的端口。下一项实际操作应是在用户本机运行 14.4 的无密码自检，确认当前 pytest 的 TEST_DATABASE_URL 确实指向专用 _test 数据库；在这项检查完成前，不要执行新的本地迁移或数据库写操作。**
