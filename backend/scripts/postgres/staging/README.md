# Staging PostgreSQL 16 role provisioning

This directory provisions a **new, empty Staging PostgreSQL 16 cluster** for
`gametest_ai_staging`. The same full provisioning path is exercised by the
`Staging PostgreSQL Role and ACL Contract` GitHub Actions workflow. It is not a Dev / E2E / Test repair script and must not
be run against an existing database volume without a separate reviewed plan.

## Fixed identities

| Purpose | Role | Attributes |
|---|---|---|
| Initial image bootstrap | `gametest_bootstrap` | initial superuser; disabled after admin setup |
| Controlled DBA | `gametest_staging_admin` | LOGIN / SUPERUSER; never used by API or Worker |
| Database / schema owner | `gametest_staging_owner` | NOLOGIN |
| Alembic migrator | `gametest_staging_migrator` | LOGIN / NOINHERIT; may SET ROLE to Owner |
| Application runtime | `gametest_staging_runtime` | LOGIN / NOINHERIT; no Owner / Migrator membership |

The Docker image's `POSTGRES_DB` must be `postgres` (maintenance database).
The application database is created separately with Owner
`gametest_staging_owner`; do not set `POSTGRES_DB=gametest_ai_staging`,
because that would create the application database under the bootstrap owner
and invalidate the ownership gate.

## 0. Non-negotiable preconditions

- Confirm this is a **new, dedicated Staging volume**. If the volume already
  exists, do not change `POSTGRES_USER`, `POSTGRES_DB`, or bootstrap
  credentials and do not run the create scripts; inventory it first.
- Create `.env.staging` from the template and set permissions to 600.
- Generate unique secrets. Set Migrator / Runtime passwords interactively with
  psql `\password`; never place them in SQL, shell history, CI logs, or chat.
- Do not connect this Compose project to Dev / E2E / Test PostgreSQL.
- Do not use `docker compose down -v`, volume prune, DROP DATABASE, or
  destructive reset commands.

## 1. Start only the dedicated Staging PostgreSQL service

From the repository root on the VPS:

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml config --quiet
docker compose --env-file .env.staging -f docker-compose.staging.yml up -d postgres
docker compose --env-file .env.staging -f docker-compose.staging.yml ps postgres
```

Do not start API / Worker / Web / ingress yet.

## 2. Create a separate DBA login and disable the image bootstrap login

Create the DBA role using the one-time image bootstrap login:

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T postgres \
  psql -X -w -U gametest_bootstrap -d postgres \
  < backend/scripts/postgres/staging/00_create_admin.sql
```

Set the new DBA password through an interactive psql prompt (not a command
argument):

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml exec postgres \
  psql -X -U gametest_bootstrap -d postgres
```

At the psql prompt:

```sql
\password gametest_staging_admin
\q
```

Verify the DBA password over a fresh TCP connection, then use that
same authenticated connection to disable the original bootstrap login:

```bash
read -rsp "Staging DBA password: " STAGING_ADMIN_PASSWORD
printf '\n'
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T \
  -e PGPASSWORD="$STAGING_ADMIN_PASSWORD" postgres \
  psql -X -w -h 127.0.0.1 -U gametest_staging_admin -d postgres \
  -f - < backend/scripts/postgres/staging/00_protect_bootstrap.sql
unset STAGING_ADMIN_PASSWORD
```

The initial bootstrap login is thereafter NOLOGIN. The independent DBA remains
available for controlled provisioning and catalog verification only.

## 3. Read-only preflight, create roles and database

Run the read-only preflight first. It must print
`STAGING_PREFLIGHT_PASS`; otherwise stop and inspect manually.

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T postgres \
  psql -X -w -U gametest_staging_admin -d postgres \
  < backend/scripts/postgres/staging/01_preflight.sql
```

Only after preflight succeeds, create the three application roles:

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T postgres \
  psql -X -w -U gametest_staging_admin -d postgres \
  < backend/scripts/postgres/staging/02_create_roles.sql
