\set ON_ERROR_STOP on
-- WRITE: CREATE DATABASE cannot run inside a transaction block.
-- Connect to maintenance database postgres as gametest_staging_admin.
DO $$
DECLARE
  admin_is_super boolean;
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  SELECT rolsuper INTO admin_is_super FROM pg_roles WHERE rolname=session_user;
  IF session_user <> 'gametest_staging_admin' OR admin_is_super IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'Expected gametest_staging_admin superuser session';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_database WHERE datname='gametest_ai_staging') THEN
    RAISE EXCEPTION 'gametest_ai_staging already exists; refusing CREATE DATABASE';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_staging_owner' AND NOT rolcanlogin AND NOT rolinherit
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_staging_migrator' AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolinherit AND NOT rolreplication AND NOT rolbypassrls
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_staging_runtime' AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolinherit AND NOT rolreplication AND NOT rolbypassrls
  ) THEN
    RAISE EXCEPTION 'Staging role attributes do not match expected provisioning state';
  END IF;
  IF NOT pg_has_role('gametest_staging_migrator','gametest_staging_owner','SET') THEN
    RAISE EXCEPTION 'Migrator cannot SET ROLE Owner';
  END IF;
  IF pg_has_role('gametest_staging_runtime','gametest_staging_owner','MEMBER')
     OR pg_has_role('gametest_staging_runtime','gametest_staging_migrator','MEMBER') THEN
    RAISE EXCEPTION 'Runtime must not be a member of Owner or Migrator';
  END IF;
END $$;

CREATE DATABASE gametest_ai_staging OWNER gametest_staging_owner ENCODING 'UTF8' TEMPLATE template0;
