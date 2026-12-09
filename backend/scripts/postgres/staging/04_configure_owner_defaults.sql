\set ON_ERROR_STOP on
-- WRITE: connect to newly created gametest_ai_staging as gametest_staging_admin.
BEGIN;

DO $$
DECLARE
  admin_is_super boolean;
BEGIN
  IF current_database() <> 'gametest_ai_staging' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_staging';
  END IF;
  SELECT rolsuper INTO admin_is_super FROM pg_roles WHERE rolname=session_user;
  IF session_user <> 'gametest_staging_admin' OR admin_is_super IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'Expected gametest_staging_admin superuser session';
  END IF;
  IF (SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database())
       <> 'gametest_staging_owner' THEN
    RAISE EXCEPTION 'Database owner mismatch';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','S')
  ) THEN
    RAISE EXCEPTION 'Fresh Staging database is not empty; refusing owner/default setup';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_namespace
    WHERE nspname='public'
      AND nspowner IN ('pg_database_owner'::regrole,'gametest_staging_owner'::regrole)
  ) THEN
    RAISE EXCEPTION 'Fresh public schema has an unexpected owner';
  END IF;
END $$;

-- Fresh PostgreSQL 16 databases commonly assign public to pg_database_owner.
-- Transfer ownership explicitly so migrations create every object as Staging Owner.
ALTER SCHEMA public OWNER TO gametest_staging_owner;

REVOKE ALL PRIVILEGES ON DATABASE gametest_ai_staging FROM PUBLIC;
GRANT CONNECT ON DATABASE gametest_ai_staging
  TO gametest_staging_migrator, gametest_staging_runtime;

REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public
  TO gametest_staging_migrator, gametest_staging_runtime;

-- The PostgreSQL default is EXECUTE for PUBLIC on newly-created functions.
-- This global per-owner default must be revoked BEFORE Alembic creates functions.
SET ROLE gametest_staging_owner;
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
RESET ROLE;

COMMIT;
