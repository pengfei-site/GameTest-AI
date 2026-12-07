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

- `gametest_admin`: separate cluster administrator, used only for bootstrap/operations.
- `gametest_e2e_owner`: NOLOGIN owner of the E2E database objects.
- `gametest_e2e_migrator`: LOGIN migration identity; may SET ROLE to Owner.
- `gametest_e2e`: existing login, intended Runtime identity only after it is demoted from SUPERUSER and verified.

**Important:** this package deliberately does not create passwords or embed credentials. Role creation and password provisioning must be performed through a secure interactive channel by the operator. The role bootstrap SQL is a separate, explicitly approved action.

## Files and execution order

1. `00_preflight.sql` — read-only checks; run first using the current privileged E2E login.
2. `01_create_roles.sql` — creates Owner and Migrator roles and their membership. This is a database write; inspect and approve before running. It does not create or alter passwords.
3. `02_transfer_database_owner.sql` — connect to maintenance database `postgres`; transfer database ownership.
4. `03_transfer_object_ownership.sql` — connect to `gametest_ai_e2e`; transfer Schema, 34 ordinary tables, and 11 functions in one transaction, with invariants.
5. `04_apply_runtime_acl.sql` — apply PUBLIC revocations and the 34-table Runtime matrix in one transaction.
6. `05_verify_catalog.sql` — read-only catalog verification.
7. `06_demote_legacy_runtime.sql` — last security transition; removes SUPERUSER/CREATEDB/CREATEROLE from legacy login. Run only after separate admin and Migrator access are proven.
8. `rollback/` — rollback scripts. They are recovery tools, not an automatic inverse; see each file's preconditions.

Run from PowerShell, with the repository root as current directory:

```powershell
docker exec -i gametest-ai-local-e2e-postgres-1 psql -X -U gametest_e2e -d gametest_ai_e2e -v ON_ERROR_STOP=1 < .\backend\scripts\postgres\e2e\00_preflight.sql
```

For scripts that connect to `postgres`, set `-d postgres`. The above command is only an example for the read-only preflight; use the correct database and approved administrator identity for each phase.

## Critical implementation caveats

- Database ownership transfer is run against maintenance database `postgres`; it is not part of the target database transaction.
- The 34 ordinary-table count includes `alembic_version`; 33 receive Runtime grants; Runtime receives no privilege on that table.
- Trigger functions are not SECURITY DEFINER. Runtime does not need direct EXECUTE to cause a table trigger to fire. PUBLIC EXECUTE is revoked.
- PostgreSQL ownership confers inherent object privileges; ACL catalog output must be interpreted alongside ownership and role membership.
- Migrator's role membership must permit SET ROLE without automatic privilege inheritance. Verify actual `session_user` and `current_user`.
- The current table permission matrix includes DELETE only on `idempotency_records`; physical deletion of `stored_files` remains a separate maintenance operation.
- Do not run the rollback scripts blindly after application traffic resumes. Stop writers, inspect current ownership/ACL state, and restore from the verified backup if rollback cannot be proven safe.

This package is a reviewed starting point, not evidence of a successful migration. Record command output and update the deployment/database documents after each completed phase.
