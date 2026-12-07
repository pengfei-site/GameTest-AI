\set ON_ERROR_STOP on
-- Run after the bootstrap role is named postgres and before applying Runtime ACLs.
-- Password is intentionally not embedded; set it interactively with psql \password.
DO $$
BEGIN
  IF current_database()<>'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_admin' AND rolsuper AND rolcanlogin) THEN
    RAISE EXCEPTION 'gametest_admin must be an independently authenticated superuser';
  END IF;
  IF session_user<>'gametest_admin' OR current_user<>'gametest_admin' THEN
    RAISE EXCEPTION 'Fresh gametest_admin login required';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='postgres' AND rolsuper
  ) THEN
    RAISE EXCEPTION 'Protected bootstrap superuser postgres is missing';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e') THEN
    RAISE EXCEPTION 'gametest_e2e already exists; inspect manually, do not overwrite';
  END IF;
END $$;

CREATE ROLE gametest_e2e
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS NOINHERIT;

SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolcanlogin,
       rolinherit,rolreplication,rolbypassrls
FROM pg_roles WHERE rolname='gametest_e2e';
