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

The app is served by Vite. Set `VITE_API_BASE_URL` in `.env.local` when the API is not exposed through the same-origin `/api/v1` reverse-proxy path. The default prefix `/api/v1` follows the frozen `docs/openapi-v2.yaml` server declaration.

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

The initial slice provides the route/layout shell, accessible navigation placeholders, Light / Dark / System theme selection, a TanStack Query provider, a small Zustand store for UI theme state, and a typed fetch client with structured HTTP errors. Authentication flows, business pages, task/SSE handling, imports/exports, and deployment are intentionally deferred to later slices. Server-owned business data must remain in TanStack Query/API responses rather than being copied into Zustand.
