# E2E PostgreSQL Role Isolation

Status: **drafted, not executed**. These files are an operational package for the existing Docker PostgreSQL database `gametest_ai_e2e`. They do not create, migrate, or modify any database until an operator explicitly runs them.

## Safety boundary

- Never run `docker compose down -v`, `docker volume prune`, or delete the PostgreSQL named volume.
- Take and verify a PostgreSQL backup before any write phase.
- Stop API, Worker, migration jobs, and all other E2E writers before ownership/ACL changes.
- Do not use the legacy `gametest_e2e` login as the final Runtime until its SUPERUSER attributes have been removed and real non-superuser tests pass.
- Keep a separately authenticated cluster administrator session. Do not put passwords in these files, shell history, or Git.
- The current E2E baseline is 33 ORM business tables plus `alembic_version` (34 ordinary tables total), 11 public trigger functions, 13 enabled triggers, 75 validated foreign keys, revision `0016_auth_refresh_sessions`.

## Intended identities

- `gametest_admin`: intended separately provisioned cluster administrator for the final operational design; it does not currently exist in the observed E2E cluster.
- `gametest_e2e_owner`: NOLOGIN owner of the E2E database objects.
- `gametest_e2e_migrator`: LOGIN migration identity; may SET ROLE to Owner.
- `gametest_e2e`: existing login, intended Runtime identity only after it is demoted from SUPERUSER and verified.

**Observed bootstrap state (2026-12-07):** a read-only role query confirmed that the existing `gametest_e2e` login currently has SUPERUSER, CREATEDB, CREATEROLE, and LOGIN. The `gametest_admin` role does not exist. For the read-only baseline capture only, the runner therefore uses the existing privileged `gametest_e2e` login. This is a temporary observation path, not approval to retain it as the long-term administrator or to demote it before a separate recovery administrator has been securely provisioned and independently login-tested. No role is created by this adjustment.

## Files and execution order

1. `00_preflight.sql` — read-only checks; run first using the current privileged E2E login.
2. `00_capture_baseline.sql` — read-only PostgreSQL 16 catalog inventory. Run using the existing `gametest_e2e` login while it remains SUPERUSER, and save the complete client output outside Git; this is the comparison artifact for rollback and post-migration review.
3. `01_create_roles.sql` — creates Owner and Migrator roles and their membership. This is a database write; inspect and approve before running. It does not create or alter passwords.
4. `02_transfer_database_owner.sql` — connect to maintenance database `postgres`; transfer database ownership.
5. `03_transfer_object_ownership.sql` — connect to `gametest_ai_e2e`; transfer Schema, 34 ordinary tables, and 11 functions in one transaction, with invariants.
6. `04_apply_runtime_acl.sql` — apply PUBLIC revocations and the 33-table Runtime matrix in one transaction.
7. `06_demote_legacy_runtime.sql` — last security transition; removes SUPERUSER/CREATEDB/CREATEROLE/REPLICATION from the legacy login. Run only after separate admin and Migrator access are proven.
8. `05_verify_catalog.sql` — run only after demotion, using the separately authenticated cluster administrator connection. It checks effective non-superuser Runtime privileges and catalog invariants.
9. Run `verify_migrator_set_role.sql` using a fresh `gametest_e2e_migrator` login; verify `session_user`, `current_user`, `SET ROLE`, and `RESET ROLE`.
10. Perform real application smoke tests as `gametest_e2e` and migration smoke tests as `gametest_e2e_migrator`. A catalog report alone is not runtime acceptance.

For baseline capture, run from the repository root in PowerShell after creating a protected local evidence directory:

```powershell
New-Item -ItemType Directory -Force .\artifacts\postgres-e2e | Out-Null
Get-Content -Raw .\backend\scripts\postgres\e2e\00_capture_baseline.sql |
  docker exec -i gametest-ai-local-e2e-postgres-1 psql -X -w -U gametest_e2e -d gametest_ai_e2e -v ON_ERROR_STOP=1 |
  Tee-Object -FilePath .\artifacts\postgres-e2e\baseline-before-migration.txt
```

The capture script starts a READ ONLY transaction and rolls it back. It inventories database/schema/object ACLs with grantors, role attributes and memberships, role/database settings, default privileges, object ownership, relation/function definitions, triggers, constraints, indexes, and the Alembic revision. It intentionally excludes password hashes and secrets. Keep the evidence file access-controlled and do not commit it to Git.

## One-command read-only preflight (Windows PowerShell)

From the repository root, first ensure Docker reports the existing E2E PostgreSQL container as running and that non-interactive psql -w authentication is already configured inside the container for the configured login. The runner deliberately uses -w: it fails instead of prompting or hanging, and it never accepts a password on the command line.

```powershell
.\backend\scripts\postgres\e2e\run_readonly_preflight.ps1
```

The runner performs only these steps:

1. Confirms the named container exists and is running.
2. Runs 00_preflight.sql using the configured preflight login.
3. Runs 00_capture_baseline.sql using the existing privileged gametest_e2e login.
4. Saves separate timestamped output files under artifacts/postgres-e2e.

It stops on the first failure and preserves the output collected for the failed step. It does not create roles, change passwords, alter ACLs/ownership, run Alembic, or write application data. Do not commit the evidence directory; it may contain sensitive schema and infrastructure metadata. If the runner fails because psql -w cannot authenticate, stop and configure the approved local authentication mechanism before retrying; do not weaken PostgreSQL authentication or place secrets in this repository.

