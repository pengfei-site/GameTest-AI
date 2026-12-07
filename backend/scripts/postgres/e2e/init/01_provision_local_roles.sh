#!/bin/sh
set -eu

: "\${POSTGRES_USER:?PostgreSQL bootstrap user is required}"
: "\${POSTGRES_DB:?PostgreSQL database is required}"
: "\${LOCAL_E2E_ADMIN_PASSWORD:?Set LOCAL_E2E_ADMIN_PASSWORD}"
: "\${LOCAL_E2E_RUNTIME_PASSWORD:?Set LOCAL_E2E_RUNTIME_PASSWORD}"
: "\${LOCAL_E2E_MIGRATOR_PASSWORD:?Set LOCAL_E2E_MIGRATOR_PASSWORD}"

# This entrypoint runs only when the PostgreSQL data directory is initialized
# for the first time. It never runs against an existing named volume.
psql -X -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  -v db_name="$POSTGRES_DB" \
  -v admin_password="$LOCAL_E2E_ADMIN_PASSWORD" \
  -v runtime_password="$LOCAL_E2E_RUNTIME_PASSWORD" \
  -v migrator_password="$LOCAL_E2E_MIGRATOR_PASSWORD" <<'SQL'
CREATE ROLE gametest_admin
  LOGIN SUPERUSER NOINHERIT PASSWORD :'admin_password';

CREATE ROLE gametest_e2e_owner
  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

CREATE ROLE gametest_e2e_migrator
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  NOINHERIT PASSWORD :'migrator_password';

GRANT gametest_e2e_owner TO gametest_e2e_migrator
  WITH INHERIT FALSE, SET TRUE, ADMIN FALSE;

CREATE ROLE gametest_e2e
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  NOINHERIT PASSWORD :'runtime_password';

REVOKE ALL PRIVILEGES ON DATABASE :"db_name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db_name" TO gametest_e2e, gametest_e2e_migrator;

ALTER DATABASE :"db_name" OWNER TO gametest_e2e_owner;
ALTER SCHEMA public OWNER TO gametest_e2e_owner;
GRANT USAGE, CREATE ON SCHEMA public TO gametest_e2e_owner;
GRANT USAGE ON SCHEMA public TO gametest_e2e, gametest_e2e_migrator;

ALTER DEFAULT PRIVILEGES FOR ROLE gametest_e2e_owner
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
SQL
