\set ON_ERROR_STOP on
-- Connect to maintenance database postgres as separately authenticated superuser.
DO $$
BEGIN
  IF current_database()<>'postgres' THEN RAISE EXCEPTION 'Connect to postgres'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled superuser required';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_database
                 WHERE datname='gametest_ai_e2e'
                   AND pg_get_userbyid(datdba)='gametest_e2e_owner') THEN
    RAISE EXCEPTION 'Expected current database owner gametest_e2e_owner';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles
                 WHERE rolname='gametest_e2e' AND rolcanlogin AND rolcreatedb) THEN
    RAISE EXCEPTION 'Original database owner role is missing or lacks CREATEDB';
  END IF;
END $$;

-- PostgreSQL 16 ownership transfer requires CREATEDB and SET ROLE capability
-- for the prospective owner. The controlled superuser satisfies the latter;
-- no temporary GRANT CREATE ON DATABASE is required.
SET ROLE gametest_e2e;
RESET ROLE;
ALTER DATABASE gametest_ai_e2e OWNER TO gametest_e2e;

SELECT datname,pg_get_userbyid(datdba) AS database_owner
FROM pg_database WHERE datname='gametest_ai_e2e';
