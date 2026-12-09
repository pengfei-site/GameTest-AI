\set ON_ERROR_STOP on
BEGIN READ ONLY;

SELECT set_config('app.expected_db', :'db_name', false);
SELECT set_config('app.expected_admin', :'admin_user', false);

DO $$
DECLARE
  target_db text := current_setting('app.expected_db');
  admin_role text := current_setting('app.expected_admin');
BEGIN
  IF current_database() <> target_db THEN
    RAISE EXCEPTION 'Connected to unexpected target database';
  END IF;
  IF session_user <> admin_role
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=admin_role AND rolsuper) THEN
    RAISE EXCEPTION 'Authenticated bootstrap superuser identity mismatch';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_namespace
    WHERE nspname='public'
      AND nspowner IN (admin_role::regrole, 'pg_database_owner'::regrole)
  ) THEN
    RAISE EXCEPTION 'Unexpected public schema owner';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_namespace
    WHERE nspname NOT IN ('pg_catalog','information_schema','public')
      AND nspname NOT LIKE 'pg\\_%' ESCAPE '\\'
  ) THEN
    RAISE EXCEPTION 'Target database contains an unexpected user schema';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class WHERE relnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_proc WHERE pronamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_type WHERE typnamespace='public'::regnamespace AND typisdefined)
     OR EXISTS (SELECT 1 FROM pg_operator WHERE oprnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_opclass WHERE opcnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_opfamily WHERE opfnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_collation WHERE collnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_conversion WHERE connamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_ts_dict WHERE dictnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_ts_parser WHERE prsnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_ts_template WHERE tmplnamespace='public'::regnamespace)
     OR EXISTS (SELECT 1 FROM pg_extension WHERE extnamespace='public'::regnamespace)
  THEN
    RAISE EXCEPTION 'Target public schema contains existing objects; refusing first-time provisioning';
  END IF;
END
$$;

SELECT current_database() AS target_database,
       session_user AS bootstrap_session_user,
       pg_get_userbyid(nspowner) AS public_schema_owner
FROM pg_namespace WHERE nspname='public';

ROLLBACK;
