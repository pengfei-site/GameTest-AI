\set ON_ERROR_STOP on
-- Emergency-only. Connect to postgres as separately authenticated gametest_admin.
DO $$
BEGIN
  IF current_database()<>'postgres' OR session_user<>'gametest_admin' THEN
    RAISE EXCEPTION 'Connect as gametest_admin to postgres';
  END IF;
END $$;

-- Restores attributes confirmed in the pre-migration catalog audit.
-- BYPASSRLS is intentionally untouched because its original value was not captured.
ALTER ROLE gametest_e2e
  SUPERUSER CREATEDB CREATEROLE LOGIN INHERIT REPLICATION;

SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolcanlogin,rolinherit,rolreplication,rolbypassrls
FROM pg_roles WHERE rolname='gametest_e2e';
