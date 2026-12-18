\set ON_ERROR_STOP on

DO $$
BEGIN
  IF current_database() <> 'gametest_ai_staging'
     OR session_user <> 'gametest_staging_admin'
     OR NOT EXISTS (
       SELECT 1 FROM pg_roles
       WHERE rolname=session_user AND rolsuper AND rolcanlogin
     ) THEN
    RAISE EXCEPTION 'Fresh authenticated gametest_staging_admin session required on Staging database';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba
    WHERE d.datname=current_database() AND r.rolname='gametest_staging_admin'
  ) THEN
    RAISE EXCEPTION 'Staging database must be owned by DBA before schema transfer';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_namespace
    WHERE nspname='public'
      AND nspowner IN ('gametest_bootstrap'::regrole, 'pg_database_owner'::regrole)
  ) THEN
    RAISE EXCEPTION 'Unexpected public schema owner; refusing ownership transfer';
  END IF;
END
$$;

ALTER SCHEMA public OWNER TO gametest_staging_admin;

SELECT 'STAGING_PUBLIC_SCHEMA_DBA_OWNERSHIP_PASS' AS result;
