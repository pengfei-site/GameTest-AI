\set ON_ERROR_STOP on
BEGIN READ ONLY;

DO $$
BEGIN
  IF current_database() <> 'gametest_ai_e2e' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_e2e';
  END IF;
END $$;

SELECT current_database() AS database_name,
       session_user,
       current_user,
       current_setting('server_version') AS server_version;

SELECT d.datname, pg_get_userbyid(d.datdba) AS database_owner
FROM pg_database d WHERE d.datname = current_database();

SELECT r.rolname, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
       r.rolcanlogin, r.rolinherit, r.rolreplication, r.rolbypassrls
FROM pg_roles r
WHERE r.rolname IN ('postgres','gametest_e2e','gametest_admin',
                    'gametest_e2e_owner','gametest_e2e_migrator')
ORDER BY r.rolname;

SELECT c.relkind, count(*) AS object_count
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public'
GROUP BY c.relkind ORDER BY c.relkind;

SELECT count(*) FILTER (WHERE NOT t.tgisinternal) AS trigger_count,
       count(*) FILTER (WHERE NOT t.tgisinternal AND t.tgenabled='O') AS enabled_trigger_count
FROM pg_trigger t
JOIN pg_class c ON c.oid=t.tgrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public';

SELECT count(*) AS public_function_count
FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE n.nspname='public' AND p.prokind='f';

SELECT count(*) AS foreign_key_count,
       count(*) FILTER (WHERE convalidated) AS validated_foreign_key_count
FROM pg_constraint con
JOIN pg_class c ON c.oid=con.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND con.contype='f';

SELECT version_num FROM public.alembic_version;

ROLLBACK;
