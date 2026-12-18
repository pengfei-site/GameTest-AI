\set ON_ERROR_STOP on
\getenv admin_password STAGING_ADMIN_PASSWORD

DO $$
BEGIN
  IF current_database() <> 'postgres'
     OR session_user <> 'gametest_bootstrap'
     OR NOT EXISTS (
       SELECT 1 FROM pg_roles
       WHERE rolname='gametest_bootstrap' AND rolsuper AND rolcanlogin
     ) THEN
    RAISE EXCEPTION 'Initial gametest_bootstrap superuser session required on postgres';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_staging_admin') THEN
    RAISE EXCEPTION 'gametest_staging_admin already exists; inspect manually';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba
    WHERE d.datname='gametest_ai_staging' AND r.rolname='gametest_bootstrap'
  ) THEN
    RAISE EXCEPTION 'Expected fresh Staging database owned by gametest_bootstrap';
  END IF;
END
$$;

CREATE ROLE gametest_staging_admin
  LOGIN SUPERUSER NOINHERIT PASSWORD :'admin_password';

SELECT 'STAGING_DBA_CREATED_PASS' AS result;
