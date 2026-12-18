# Windows + WSL2 本地开发环境部署与使用手册

> 适用范围：GameTest AI V2.0.0 本地开发环境。
>
> 本文描述 **Windows 11 + WSL2 Ubuntu 24.04 + Docker Desktop + Docker Compose** 的开发工作流。它不是 Ubuntu VPS 生产部署手册，也不代表 G8 的 VPS 验收已经通过。
>
> 当前已知状态（2026-12-08）：Windows 已安装并运行 Docker Desktop 4.101.0 / Docker Engine 29.10.1，Windows Docker Context 为 `desktop-linux`；WSL 发行版名称为 `Ubuntu-24.04`，版本为 WSL 2。Ubuntu 首次启动初始化尚在进行，默认 Linux 用户和 Docker Desktop 对该发行版的集成仍待确认。

## 1. 环境职责与边界

| 组件 | 本地开发职责 |
|---|---|
| Windows 11 | 主机操作系统、PowerShell、浏览器、IDE |
| WSL2 Ubuntu 24.04 | Linux 开发 Shell、Python / Node 工具链、Git 工作区 |
| Docker Desktop | 管理 Linux Docker Engine、镜像、容器、网络和卷 |
| Docker Compose | 编排 GameTest AI 本地服务 |
| 未来 Ubuntu VPS | 独立主机，直接运行 Docker Engine + Compose |

```text
Windows 11
├── PowerShell / Browser / VS Code
├── Docker Desktop
│   └── Linux Docker Engine (desktop-linux)
└── WSL2
    └── Ubuntu-24.04
        ├── Git / Python / Node / CLI
        └── GameTest AI source tree
              │
              └── Docker CLI + Compose
                    │
                    └── Docker Desktop Linux Engine
                         ├── PostgreSQL
                         ├── API
                         ├── Worker
                         └── Web / reverse proxy (when implemented)
```

