\set ON_ERROR_STOP on
-- One-time bootstrap transition. Connect to maintenance DB as the initial
-- POSTGRES_USER (gametest_bootstrap) created by the official Postgres image.
-- Do not put a password in this file; set the new admin password with \password.

DO $$
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF session_user <> 'gametest_bootstrap'
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper AND rolcanlogin) THEN
    RAISE EXCEPTION 'Expected initial gametest_bootstrap superuser login';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_staging_admin') THEN
    RAISE EXCEPTION 'gametest_staging_admin already exists; inspect manually';
  END IF;
END $$;

CREATE ROLE gametest_staging_admin
  LOGIN SUPERUSER NOINHERIT;
