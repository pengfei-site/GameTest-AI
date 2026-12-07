\set ON_ERROR_STOP on
-- Execute while connected to the maintenance database (normally postgres)
-- as a controlled cluster administrator. No passwords are created here.

DO $$
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled superuser session required';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_owner')
     OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_migrator') THEN
    RAISE EXCEPTION 'One or more target roles already exist; inspect manually, do not rerun';
  END IF;
END $$;

CREATE ROLE gametest_e2e_owner
  NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

CREATE ROLE gametest_e2e_migrator
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  NOINHERIT;

-- PostgreSQL 16 membership options: Migrator may SET ROLE, but does not
-- automatically inherit Owner privileges. Owner cannot SET ROLE to Migrator.
GRANT gametest_e2e_owner TO gametest_e2e_migrator
  WITH INHERIT FALSE, SET TRUE, ADMIN FALSE;

-- Deliberately do not create/change passwords here.
-- Provision Migrator authentication out-of-band before proceeding.
