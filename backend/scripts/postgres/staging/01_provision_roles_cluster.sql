\set ON_ERROR_STOP on
\getenv migrator_password APP_MIGRATOR_PASSWORD
\getenv runtime_password APP_RUNTIME_PASSWORD

BEGIN;

SELECT set_config('app.expected_admin', :'admin_user', false);
SELECT set_config('app.expected_db', :'db_name', false);
SELECT set_config('app.expected_owner', :'owner_role', false);
SELECT set_config('app.expected_migrator', :'migrator_role', false);
SELECT set_config('app.expected_runtime', :'runtime_role', false);

DO $$
DECLARE
  admin_role text := current_setting('app.expected_admin');
  target_db text := current_setting('app.expected_db');
  owner_role text := current_setting('app.expected_owner');
  migrator_role text := current_setting('app.expected_migrator');
  runtime_role text := current_setting('app.expected_runtime');
BEGIN
  IF current_database() <> 'postgres'
     OR session_user <> admin_role
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=admin_role AND rolsuper AND rolcanlogin) THEN
    RAISE EXCEPTION 'Provisioning requires the authenticated controlled DBA superuser on postgres';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba
    WHERE d.datname=target_db AND r.rolname=admin_role
  ) THEN
    RAISE EXCEPTION 'Target database owner changed since preflight';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN (owner_role,migrator_role,runtime_role)) THEN
    RAISE EXCEPTION 'Target roles already exist; refusing non-idempotent provisioning';
  END IF;
END
$$;

CREATE ROLE :"owner_role"
  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

CREATE ROLE :"migrator_role"
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  NOINHERIT PASSWORD :'migrator_password';

GRANT :"owner_role" TO :"migrator_role"
  WITH INHERIT FALSE, SET TRUE, ADMIN FALSE;

CREATE ROLE :"runtime_role"
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  NOINHERIT PASSWORD :'runtime_password';

ALTER DATABASE :"db_name" OWNER TO :"owner_role";
REVOKE ALL PRIVILEGES ON DATABASE :"db_name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db_name" TO :"migrator_role", :"runtime_role";

SELECT 'STAGING_ROLES_CREATED_PASS' AS result;

COMMIT;
