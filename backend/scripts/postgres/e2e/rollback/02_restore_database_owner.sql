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
END $$;

-- PostgreSQL requires the prospective owner to have CREATE before transfer.
GRANT CREATE ON DATABASE gametest_ai_e2e TO gametest_e2e;
ALTER DATABASE gametest_ai_e2e OWNER TO gametest_e2e;
-- Remove the temporary explicit grant; the database owner retains inherent rights.
REVOKE CREATE ON DATABASE gametest_ai_e2e FROM gametest_e2e;

SELECT datname,pg_get_userbyid(datdba) AS database_owner
FROM pg_database WHERE datname='gametest_ai_e2e';
