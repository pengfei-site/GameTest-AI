\set ON_ERROR_STOP on
-- Emergency-only. Connect to postgres as separate gametest_admin.
DO $$
BEGIN
  IF current_database()<>'postgres' OR session_user<>'gametest_admin' THEN
    RAISE EXCEPTION 'Connect as gametest_admin to postgres';
  END IF;
END $$;
ALTER ROLE gametest_e2e SUPERUSER CREATEDB CREATEROLE NOREPLICATION NOBYPASSRLS;