**重要约束：** 当前选定 Docker Desktop 作为唯一 Docker Engine 管理者。不要再在 Ubuntu 内安装或启动第二套 `docker-ce` / `docker.io` / `containerd` 服务，避免两套 Engine、Socket、Context 和数据卷混淆。Docker 官方建议使用 Docker Desktop WSL2 后端前，移除发行版内独立安装的 Docker Engine / CLI，以避免冲突：[Docker Desktop WSL 2 backend](https://docs.docker.com/desktop/features/wsl/)。

## 2. Windows 侧检查

在 **Windows PowerShell** 执行：

```powershell
wsl --status
wsl --version
wsl --list --verbose

docker version
docker context ls
docker info --format "OS={{.OperatingSystem}}; Name={{.Name}}; Root={{.DockerRootDir}}; Version={{.ServerVersion}}"
docker compose version
```

预期要点：
- Ubuntu 发行版名称为 `Ubuntu-24.04`，不要误写成 `Ubuntu`。
- Ubuntu 的 VERSION 应为 `2`。
- Docker Context 应为 `desktop-linux`。
- Docker Server 应显示 Docker Desktop 提供的 Linux Engine。
- `docker-desktop` 是 Docker Desktop 自己管理的 WSL 发行版，不是项目开发发行版。

更新 WSL（需要时）：

```powershell
wsl --update
```

不要为了排查普通 Docker 问题而执行 `wsl --unregister`。该命令会注销并删除指定发行版的数据。

## 3. Ubuntu 24.04 首次初始化

首次运行发行版：

```powershell
wsl -d Ubuntu-24.04
```

系统会要求创建默认 Unix 用户。用户名必须以小写字母或下划线开头，只能包含小写字母、数字、下划线和连字符，不能以数字开头。例如可使用 `gametest`。随后按提示设置并确认密码。密码输入时终端不回显字符是正常现象。不要把密码提交到 Git 或发送到聊天中。

首次初始化完成后，在 Ubuntu Shell 中检查：

```bash
whoami
id
lsb_release -a
pwd
```

日常开发使用普通用户，通过 `sudo` 执行确实需要管理员权限的系统操作。如果误输入了无效用户名（例如以数字开头的 `5169`），按提示重新输入合法用户名即可；这不代表 Ubuntu 安装损坏。

## 4. 启用 Docker Desktop 的 WSL Integration

1. 启动 Docker Desktop，等待 Engine 状态为 Running。
2. 打开 **Settings → General**，确认 **Use the WSL 2 based engine** 已启用。
3. 打开 **Settings → Resources → WSL Integration**。
4. 确认 **Enable integration with my default WSL distro** 已启用。
5. 在发行版列表中启用 **Ubuntu-24.04**。
6. 点击 **Apply**，必要时重启 Docker Desktop。

Docker 官方说明，WSL Integration 会让选中的 Linux 发行版直接使用 Docker Desktop 提供的 Docker CLI / Engine：[Docker Desktop WSL integration](https://docs.docker.com/desktop/features/wsl/)。

### 4.1 在 Ubuntu 内验证

进入 Ubuntu：

```powershell
wsl -d Ubuntu-24.04
```

然后在 Ubuntu Shell 中逐条执行：

```bash
command -v docker
docker version
docker context ls
docker info --format 'OS={{.OperatingSystem}}; Name={{.Name}}; Root={{.DockerRootDir}}; Version={{.ServerVersion}}'
docker compose version
ls -l /var/run/docker.sock
```

通过标准：`command -v docker` 能找到 Docker 命令；`docker version` 同时显示 Client 和 Server；Server 显示 Docker Desktop / Linux Engine；`docker compose version` 能正常返回版本。

在 Docker Desktop 管理模式下，Ubuntu 内 `systemctl is-active docker` 显示 inactive 或没有独立 Docker 服务，不必然是故障；Engine 由 Docker Desktop 管理，不要求 Ubuntu 自己运行 dockerd。**不要**为了让该命令返回 active 而在 Ubuntu 中安装 `docker.io` 或启用第二个 dockerd。

### 4.2 当前项目环境已知状态

截至本文编写时：Windows Docker Desktop 已确认正常，Context 为 `desktop-linux`；WSL 发行版确认为 `Ubuntu-24.04`，VERSION 为 2；Ubuntu 首次 Provisioning 正在进行，尚未确认默认用户创建完成；Ubuntu 内 Docker 命令和 Docker Desktop WSL Integration 尚未完成验证。因此当前只能确认 Windows 侧 Docker Desktop 可用，不能宣称 Ubuntu 内 Docker 已经可用。

## 5. 项目代码放置位置

### 5.1 推荐：放在 WSL Linux 文件系统

Docker 官方建议将开发代码保存在 WSL Linux 发行版内部，以获得更好的文件系统性能和 Linux 工具兼容性：[Develop with Docker Desktop and WSL 2](https://docs.docker.com/desktop/features/wsl/use-wsl/)。

推荐路径：`/home/gametest/projects/GameTest-AI`

在 Ubuntu 中：

```bash
mkdir -p ~/projects
cd ~/projects
git clone -b refactor/v2.0.0-architecture https://github.com/pengfei-site/GameTest-AI.git
cd GameTest-AI
git status --short --branch
```

如果仓库需要认证，使用已批准的 Git Credential Manager / SSH 配置；不要把 Personal Access Token 写进远程 URL、脚本或文档。

### 5.2 现有 Windows 工作区的过渡方式

当前 Windows 工作区为 `D:\MyProject\GameTest-AI`，在 Ubuntu 中可通过 `/mnt/d/MyProject/GameTest-AI` 访问。可用于过渡期读取或临时操作，但不建议长期把高频 Linux 构建、依赖安装和 Docker bind mount 都放在 Windows 挂载盘上。

迁移注意：不要在 Windows 和 WSL 两边同时编辑同一工作树；不要直接删除现有 Windows 工作区；迁移前先在 Windows 工作区执行 `git status`，确认未提交修改已提交或安全备份；建立 WSL 独立克隆后，核对分支、HEAD 和工作区状态，再决定后续以哪一份作为主工作区；同一工作树不要同时由 Windows Python 虚拟环境和 WSL Python 虚拟环境写入。

Windows 可通过资源管理器访问 WSL 文件：`\\wsl.localhost\Ubuntu-24.04\home\gametest\projects\GameTest-AI`。

## 6. 推荐开发工具工作流

推荐使用 Windows 版 VS Code + Remote - WSL 扩展：在 Windows 安装 VS Code 和 Microsoft 的 **WSL** 扩展；从 Ubuntu Shell 进入项目目录并执行：

```bash
cd ~/projects/GameTest-AI
code .
```

VS Code 应打开连接到 Ubuntu 的远程窗口。终端、Python 解释器、Git 和项目依赖应选择 WSL 内的 Linux 环境，而不是 Windows Python。

## 7. GameTest AI 本地开发命令

以下命令均在 Ubuntu Shell 的仓库根目录执行。具体 Compose 文件应以仓库当前已交付的本地开发配置为准；不要把 VPS 专用 `docker-compose.staging.yml` 直接当成本地开发配置。

基础检查：

```bash
git status --short --branch
docker version
docker compose version
```

如果本地开发配置文件为 `docker-compose.yml`，先查看服务和展开配置：

```bash
docker compose config --quiet
docker compose config --services
```

启动 / 查看 / 停止：

```bash
docker compose up -d
docker compose ps
docker compose logs -f --tail=200
docker compose stop
```

如果项目使用独立 Compose 文件或 env 文件，所有命令必须一致带上对应的 `-f` 和 `--env-file` 参数。示例：

```bash
docker compose --env-file .env.local -f docker-compose.local.yml config --quiet
docker compose --env-file .env.local -f docker-compose.local.yml config --services
```

不要自行创建未经仓库定义的 `.env.local` 或 Compose 文件；先核对仓库实际配置。

## 8. 网络与 localhost

在常规 WSL2 NAT 模式下，Windows 主机通常可以通过 `localhost` 访问 WSL 内发布的服务端口。服务端口是否能访问仍取决于应用监听地址、Compose 端口映射和防火墙。例如，若服务映射了宿主机端口 `8000`，可从 Windows 浏览器访问 `http://localhost:8000`。不要为了方便将 PostgreSQL 5432、内部 API 或其他敏感服务发布到公网。

### 8.1 当前出现的 localhost 代理警告

当前主机曾出现：

```text
检测到 localhost 代理配置，但未镜像到 WSL。NAT 模式下的 WSL 不支持 localhost 代理。
```

这表示 Windows 配置了 localhost 代理，但当前 WSL NAT 网络模式不能直接按相同 localhost 地址使用它。它不是 Docker Engine 故障，也不能单凭这条警告认定 WSL 网络整体不可用。

排查顺序：先确认 Ubuntu 是否能访问普通网络和 DNS；查看 Windows 当前代理软件的监听地址和端口；确认是否必须让 WSL 使用 Windows 的代理；再评估 WSL mirrored networking / autoProxy 配置，修改前记录原有配置。

Microsoft 文档说明，Windows 11 22H2 及更高版本可使用 mirrored networking；`autoProxy=true` 可将 Windows HTTP 代理信息应用到 WSL。具体行为受 WSL 版本、代理类型和 PAC 配置影响：[WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking)、[WSL configuration](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)。

可选配置示例（仅在确认 Windows 版本、WSL 版本和代理需求后采用）：

```ini
# %UserProfile%\.wslconfig
[wsl2]
networkingMode=mirrored
autoProxy=true
```

保存后在 PowerShell 执行 `wsl --shutdown`，然后重新启动 Ubuntu。不要在尚未确认代理类型和网络影响前盲目覆盖现有 `.wslconfig`；如已有配置，应合并而不是整份替换。

## 9. 日常启停与维护

在 PowerShell 中：

```powershell
wsl --list --verbose
wsl -d Ubuntu-24.04
wsl --terminate Ubuntu-24.04
wsl --shutdown
wsl --update
```

注意：`wsl --shutdown` 会停止所有 WSL 发行版；Docker Desktop 可能因此短暂中断其 WSL 后端。停止 Ubuntu 不等于删除数据。`wsl --unregister Ubuntu-24.04` 会删除发行版及其文件系统，除非明确执行迁移/销毁流程，否则禁止使用。Docker 容器、镜像和卷由 Docker Desktop Engine 管理；Ubuntu 发行版文件系统与 Docker Desktop 数据不是同一份数据。

## 10. 数据、凭据与安全规则

- 不把 `.env`、数据库密码、JWT Secret、AI 加密密钥、SSH 私钥和访问令牌提交到 Git。
- 对敏感 env 文件设置最小权限，例如 `chmod 600 .env.local`。
- 不把生产凭据复制到本地开发环境，不使用生产数据库做本地测试。
- 不执行 `docker compose down -v`、`docker volume prune` 或 `wsl --unregister` 作为常规清理手段。
- 清理容器前先确认 Compose Project、卷名、数据用途和备份状态。
- Docker Desktop 重启或 WSL 关闭后，先确认 Engine 恢复，再运行 Compose 操作。

## 11. 常见故障排查

| 现象 | 可能原因 | 处理方向 |
|---|---|---|
| `Wsl/Service/WSL_E_DISTRO_NOT_FOUND` | 使用了错误的发行版名称 | 用 `wsl -l -v` 查询，实际名称为 `Ubuntu-24.04` |
| 首次启动要求创建 Unix 用户 | Ubuntu 正在首次 Provisioning | 创建以小写字母或下划线开头的合法用户名 |
| Ubuntu 内找不到 `docker` | WSL Integration 未启用或发行版未重启 | 检查 Docker Desktop → Resources → WSL Integration |
| Docker Client 有版本但 Server 连接失败 | Docker Desktop Engine 未运行或集成未生效 | 启动 Docker Desktop，检查 WSL Integration，再重启发行版 |
| `systemctl` 显示 docker inactive | 当前采用 Docker Desktop 管理 Engine | 以 `docker version` 的 Server 连接结果为准，不要安装第二套 Engine |
| localhost 代理警告 | Windows localhost 代理未映射到 WSL NAT | 先确认实际网络是否受影响，再评估 mirrored / autoProxy |
| 多行 Bash 脚本被拆成奇怪命令 | PowerShell 到 WSL 的引号 / 换行传递不兼容 | 进入 Ubuntu Shell 后逐条执行命令，避免复杂嵌套引号 |
| Docker bind mount / 文件 I/O 慢 | 项目位于 `/mnt/c` 或 `/mnt/d` | 将活跃开发工作树迁移到 WSL Linux 文件系统 |

## 12. 本地环境验收清单

只有实际执行并记录结果后才能勾选：

- [ ] `wsl --list --verbose` 显示 Ubuntu-24.04 为 VERSION 2。
- [ ] Ubuntu 首次初始化完成，已创建普通 Linux 用户。
- [ ] Docker Desktop 使用 WSL2 backend。
- [ ] Docker Desktop WSL Integration 已启用 Ubuntu-24.04。
- [ ] Ubuntu 内 `docker version` 同时返回 Client 和 Server。
- [ ] Ubuntu 内 `docker compose version` 正常。
- [ ] 已确认没有第二套独立 Docker Engine 与 Docker Desktop 冲突。
- [ ] GameTest AI 工作树位于 WSL Linux 文件系统，或已记录临时使用 Windows 挂载路径的原因。
- [ ] 项目实际本地 Compose 配置通过 `docker compose config --quiet`。
- [ ] 本地服务启动、健康检查、测试和数据卷行为均有独立记录。

当前已知环境只满足 Windows Docker Desktop 可用、Ubuntu 发行版为 WSL2 两项；其余项目不得预先勾选。

## 13. 与 G8 VPS 部署的关系

本手册用于开发人员本地工作站。未来 VPS 仍按 `docs/deployment/ubuntu-vps-docker-compose.md` 执行，二者差异如下：

| 事项 | 本地 WSL2 | 未来 Ubuntu VPS |
|---|---|---|
| Docker 管理者 | Windows Docker Desktop | VPS 上 Docker Engine |
| Linux 环境 | WSL2 Ubuntu 24.04 | 独立 Ubuntu 主机 |
| 代码位置 | WSL Linux 文件系统 | 部署目录 / CI 发布产物 |
| 网络入口 | 本机 localhost / 开发端口 | 防火墙、域名、HTTPS ingress |
| 数据用途 | 开发 / 测试数据 | Staging / Production 数据，按环境隔离 |
| 验收含义 | 本地开发环境验收 | 独立 VPS 部署与恢复验收 |

WSL2 本地环境通过，不代表 VPS 的 Docker Engine、数据库角色、ACL、HTTPS、备份恢复或浏览器联合验收通过。

## 14. 官方参考

- [Microsoft：Install WSL](https://learn.microsoft.com/en-us/windows/wsl/install)
- [Microsoft：WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking)
- [Microsoft：Advanced settings configuration in WSL](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)
- [Docker：Docker Desktop WSL 2 backend](https://docs.docker.com/desktop/features/wsl/)
- [Docker：Develop with Docker Desktop using WSL 2](https://docs.docker.com/desktop/features/wsl/use-wsl/)
