\set ON_ERROR_STOP on
-- Run after rollback/05_cleanup_role_dependencies.sql, connected to postgres.
DO $$
BEGIN
  IF current_database()<>'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled cluster superuser required';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e')
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_owner')
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_migrator') THEN
    RAISE EXCEPTION 'Expected Runtime, Owner and Migrator roles to exist';
  END IF;
END $$;

REVOKE gametest_e2e_owner FROM gametest_e2e_migrator;
DROP ROLE gametest_e2e;
-- DROP ROLE deliberately fails if either role is still referenced in another database.
DROP ROLE gametest_e2e_migrator;
DROP ROLE gametest_e2e_owner;

SELECT rolname FROM pg_roles
WHERE rolname IN ('gametest_e2e','gametest_e2e_owner','gametest_e2e_migrator');
