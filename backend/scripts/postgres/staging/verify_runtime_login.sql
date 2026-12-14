\set ON_ERROR_STOP on
-- Run over a fresh TCP/password-authenticated connection as the replacement Runtime.
DO $$
DECLARE
  r record;
BEGIN
  IF current_database()<>'gametest_ai_staging' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_staging';
  END IF;
  IF session_user<>'gametest_staging_runtime' OR current_user<>'gametest_staging_runtime' THEN
    RAISE EXCEPTION 'Fresh Runtime login required; session_user/current_user mismatch';
  END IF;
  SELECT rolsuper,rolcreatedb,rolcreaterole,rolcanlogin,
         rolinherit,rolreplication,rolbypassrls
    INTO r FROM pg_roles WHERE rolname=session_user;
  IF NOT FOUND OR r.rolsuper OR r.rolcreatedb OR r.rolcreaterole
     OR NOT r.rolcanlogin OR r.rolinherit OR r.rolreplication OR r.rolbypassrls THEN
    RAISE EXCEPTION 'Runtime role attributes are not least-privilege';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_auth_members WHERE member=session_user::regrole) THEN
    RAISE EXCEPTION 'Runtime must not have role memberships';
  END IF;
  IF NOT has_database_privilege(current_user,current_database(),'CONNECT')
     OR has_database_privilege(current_user,current_database(),'CREATE')
     OR has_database_privilege(current_user,current_database(),'TEMP') THEN
    RAISE EXCEPTION 'Runtime database privileges are not least-privilege';
  END IF;
  IF NOT has_schema_privilege(current_user,'public','USAGE')
     OR has_schema_privilege(current_user,'public','CREATE') THEN
    RAISE EXCEPTION 'Runtime schema privileges are not least-privilege';
  END IF;
  IF NOT has_table_privilege(current_user,'public.users','SELECT') THEN
    RAISE EXCEPTION 'Runtime cannot SELECT public.users';
  END IF;
  IF has_table_privilege(current_user,'public.alembic_version','SELECT')
     OR has_table_privilege(current_user,'public.alembic_version','INSERT')
     OR has_table_privilege(current_user,'public.alembic_version','UPDATE')
     OR has_table_privilege(current_user,'public.alembic_version','DELETE') THEN
    RAISE EXCEPTION 'Runtime must not access public.alembic_version';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.prokind='f'
      AND has_function_privilege(current_user,p.oid,'EXECUTE')
  ) THEN
    RAISE EXCEPTION 'Runtime must not have direct function EXECUTE';
  END IF;
  IF has_table_privilege(current_user,'public.ai_tasks','UPDATE') THEN
    RAISE EXCEPTION 'Runtime must not have table-level UPDATE on ai_tasks';
  END IF;
  IF NOT has_column_privilege(current_user,'public.ai_tasks','status','UPDATE')
     OR NOT has_column_privilege(current_user,'public.ai_tasks','progress_current','UPDATE')
     OR NOT has_column_privilege(current_user,'public.ai_tasks','progress_total','UPDATE')
     OR has_column_privilege(current_user,'public.ai_tasks','execution_snapshot','UPDATE') THEN
    RAISE EXCEPTION 'Runtime ai_tasks column UPDATE allowlist mismatch';
  END IF;
  BEGIN
    UPDATE public.ai_tasks SET execution_snapshot=execution_snapshot WHERE false;
    RAISE EXCEPTION 'Runtime unexpectedly updated execution_snapshot';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;
  UPDATE public.ai_tasks SET status=status WHERE false;
END $$;

SELECT 'RUNTIME_LOGIN_PASS' AS result,
       session_user,current_user,current_database(),
       has_table_privilege(current_user,'public.users','SELECT') AS users_select,
       has_table_privilege(current_user,'public.alembic_version','SELECT') AS alembic_select,
       current_setting('server_version') AS server_version;

SELECT count(*) AS runtime_select_smoke FROM public.users;
