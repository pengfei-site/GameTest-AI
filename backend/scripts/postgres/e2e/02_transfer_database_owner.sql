\set ON_ERROR_STOP on
-- Connect to database "postgres" as controlled cluster administrator.
DO $$
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled superuser session required';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_owner' AND NOT rolcanlogin AND NOT rolsuper) THEN
    RAISE EXCEPTION 'gametest_e2e_owner missing or unsafe';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_database WHERE datname='gametest_ai_e2e' AND pg_get_userbyid(datdba)='postgres') THEN
    RAISE EXCEPTION 'Expected bootstrap database owner postgres; refusing transfer';
  END IF;
END $$;

-- PostgreSQL 16 requires the executing role to have CREATEDB and be able
-- to SET ROLE to the new owner. This script requires a superuser session;
-- no database-level CREATE grant is needed for ownership transfer.
SET ROLE gametest_e2e_owner;
RESET ROLE;
ALTER DATABASE gametest_ai_e2e OWNER TO gametest_e2e_owner;
SELECT datname, pg_get_userbyid(datdba) AS database_owner
FROM pg_database WHERE datname='gametest_ai_e2e';
