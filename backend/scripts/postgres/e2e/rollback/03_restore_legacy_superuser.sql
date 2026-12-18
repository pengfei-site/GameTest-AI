\set ON_ERROR_STOP on
-- Emergency-only. Connect to postgres as separately authenticated gametest_admin.
DO $$
BEGIN
  IF current_database()<>'postgres' OR session_user<>'gametest_admin' THEN
    RAISE EXCEPTION 'Connect as gametest_admin to postgres';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_authid
    WHERE rolname='postgres' AND rolpassword IS NOT NULL
  ) THEN
    RAISE EXCEPTION 'Bootstrap password verifier is missing; set it interactively with psql \password postgres before restoring LOGIN';
  END IF;
END $$;

-- Restores the elevated attributes confirmed in baseline-20261207-140311.txt.
-- The baseline recorded rolbypassrls=true, so BYPASSRLS must be restored as well.
ALTER ROLE postgres
  SUPERUSER CREATEDB CREATEROLE LOGIN INHERIT REPLICATION BYPASSRLS;

SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolcanlogin,rolinherit,rolreplication,rolbypassrls
FROM pg_roles WHERE rolname='postgres';
