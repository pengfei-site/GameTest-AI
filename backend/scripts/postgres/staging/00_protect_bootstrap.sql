\set ON_ERROR_STOP on
-- Run from a NEW connection authenticated as gametest_staging_admin, after
-- setting and verifying its password. This disables the initial bootstrap login.

DO $$
BEGIN
  IF current_database() <> 'postgres'
     OR session_user <> 'gametest_staging_admin'
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper AND rolcanlogin) THEN
    RAISE EXCEPTION 'Fresh gametest_staging_admin superuser session required';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_bootstrap' AND rolsuper AND rolcanlogin
  ) THEN
    RAISE EXCEPTION 'Expected initial bootstrap role still login-enabled';
  END IF;
END $$;

ALTER ROLE gametest_bootstrap NOLOGIN;

SELECT rolname, rolsuper, rolcanlogin
FROM pg_roles
WHERE rolname IN ('gametest_bootstrap','gametest_staging_admin')
ORDER BY rolname;
