# Local E2E Migration Image and Revision Verification

## Purpose

The local environment switch must never start the API or Worker against a database whose Alembic revision is behind the application image. The migration service is built from `./backend`, and its image contains the Alembic revision files copied by `backend/Dockerfile`.

## Required migration sequence

`scripts/switch-environment.ps1 -Environment e2e` (and the corresponding Dev path) performs these checks in order:

1. Start PostgreSQL and wait for its healthcheck.
2. Run the database role/privilege preflight.
3. Run `docker compose run --build --rm migrate alembic heads` so the migration image is rebuilt from the current backend build context before inspecting its revision graph.
4. Require exactly one Alembic head in that freshly built image.
5. Run the migration service with its configured `alembic upgrade head` command.
6. Query `public.alembic_version` as the database administrator and require the database revision to equal the head discovered in step 4.
7. Run Runtime ACL/catalog verification.
8. Only then build and start API/Worker containers.

If image build, head inspection, migration, or database revision verification fails, the switch aborts before API/Worker startup. A successful Compose command alone is not proof that the database schema is current.

## Why `--build` is mandatory

`docker compose run` does not build a service image unless `--build` is specified. Running `migrate` without it can reuse an older image whose `/app/alembic/versions` directory does not contain the latest migration. API/Worker being rebuilt later does not repair a migration that was skipped earlier in the sequence.

## Data safety

The environment switch must preserve the external named PostgreSQL volume `gametest-ai-local-e2e-pgdata`. Do not use `docker compose down -v`, `docker volume rm`, or any workflow that recreates the database volume as a migration troubleshooting shortcut.

## Manual diagnostics

From the repository root, inspect the migration graph in the rebuilt service image:

```powershell
docker compose --project-name gametest-ai-local --env-file .\.env.local-e2e -f .\docker-compose.local-e2e.yml --profile migration run --build --rm migrate alembic heads
```

Inspect the database's applied revision:

```powershell
docker compose --project-name gametest-ai-local --env-file .\.env.local-e2e -f .\docker-compose.local-e2e.yml --profile migration exec -T postgres psql -X -U gametest_admin -d gametest_ai_e2e -c "SELECT version_num FROM public.alembic_version;"
```

The two outputs must identify the same revision before the API/Worker runtime can be considered ready.

## Acceptance signal

The environment switch prints `ALEMBIC_DATABASE_HEAD_VERIFIED:<revision>` only after the database revision matches the freshly built migration image's single Alembic head. The overall environment success message is emitted only after API readiness and the active Worker heartbeat are also verified.
## PowerShell native stderr handling

The switch script captures stdout from the `alembic heads` command for revision parsing, while redirecting Docker Compose stderr to a temporary file and printing it separately. Do not merge native stderr into the PowerShell success pipeline with `2>&1` under `$ErrorActionPreference = "Stop"`: Compose status/progress lines (for example, `Container ... Running`) can be surfaced as PowerShell errors even when the Docker command itself succeeds.
