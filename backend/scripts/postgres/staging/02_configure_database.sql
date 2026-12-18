\set ON_ERROR_STOP on

BEGIN;

SELECT set_config('app.expected_admin', :'admin_user', false);
SELECT set_config('app.expected_db', :'db_name', false);
SELECT set_config('app.expected_owner', :'owner_role', false);
SELECT set_config('app.expected_migrator', :'migrator_role', false);
SELECT set_config('app.expected_runtime', :'runtime_role', false);

DO $$
DECLARE
  admin_role text := current_setting('app.expected_admin');
  owner_role text := current_setting('app.expected_owner');
BEGIN
  IF current_database() <> current_setting('app.expected_db')
     OR session_user <> admin_role
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=admin_role AND rolsuper) THEN
    RAISE EXCEPTION 'Database configuration requires controlled DBA superuser on gametest_ai_staging';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=owner_role AND NOT rolcanlogin AND NOT rolsuper) THEN
    RAISE EXCEPTION 'Staging Owner role missing or unsafe';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','S','f')
  ) THEN
    RAISE EXCEPTION 'Target public schema is not empty; refusing schema ownership change';
  END IF;
END
$$;

ALTER SCHEMA public OWNER TO :"owner_role";
GRANT USAGE, CREATE ON SCHEMA public TO :"owner_role";
GRANT USAGE ON SCHEMA public TO :"runtime_role", :"migrator_role";
REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC;

ALTER DEFAULT PRIVILEGES FOR ROLE :"owner_role"
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

SELECT 'STAGING_DATABASE_OWNER_CONFIGURED_PASS' AS result;

COMMIT;
