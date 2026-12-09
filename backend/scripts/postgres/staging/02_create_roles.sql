\set ON_ERROR_STOP on
-- WRITE: create Dev-only roles atomically. Connect to postgres as gametest_admin.
BEGIN;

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
  IF EXISTS (SELECT 1 FROM pg_database WHERE datname='gametest_ai_staging') THEN
    RAISE EXCEPTION 'gametest_ai_staging already exists; refusing role provisioning';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname IN ('gametest_staging_owner','gametest_staging_migrator','gametest_staging_runtime')
  ) THEN
    RAISE EXCEPTION 'A Dev role already exists; inspect manually, do not rerun';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database d
    JOIN pg_roles r ON r.oid=d.datdba
    WHERE d.datname='gametest_ai_e2e' AND r.rolname='gametest_e2e_owner'
  ) THEN
    RAISE EXCEPTION 'E2E database owner precondition failed';
  END IF;
END $$;

CREATE ROLE gametest_staging_owner
  NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;

CREATE ROLE gametest_staging_migrator
  LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;

CREATE ROLE gametest_staging_runtime
  LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;

-- PostgreSQL 16: Migrator can explicitly SET ROLE Owner, but does not inherit.
GRANT gametest_staging_owner TO gametest_staging_migrator
  WITH INHERIT FALSE, SET TRUE, ADMIN FALSE;

-- Passwords are intentionally not embedded. Set them interactively with psql \password.

COMMIT;
