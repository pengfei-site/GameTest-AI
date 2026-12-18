\set ON_ERROR_STOP on
-- Run against maintenance database postgres as the existing gametest_e2e
-- superuser. This creates a SUPERUSER role with NOLOGIN first: no password
-- or network login is enabled by this file.
DO $$
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF session_user <> 'gametest_e2e' OR current_user <> 'gametest_e2e' THEN
    RAISE EXCEPTION 'Expected the existing gametest_e2e bootstrap superuser';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname = session_user AND rolsuper
  ) THEN
    RAISE EXCEPTION 'Bootstrap session is not a superuser';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gametest_admin') THEN
    RAISE EXCEPTION 'gametest_admin already exists; inspect manually, do not rerun';
  END IF;
END
$$;

CREATE ROLE gametest_admin
  NOLOGIN SUPERUSER NOINHERIT;

SELECT rolname, rolsuper, rolcanlogin, rolinherit
FROM pg_roles WHERE rolname = 'gametest_admin';
