\set ON_ERROR_STOP on

DO $$
BEGIN
  IF current_database() <> 'postgres'
     OR session_user <> 'gametest_staging_admin'
     OR NOT EXISTS (
       SELECT 1 FROM pg_roles
       WHERE rolname=session_user AND rolsuper AND rolcanlogin
     ) THEN
    RAISE EXCEPTION 'Fresh authenticated gametest_staging_admin session required on postgres';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba
    WHERE d.datname='gametest_ai_staging' AND r.rolname='gametest_staging_admin'
  ) THEN
    RAISE EXCEPTION 'Staging database ownership must be transferred to DBA first';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_bootstrap' AND rolsuper AND rolcanlogin
  ) THEN
    RAISE EXCEPTION 'Expected initial bootstrap login is not enabled';
  END IF;
END
$$;

ALTER ROLE gametest_bootstrap NOLOGIN;

SELECT rolname, rolsuper, rolcanlogin
FROM pg_roles
WHERE rolname IN ('gametest_bootstrap','gametest_staging_admin')
ORDER BY rolname;

SELECT 'STAGING_BOOTSTRAP_LOGIN_DISABLED_PASS' AS result;
