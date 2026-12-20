# GameTest AI Frontend

React + TypeScript + Vite application shell for GameTest AI V2.0.

## Runtime baseline

- Node.js 26 LTS (`.nvmrc`, CI verifies the runner version).
- npm 11 on the current GitHub Actions runner.
- `package-lock.json` is the only frontend dependency lockfile.

## Local development

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

By default, Vite serves the app and proxies `/api/v1` requests to the local E2E API at `http://127.0.0.1:18000`. Override the proxy target with `VITE_API_PROXY_TARGET` in `.env.local` when the API listens elsewhere. This keeps browser requests same-origin during local development and avoids requiring permissive backend CORS configuration.

Set `VITE_API_BASE_URL` only when the browser should call a different API path or origin directly. The default prefix `/api/v1` follows the frozen `docs/openapi-v2.yaml` server declaration.

Vite `VITE_*` variables are public browser configuration. Never put Provider keys, SecretStore values, passwords, or other server-side secrets in them.

## Quality commands

```bash
npm run lint
npm run typecheck
npm run test
npm run format
npm run build
```

## Current application boundary

## Current delivered application areas

- 应用壳、登录与 Session 恢复、组织选择、Light / Dark / System 主题、TanStack Query 和类型化 API Client。
- 项目中心：列表、创建、详情、更新 / 归档、软删除、已删除列表和恢复。
- 需求中心：需求文档、版本、分析与确认工作区。
- 测试点中心：生成批次、资产、来源追溯、校验摘要和版本化编辑。
- 测试用例中心：生成批次 / Item、来源 Snapshot、用例、版本历史和版本化编辑。
- AI 任务中心：任务列表 / 详情、Attempt、持久化事件、SSE 与业务资源深链。

`/` 组织级首页由 G8-08-B 改造；首页顶部栏在 761–1024px 采用纵向布局与账户控件换行，移动端沿用既有适配，项目级工作台和只读 summary API 属于 G8-08-C。导出和部署为独立范围。G8-07 中用户明确暂缓的浏览器验证仍为未验证，不得根据代码或自动化测试推断为通过。

服务端业务数据必须留在 TanStack Query / API 响应中，不复制到 Zustand。组织或项目切换不得残留旧组织数据或旧项目上下文。 应用壳按当前组织 ID 重建业务页面子树以清理页面本地状态；Query 缓存继续使用组织 / 项目作用域 key，不进行全局清空；项目详情响应还会校验组织归属。
