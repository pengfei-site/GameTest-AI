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

Set `VITE_API_BASE_URL` only when the browser should call a different API path or origin directly. The default prefix `/api/v1` follows the frozen `docs/architecture/api/openapi-v2.yaml` server declaration.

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

The initial slice provides the route/layout shell, accessible navigation placeholders, Light / Dark / System theme selection, a TanStack Query provider, a small Zustand store for UI theme state, and a typed fetch client with structured HTTP errors. Identity login and session UI are implemented; real-browser integration is being validated against the local E2E API. Business pages, task/SSE handling, imports/exports, and deployment are intentionally deferred to later slices. Server-owned business data must remain in TanStack Query/API responses rather than being copied into Zustand.
