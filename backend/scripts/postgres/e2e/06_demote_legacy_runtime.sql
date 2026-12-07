\set ON_ERROR_STOP on
-- LAST STEP ONLY. Connect to postgres as separate gametest_admin superuser.
DO $$
BEGIN
  IF current_database()<>'postgres' THEN RAISE EXCEPTION 'Connect to postgres'; END IF;
  IF session_user<>'gametest_admin' THEN RAISE EXCEPTION 'Must use separately provisioned gametest_admin'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_owner' AND NOT rolcanlogin) THEN
    RAISE EXCEPTION 'Owner role check failed';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_migrator' AND rolcanlogin) THEN
    RAISE EXCEPTION 'Migrator role check failed';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_database WHERE datname='gametest_ai_e2e' AND pg_get_userbyid(datdba)='gametest_e2e_owner') THEN
    RAISE EXCEPTION 'Database owner transfer not complete';
  END IF;
END $$;

ALTER ROLE gametest_e2e NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;

SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolcanlogin,rolinherit
FROM pg_roles WHERE rolname='gametest_e2e';
