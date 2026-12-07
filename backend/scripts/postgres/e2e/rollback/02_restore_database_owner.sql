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
                 WHERE rolname='gametest_e2e' AND rolcanlogin) THEN
    RAISE EXCEPTION 'Original database owner role is missing or cannot login';
  END IF;
END $$;

-- The forward demotion removes CREATEDB. Restore this baseline attribute
-- before transferring database ownership back. The legacy baseline had
-- CREATEDB=true; this is an intentional rollback restoration, not a grant
-- to the Runtime role during normal operation.
ALTER ROLE gametest_e2e CREATEDB;

-- PostgreSQL 16 ownership transfer requires the executing role to have
-- CREATEDB and be able to SET ROLE to the prospective owner.
SET ROLE gametest_e2e;
RESET ROLE;
ALTER DATABASE gametest_ai_e2e OWNER TO gametest_e2e;

SELECT datname,pg_get_userbyid(datdba) AS database_owner
FROM pg_database WHERE datname='gametest_ai_e2e';
