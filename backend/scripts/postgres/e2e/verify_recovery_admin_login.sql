\set ON_ERROR_STOP on
DO $$
DECLARE
  r record;
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF session_user <> 'gametest_admin' OR current_user <> 'gametest_admin' THEN
    RAISE EXCEPTION 'Fresh independent gametest_admin login required';
  END IF;
  SELECT rolsuper, rolcanlogin, rolinherit
    INTO r FROM pg_roles WHERE rolname = session_user;
  IF NOT FOUND OR NOT r.rolsuper OR NOT r.rolcanlogin OR r.rolinherit THEN
    RAISE EXCEPTION 'Recovery administrator role attributes are incorrect';
  END IF;
END
$$;

SELECT 'RECOVERY_ADMIN_LOGIN_PASS' AS result,
       session_user,
       current_user,
       current_database(),
       current_setting('server_version') AS server_version;
