\set ON_ERROR_STOP on
-- READ-ONLY provisioning preflight. Connect to maintenance DB as staging admin.
BEGIN READ ONLY;

DO $$
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF current_setting('server_version_num')::integer < 160000
     OR current_setting('server_version_num')::integer >= 170000 THEN
    RAISE EXCEPTION 'Staging role membership contract requires PostgreSQL 16; found %',
      current_setting('server_version');
  END IF;
  IF session_user <> 'gametest_staging_admin'
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper AND rolcanlogin) THEN
    RAISE EXCEPTION 'Expected separately authenticated gametest_staging_admin superuser session';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_bootstrap' AND rolsuper AND NOT rolcanlogin
  ) THEN
    RAISE EXCEPTION 'Initial bootstrap role must remain SUPERUSER NOLOGIN';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_database WHERE datname='gametest_ai_staging') THEN
    RAISE EXCEPTION 'gametest_ai_staging already exists; inspect manually, do not rerun provisioning';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname IN ('gametest_staging_owner','gametest_staging_migrator','gametest_staging_runtime')
  ) THEN
    RAISE EXCEPTION 'One or more Staging roles already exist; inspect manually, do not rerun provisioning';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_auth_members m
    JOIN pg_roles r ON r.oid=m.member
    WHERE r.rolname IN ('gametest_staging_owner','gametest_staging_migrator','gametest_staging_runtime')
  ) THEN
    RAISE EXCEPTION 'Unexpected pre-existing Staging role membership';
  END IF;
END $$;

SELECT 'STAGING_PREFLIGHT_PASS' AS result,
       current_user,
       session_user,
       current_setting('server_version') AS server_version;

ROLLBACK;