## Static SQL audit gate

The current repository pass checks every forward and rollback script for dollar-quoted PL/pgSQL block delimiter balance, transaction boundaries, connection-database guards, and the documented execution order. This review found malformed dollar-quote terminators in the baseline capture, ACL verification, and database-owner rollback scripts; those delimiters have been corrected and re-fetched from the branch.

A live PostgreSQL 16 read-only run on 2026-12-07 passed `00_preflight.sql` but exposed a query error in section 21 of `00_capture_baseline.sql`: PostgreSQL does not accept a SELECT alias when it is wrapped in an expression in `ORDER BY` (`dependent_catalog::text`). The query now orders by the underlying expression, `sd.classid::regclass::text`. This correction is source-reviewed and committed, but it is **not yet runtime-verified**; rerun the read-only runner and retain both output files before treating baseline capture as complete.

This is a source-level review only. It is **not** a PostgreSQL parser run and does not establish runtime validity, role authentication, catalog compatibility, backup recoverability, or migration success. Before any write phase, execute the read-only preflight and baseline capture against the intended PostgreSQL 16 instance, preserve their outputs, and independently verify the backup restore path. Do not treat a clean delimiter scan as migration approval.

## Rollback order

Rollback is a controlled sequence, not an atomic inverse. Stop all writers and use the separately authenticated cluster administrator.

1. `rollback/04_restore_pre_migration_public_acl.sql` — remove explicit Runtime/Migrator grants and restore the observed PUBLIC database/schema/function grants and schema ACL entry.
2. `rollback/01_restore_object_owners.sql` — restore all ordinary-table and function owners to `gametest_e2e`, then restore `public` Schema owner to `pg_database_owner`.
3. `rollback/02_restore_database_owner.sql` — connect to maintenance database `postgres`; restore database owner to `gametest_e2e`.
4. `rollback/05_cleanup_role_dependencies.sql` — connect to `gametest_ai_e2e`; after verifying ownership has been restored, remove Owner/Migrator grants and default-privilege dependencies in this database.
5. `rollback/06_drop_migration_roles.sql` — connect to `postgres`; revoke the Owner membership from Migrator and drop both roles. PostgreSQL will reject the operation if another database still references either role.
6. `rollback/03_restore_legacy_superuser.sql` — only if the original elevated role attributes must be restored for emergency recovery. This reintroduces SUPERUSER and is not a normal rollback step.
7. Re-check the catalog and compare it with the recorded pre-migration inventory.

The rollback files restore the recorded ACL and ownership posture but do not replace a verified backup. The baseline catalog snapshot did not capture every possible role attribute or every ACL grantor, so if any inventory differs, stop and restore from backup rather than improvising.

## Running from PowerShell

Run from the repository root. PowerShell does not support the `< file.sql` syntax used by cmd.exe. Pipe the script content to `docker exec -i` instead:

```powershell
Get-Content -Raw .\backend\scripts\postgres\e2e\00_preflight.sql |
  docker exec -i gametest-ai-local-e2e-postgres-1 psql -X -U gametest_e2e -d gametest_ai_e2e -v ON_ERROR_STOP=1
```

For scripts that connect to `postgres`, use `-d postgres` and the approved administrator identity. Do not put passwords in command arguments or repository files; use the configured secure interactive authentication path.

## Critical implementation caveats

- Database ownership transfer is run against maintenance database `postgres`; it is not part of the target database transaction. PostgreSQL 16 requires the executing role to have `CREATEDB` and be able to `SET ROLE` to the new owner; a database-level `CREATE` grant is not the prerequisite.
- The 34 ordinary-table count includes `alembic_version`; only the 33 ORM business tables receive Runtime grants.
- Trigger functions are not SECURITY DEFINER. Runtime does not need direct EXECUTE to cause a table trigger to fire. PUBLIC EXECUTE is revoked.
- PostgreSQL ownership confers inherent object privileges; ACL catalog output must be interpreted alongside ownership and role membership.
- Migrator's role membership must permit SET ROLE without automatic privilege inheritance. `verify_migrator_set_role.sql` tests this using a fresh Migrator connection; a catalog-only membership check is insufficient.
- Role cleanup is deliberately split across the target database and the maintenance database. `DROP OWNED` is permitted only after object ownership has been restored; `DROP ROLE` is last and must fail closed if any other database still depends on either role. The baseline capture inventories `pg_shdepend` across the cluster. If Owner/Migrator dependencies exist in databases other than `gametest_ai_e2e`, stop: the supplied cleanup script is intentionally scoped to the E2E database, and each additional database requires its own reviewed cleanup before `DROP ROLE`.
- The current table permission matrix includes DELETE only on `idempotency_records`; physical deletion of `stored_files` remains a separate maintenance operation.
- Future tables need an explicit Runtime grant decision in their migration. Default privileges deliberately do not grant blanket access to Runtime.
- Owner's future function default EXECUTE is revoked globally, not per-schema: PostgreSQL per-schema default ACLs cannot subtract global defaults. Rollback restores the effective PUBLIC EXECUTE default for the newly-created Owner role; this is behaviorally equivalent but not catalog-identical to the original absence of a `pg_default_acl` row.
- Do not run rollback scripts blindly after application traffic resumes. Stop writers, inspect current ownership/ACL state, and restore from the verified backup if rollback cannot be proven safe.

This package is a reviewed starting point, not evidence of a successful migration. Record command output and update the deployment/database documents after each completed phase.