```

Set both login passwords interactively:

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml exec postgres \
  psql -X -U gametest_staging_admin -d postgres
```

At the psql prompt:

```sql
\password gametest_staging_migrator
\password gametest_staging_runtime
\q
```

Create the application database under the NOLOGIN Owner:

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T postgres \
  psql -X -w -U gametest_staging_admin -d postgres \
  < backend/scripts/postgres/staging/03_create_database.sql
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T postgres \
  psql -X -w -U gametest_staging_admin -d gametest_ai_staging \
  < backend/scripts/postgres/staging/04_configure_owner_defaults.sql
```

## 4. Configure the Migrator / Runtime URLs

In the VPS-only `.env.staging`, set:

- `DATABASE_MIGRATION_URL` to login `gametest_staging_migrator`.
- `DATABASE_RUNTIME_URL` to login `gametest_staging_runtime`.
- `DATABASE_MIGRATION_ROLE=gametest_staging_owner`.

URL-encode reserved characters in passwords. Keep this file mode 600 and
outside Git. The admin password is not used by the application.

Before migration, confirm an independently stored, readable, restore-tested
backup for the target Staging database and record its identity / timestamp.
For a newly initialized empty Staging database, record that it contains no
application data; do not misrepresent that as a backup of an existing system.

## 5. Run Alembic using the Migrator identity

Only after confirming database identity and backup / empty-database status:

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml --profile ops run --rm migrate
```

The Alembic environment explicitly executes `SET ROLE gametest_staging_owner`.
API / Worker never run migrations. Confirm the resulting revision is
`0016_auth_refresh_sessions` before applying Runtime ACL.

## 6. Apply and verify Runtime ACL

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T postgres \
  psql -X -w -U gametest_staging_admin -d gametest_ai_staging \
  < backend/scripts/postgres/staging/05_apply_runtime_acl.sql
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T postgres \
  psql -X -w -U gametest_staging_admin -d gametest_ai_staging \
  < backend/scripts/postgres/staging/06_verify_catalog.sql
```

The catalog verifier must pass before any application service starts. It checks
the exact 34-table Runtime privilege matrix, object ownership, schema / database
ACL, function execution, role membership and Alembic revision. Requirement
Document and Version remain append-only for Runtime (no UPDATE / DELETE).

Verify a fresh TCP Runtime login from inside the Postgres container. Supply the
password from the operator's secure secret source into the current shell; do
not echo it or save it to a file:

```bash
read -rsp "Staging Runtime password: " STAGING_RUNTIME_PASSWORD
printf '\n'
docker compose --env-file .env.staging -f docker-compose.staging.yml exec -T \
  -e PGPASSWORD="$STAGING_RUNTIME_PASSWORD" postgres \
  psql -X -w -h 127.0.0.1 -U gametest_staging_runtime -d gametest_ai_staging \
  -f - < backend/scripts/postgres/staging/07_verify_runtime_login.sql
unset STAGING_RUNTIME_PASSWORD
```

Expected marker: `STAGING_RUNTIME_LOGIN_PASS`.

## 7. Only after all gates pass

Only after the role / catalog / Runtime login checks and the deployment
operator's approval may the application services start:

```bash
docker compose --env-file .env.staging -f docker-compose.staging.yml \
  up -d --build api worker web ingress
docker compose --env-file .env.staging -f docker-compose.staging.yml ps
```

Then continue with the HTTPS / Secure Cookie / Host / Origin and real-browser
acceptance matrix in
[`PR-08-staging-acceptance.md`](../../../../docs/deployment/PR-08-staging-acceptance.md).

## Failure handling

Any unexpected database, role, revision, owner, or ACL state is a hard stop.
Do not rerun create scripts, alter existing owners, widen Runtime privileges,
drop objects, or delete volumes to make a check pass. Preserve the database
state and logs, then review the exact failure before designing a forward fix.
