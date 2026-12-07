\set ON_ERROR_STOP on
-- Run after rollback/06_drop_migration_roles.sql.
-- Reconnect to gametest_ai_e2e as the separately authenticated cluster administrator.
BEGIN;
DO $$
BEGIN
  IF current_database()<>'gametest_ai_e2e' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_e2e';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled cluster superuser required';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles
             WHERE rolname IN ('gametest_e2e_owner','gametest_e2e_migrator')) THEN
    RAISE EXCEPTION 'Migration roles must be dropped before restoring PUBLIC function grants';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
             WHERE n.nspname='public' AND p.prokind='f'
               AND p.proowner<>'gametest_e2e'::regrole) THEN
    RAISE EXCEPTION 'Function ownership must be restored before PUBLIC grants';
  END IF;
END $$;

-- Match PostgreSQL's original effective default function access.
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO PUBLIC;
COMMIT;
