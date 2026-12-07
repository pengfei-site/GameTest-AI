\set ON_ERROR_STOP on
-- LOCAL-ONLY transition: run once after gametest_admin has been independently
-- authenticated. The existing gametest_e2e is the cluster bootstrap superuser.
-- CI starts with the standard bootstrap role already named postgres and skips this file.
DO $$
BEGIN
  IF current_database()<>'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_admin' AND rolsuper AND rolcanlogin) THEN
    RAISE EXCEPTION 'gametest_admin must be an independently authenticated superuser';
  END IF;
  IF session_user<>'gametest_admin' OR current_user<>'gametest_admin' THEN
    RAISE EXCEPTION 'Fresh gametest_admin session required; do not rename the current session role';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_e2e' AND rolsuper AND rolcanlogin
  ) THEN
    RAISE EXCEPTION 'Expected original gametest_e2e bootstrap superuser';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='postgres') THEN
    RAISE EXCEPTION 'Role postgres already exists; inspect manually, refusing rename';
  END IF;
END $$;

ALTER ROLE gametest_e2e RENAME TO postgres;

SELECT rolname,rolsuper,rolcanlogin,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls
FROM pg_roles WHERE rolname='postgres';
