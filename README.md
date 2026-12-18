# GameTest AI

GameTest AI V2 的活动工程位于 `backend/` 与 `frontend/`。V1 Streamlit 工程仅作为历史参考，归档在 `legacy-v1/`。

## 从哪里开始

- [本地开发环境搭建](docs/development/本地开发环境搭建.md)：Python、数据库与日常开发入口。
- [Windows 本地 PostgreSQL + Docker Compose](docs/deployment/local-windows-postgresql-docker-setup.md)：本地 Docker 数据库拓扑与环境准备。
- [环境变量文件规范](docs/deployment/environment-files.md)：私有配置文件及环境隔离。
- [前端工程说明](frontend/README.md)：前端依赖、检查命令与当前边界。
- [API 契约](docs/openapi-v2.yaml)：前后端接口定义。
- [文档索引与状态说明](docs/README.md)：规范、决策、实施记录和历史材料如何使用。

## 本地运行入口

当前本地 API / Worker / PostgreSQL 生命周期由仓库根目录的 `scripts/switch-environment.ps1` 管理；不要分别启动宿主机 API 和 Worker。

1. 按本地开发指南准备 Docker 与数据库配置。首次使用时按该指南配置 `.env.local-e2e` 和 `backend/.env.dev`；不要提交私有配置。
2. 在仓库根目录运行 `./scripts/switch-environment.ps1 -Environment dev` 启动 Dev，或 `./scripts/switch-environment.ps1 -Environment e2e` 启动隔离 E2E。
3. API 通过 `http://127.0.0.1:8000` 提供服务；健康检查为 `/health/ready`。停止和迁移操作参照本地开发指南。
4. 前端在 `frontend/` 执行 `npm ci` 与 `npm run dev`。Vite 默认将 `/api/v1` 代理到本机 API；前端 Node 版本要求见 `.nvmrc` 与 `frontend/package.json`。

后端静态检查与测试命令见本地开发指南；前端检查命令见 [frontend/README.md](frontend/README.md)。

## 顶层目录

| 路径 | 用途 |
|---|---|
| `backend/` | V2 FastAPI、Worker、数据库迁移和后端测试 |
| `frontend/` | V2 React / TypeScript 前端 |
| `docs/` | 架构、开发规范、决策、部署和实施记录 |
| `config/` | 受版本控制的应用配置资产 |
| `deploy/` | 部署相关资产；具体步骤以 `docs/deployment/` 为准 |
| `scripts/` | 仓库级环境切换与维护脚本 |
| `legacy-v1/` | V1 Streamlit 历史归档，不是 V2 运行入口 |
| `artifacts/` | 本地验收或运行产物；注意区分忽略文件与受版本控制文件 |

