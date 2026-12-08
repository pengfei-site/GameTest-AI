\set ON_ERROR_STOP on
-- One-time local Test database provisioning.
-- Run as gametest_admin against the maintenance database "postgres".
-- This script creates only gametest_test and gametest_ai_test.
-- It never drops, alters, migrates, or connects to Dev/E2E/restore databases.

DO $$
DECLARE
  admin_is_super boolean;
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;

  SELECT rolsuper INTO admin_is_super
  FROM pg_roles
  WHERE rolname = session_user;

  IF session_user <> 'gametest_admin' OR admin_is_super IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'Expected a gametest_admin superuser session';
  END IF;

  IF current_setting('server_version_num')::integer < 160000
     OR current_setting('server_version_num')::integer >= 170000 THEN
    RAISE EXCEPTION 'Expected PostgreSQL 16; found %', current_setting('server_version');
  END IF;

  IF EXISTS (SELECT 1 FROM pg_database WHERE datname = 'gametest_ai_test') THEN
    RAISE EXCEPTION 'gametest_ai_test already exists; refusing to modify it';
  END IF;

  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gametest_test') THEN
    RAISE EXCEPTION 'gametest_test already exists; inspect manually, do not rerun';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_database d
    JOIN pg_roles r ON r.oid = d.datdba
    WHERE d.datname = 'gametest_ai' AND r.rolname = 'gametest_dev_owner'
  ) THEN
    RAISE EXCEPTION 'Dev database owner precondition failed';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_database d
    JOIN pg_roles r ON r.oid = d.datdba
    WHERE d.datname = 'gametest_ai_e2e' AND r.rolname = 'gametest_e2e_owner'
  ) THEN
    RAISE EXCEPTION 'E2E database owner precondition failed';
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'gametest_ai_e2e_restore_acl_20261208')
     OR NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'gametest_ai_e2e_restore_drill_20261207')
     OR NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'gametest_ai_e2e_restore_usb_20261208') THEN
    RAISE EXCEPTION 'One or more inventoried E2E restore databases are missing; refusing provisioning';
  END IF;
END $$;

CREATE ROLE gametest_test
  LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;

-- Enter a unique local Test password twice when prompted.
-- It is intentionally not stored in this repository or printed by the script.
\password gametest_test

-- The database remains owned/administered by gametest_admin.
CREATE DATABASE gametest_ai_test
  OWNER gametest_admin
  ENCODING 'UTF8'
  TEMPLATE template0;

REVOKE ALL PRIVILEGES ON DATABASE gametest_ai_test FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE gametest_ai_test TO gametest_test;

\connect gametest_ai_test

REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO gametest_test;

DO $$
BEGIN
  IF current_database() <> 'gametest_ai_test' THEN
    RAISE EXCEPTION 'Connected to unexpected database after creation';
  END IF;

  IF (SELECT pg_get_userbyid(datdba)
      FROM pg_database WHERE datname = current_database()) <> 'gametest_admin' THEN
    RAISE EXCEPTION 'Test database owner must be gametest_admin';
  END IF;

  IF NOT has_database_privilege('gametest_test', current_database(), 'CONNECT')
     OR NOT has_schema_privilege('gametest_test', 'public', 'USAGE')
     OR NOT has_schema_privilege('gametest_test', 'public', 'CREATE') THEN
    RAISE EXCEPTION 'Test runtime database/schema privileges are incomplete';
  END IF;

  IF has_database_privilege('gametest_test', 'gametest_ai', 'CONNECT')
     OR has_database_privilege('gametest_test', 'gametest_ai_e2e', 'CONNECT') THEN
    RAISE EXCEPTION 'Test role must not connect to Dev or E2E databases';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname = 'gametest_test'
      AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolinherit
           OR rolreplication OR rolbypassrls OR NOT rolcanlogin)
  ) THEN
    RAISE EXCEPTION 'Test role attributes do not match the least-privilege contract';
  END IF;
END $$;

SELECT 'LOCAL_TEST_DATABASE_PROVISION_PASS' AS result,
       current_database(),
       session_user,
       (SELECT pg_get_userbyid(datdba)
        FROM pg_database WHERE datname = current_database()) AS database_owner;

SELECT datname, pg_get_userbyid(datdba) AS owner
FROM pg_database
WHERE datname IN (
  'gametest_ai',
  'gametest_ai_e2e',
  'gametest_ai_test',
  'gametest_ai_e2e_restore_acl_20261208',
  'gametest_ai_e2e_restore_drill_20261207',
  'gametest_ai_e2e_restore_usb_20261208'
)
ORDER BY datname;
