\set ON_ERROR_STOP on
-- WRITE: CREATE DATABASE cannot run inside a transaction block.
-- Connect to maintenance database postgres as gametest_admin.
DO $$
DECLARE
  admin_is_super boolean;
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  SELECT rolsuper INTO admin_is_super FROM pg_roles WHERE rolname=session_user;
  IF session_user <> 'gametest_admin' OR admin_is_super IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'Expected gametest_admin superuser session';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_database WHERE datname='gametest_ai') THEN
    RAISE EXCEPTION 'gametest_ai already exists; refusing CREATE DATABASE';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_dev_owner' AND NOT rolcanlogin AND NOT rolinherit
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_dev_migrator' AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolinherit AND NOT rolreplication AND NOT rolbypassrls
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_dev' AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolinherit AND NOT rolreplication AND NOT rolbypassrls
  ) THEN
    RAISE EXCEPTION 'Dev role attributes do not match expected provisioning state';
  END IF;
  IF NOT pg_has_role('gametest_dev_migrator','gametest_dev_owner','SET') THEN
    RAISE EXCEPTION 'Migrator cannot SET ROLE Owner';
  END IF;
  IF pg_has_role('gametest_dev','gametest_dev_owner','MEMBER')
     OR pg_has_role('gametest_dev','gametest_dev_migrator','MEMBER') THEN
    RAISE EXCEPTION 'Runtime must not be a member of Owner or Migrator';
  END IF;
END $$;

CREATE DATABASE gametest_ai OWNER gametest_dev_owner ENCODING 'UTF8' TEMPLATE template0;
