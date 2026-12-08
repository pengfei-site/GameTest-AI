#!/bin/sh
set -eu

: "${PGPASSWORD:?Database administrator password is required}"
: "${APP_DB_ADMIN_USER:?Database administrator user is required}"
: "${APP_DB_NAME:?Target database is required}"
: "${APP_DB_OWNER:?Expected database owner is required}"
: "${APP_MIGRATOR_USER:?Migrator role is required}"
: "${APP_RUNTIME_USER:?Runtime role is required}"

psql -X -w -h postgres -U "$APP_DB_ADMIN_USER" -d postgres \
  -v ON_ERROR_STOP=1 \
  -v db_name="$APP_DB_NAME" \
  -v db_owner="$APP_DB_OWNER" \
  -v migrator_user="$APP_MIGRATOR_USER" \
  -v runtime_user="$APP_RUNTIME_USER" <<'SQL'
SELECT set_config('app.expected_db', :'db_name', false);
SELECT set_config('app.expected_owner', :'db_owner', false);
SELECT set_config('app.expected_migrator', :'migrator_user', false);
SELECT set_config('app.expected_runtime', :'runtime_user', false);

DO $$
DECLARE
  expected_db text := current_setting('app.expected_db');
  expected_owner text := current_setting('app.expected_owner');
  expected_migrator text := current_setting('app.expected_migrator');
  expected_runtime text := current_setting('app.expected_runtime');
BEGIN
  IF session_user <> 'gametest_admin'
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Expected authenticated gametest_admin superuser session';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_database d
    JOIN pg_roles r ON r.oid=d.datdba
    WHERE d.datname=expected_db AND r.rolname=expected_owner
  ) THEN
    RAISE EXCEPTION 'Target database % is missing or has an unexpected owner', expected_db;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname=expected_migrator AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls AND NOT rolinherit
  ) THEN
    RAISE EXCEPTION 'Migrator role % is missing or unsafe', expected_migrator;
  END IF;

  IF NOT pg_has_role(expected_migrator, expected_owner, 'SET') THEN
    RAISE EXCEPTION 'Migrator % cannot SET ROLE to Owner %', expected_migrator, expected_owner;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname=expected_runtime AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls AND NOT rolinherit
  ) THEN
    RAISE EXCEPTION 'Runtime role % is missing or unsafe', expected_runtime;
  END IF;

  IF pg_has_role(expected_runtime, expected_owner, 'MEMBER')
     OR pg_has_role(expected_runtime, expected_migrator, 'MEMBER') THEN
    RAISE EXCEPTION 'Runtime role must not inherit Owner or Migrator membership';
  END IF;
END
$$;

\echo DATABASE_PREFLIGHT_PASS
SQL
