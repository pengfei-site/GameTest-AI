\set ON_ERROR_STOP on

DO $$
BEGIN
  IF current_database() <> 'postgres'
     OR session_user <> 'gametest_staging_admin'
     OR NOT EXISTS (
       SELECT 1 FROM pg_roles
       WHERE rolname=session_user AND rolsuper AND rolcanlogin
     ) THEN
    RAISE EXCEPTION 'Fresh authenticated gametest_staging_admin session required';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba
    WHERE d.datname='gametest_ai_staging' AND r.rolname='gametest_bootstrap'
  ) THEN
    RAISE EXCEPTION 'Staging database owner is not the expected initial bootstrap role';
  END IF;
END
$$;

ALTER DATABASE gametest_ai_staging OWNER TO gametest_staging_admin;

SELECT 'STAGING_DATABASE_DBA_OWNERSHIP_PASS' AS result;
