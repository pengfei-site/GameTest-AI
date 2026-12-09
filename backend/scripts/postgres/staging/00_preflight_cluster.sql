\set ON_ERROR_STOP on
BEGIN READ ONLY;

SELECT set_config('app.expected_admin', :'admin_user', false);
SELECT set_config('app.expected_db', :'db_name', false);
SELECT set_config('app.expected_owner', :'owner_role', false);
SELECT set_config('app.expected_migrator', :'migrator_role', false);
SELECT set_config('app.expected_runtime', :'runtime_role', false);

DO $$
DECLARE
  admin_role text := current_setting('app.expected_admin');
  target_db text := current_setting('app.expected_db');
  owner_role text := current_setting('app.expected_owner');
  migrator_role text := current_setting('app.expected_migrator');
  runtime_role text := current_setting('app.expected_runtime');
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Preflight must connect to maintenance database postgres';
  END IF;
  IF session_user <> admin_role
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=admin_role AND rolsuper AND rolcanlogin) THEN
    RAISE EXCEPTION 'Authenticated controlled DBA superuser identity mismatch';
  END IF;
  IF current_setting('server_version_num')::integer / 10000 <> 16 THEN
    RAISE EXCEPTION 'Expected PostgreSQL major version 16';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba
    WHERE d.datname=target_db AND r.rolname=admin_role
  ) THEN
    RAISE EXCEPTION 'Target database missing or not owned by controlled DBA role';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname IN (owner_role,migrator_role,runtime_role)
  ) THEN
    RAISE EXCEPTION 'One or more target roles already exist; stop and inspect, do not re-provision';
  END IF;
END
$$;

SELECT current_database() AS maintenance_database,
       session_user AS dba_session_user,
       current_setting('server_version') AS server_version;
SELECT datname, pg_get_userbyid(datdba) AS database_owner
FROM pg_database WHERE datname=current_setting('app.expected_db');

ROLLBACK;
