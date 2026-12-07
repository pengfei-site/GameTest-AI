\set ON_ERROR_STOP on
BEGIN READ ONLY;

SELECT d.datname, pg_get_userbyid(d.datdba) AS database_owner,
       has_database_privilege('gametest_e2e',d.datname,'CONNECT') AS runtime_connect,
       has_database_privilege('gametest_e2e',d.datname,'CREATE') AS runtime_create,
       has_database_privilege('gametest_e2e',d.datname,'TEMPORARY') AS runtime_temp
FROM pg_database d WHERE d.datname='gametest_ai_e2e';

SELECT n.nspname, pg_get_userbyid(n.nspowner) AS schema_owner,
       has_schema_privilege('gametest_e2e','public','USAGE') AS runtime_usage,
       has_schema_privilege('gametest_e2e','public','CREATE') AS runtime_create
FROM pg_namespace n WHERE n.nspname='public';

SELECT c.relname,
       has_table_privilege('gametest_e2e',c.oid,'SELECT') AS sel,
       has_table_privilege('gametest_e2e',c.oid,'INSERT') AS ins,
       has_table_privilege('gametest_e2e',c.oid,'UPDATE') AS upd,
       has_table_privilege('gametest_e2e',c.oid,'DELETE') AS del,
       has_table_privilege('gametest_e2e',c.oid,'TRUNCATE') AS trunc,
       has_table_privilege('gametest_e2e',c.oid,'REFERENCES') AS refs,
       has_table_privilege('gametest_e2e',c.oid,'TRIGGER') AS trig,
       pg_get_userbyid(c.relowner) AS owner
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind='r'
ORDER BY c.relname;

SELECT p.oid::regprocedure AS function_name,
       pg_get_userbyid(p.proowner) AS owner,
       has_function_privilege('gametest_e2e',p.oid,'EXECUTE') AS runtime_execute,
       p.prosecdef
FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE n.nspname='public' AND p.prokind='f'
ORDER BY 1;

SELECT t.tgname,c.relname AS table_name,t.tgenabled,
       t.tgfoid::regprocedure AS trigger_function,
       pg_get_triggerdef(t.oid,true) AS trigger_definition
FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND NOT t.tgisinternal
ORDER BY c.relname,t.tgname;

SELECT version_num FROM public.alembic_version;

ROLLBACK;
