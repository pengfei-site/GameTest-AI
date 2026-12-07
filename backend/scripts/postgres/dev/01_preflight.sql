\set ON_ERROR_STOP on
-- READ-ONLY preflight. Connect to maintenance database postgres as gametest_admin.
BEGIN READ ONLY;

DO $$
DECLARE
  admin_is_super boolean;
  e2e_owner text;
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;

  IF current_setting('server_version_num')::integer < 160000
     OR current_setting('server_version_num')::integer >= 170000 THEN
    RAISE EXCEPTION 'Dev role membership syntax requires PostgreSQL 16; found %',
      current_setting('server_version');
  END IF;

  SELECT rolsuper INTO admin_is_super
  FROM pg_roles WHERE rolname = session_user;
  IF session_user <> 'gametest_admin' OR admin_is_super IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'Expected separately authenticated gametest_admin superuser session';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='postgres' AND rolsuper AND NOT rolcanlogin
  ) THEN
    RAISE EXCEPTION 'Bootstrap postgres must remain SUPERUSER NOLOGIN';
  END IF;

  SELECT pg_get_userbyid(datdba) INTO e2e_owner
  FROM pg_database WHERE datname='gametest_ai_e2e';
  IF e2e_owner IS DISTINCT FROM 'gametest_e2e_owner' THEN
    RAISE EXCEPTION 'E2E database missing or owner mismatch; found %', e2e_owner;
  END IF;

  IF EXISTS (SELECT 1 FROM pg_database WHERE datname='gametest_ai') THEN
    RAISE EXCEPTION 'gametest_ai already exists; inspect manually, do not rerun provisioning';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname IN ('gametest_dev_owner','gametest_dev_migrator','gametest_dev')
  ) THEN
    RAISE EXCEPTION 'One or more Dev roles already exist; inspect manually, do not rerun provisioning';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_auth_members m
    JOIN pg_roles r ON r.oid=m.member
    WHERE r.rolname IN ('gametest_dev_owner','gametest_dev_migrator','gametest_dev')
  ) THEN
    RAISE EXCEPTION 'Unexpected pre-existing Dev role membership';
  END IF;
END $$;

SELECT 'DEV_PREFLIGHT_PASS' AS result,
       current_user,
       session_user,
       current_setting('server_version') AS server_version;

SELECT datname, pg_get_userbyid(datdba) AS owner
FROM pg_database
WHERE datname IN ('gametest_ai','gametest_ai_test','gametest_ai_e2e',
                  'gametest_ai_e2e_restore_acl_20261208',
                  'gametest_ai_e2e_restore_usb_20261208')
ORDER BY datname;

ROLLBACK;
