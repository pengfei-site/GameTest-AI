\set ON_ERROR_STOP on
BEGIN READ ONLY;

DO $$
DECLARE
  r record;
  rel oid;
  expected_count integer := 0;
BEGIN
  IF current_database()<>'gametest_ai_staging' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_staging';
  END IF;
  IF session_user <> 'gametest_staging_admin'
     OR NOT EXISTS (
       SELECT 1 FROM pg_roles
       WHERE rolname=session_user AND rolsuper AND rolcanlogin
     ) THEN
    RAISE EXCEPTION 'Run catalog verification as authenticated gametest_staging_admin';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_bootstrap' AND rolsuper AND NOT rolcanlogin
  ) THEN
    RAISE EXCEPTION 'Initial bootstrap role gametest_bootstrap must remain a SUPERUSER with NOLOGIN';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_auth_members
    WHERE member='gametest_staging_runtime'::regrole
  ) THEN
    RAISE EXCEPTION 'Runtime must not inherit privileges through role memberships';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_staging_owner' AND NOT rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls
  ) THEN
    RAISE EXCEPTION 'Owner role must be non-login and least-privilege';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_staging_migrator' AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls AND NOT rolinherit
  ) THEN
    RAISE EXCEPTION 'Migrator role must be login-enabled and least-privilege';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_staging_runtime' AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls
  ) THEN
    RAISE EXCEPTION 'Runtime role still has elevated attributes or cannot login';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database
    WHERE datname=current_database()
      AND pg_get_userbyid(datdba)='gametest_staging_owner'
  ) THEN
    RAISE EXCEPTION 'Database owner mismatch';
  END IF;
  IF has_database_privilege('gametest_staging_runtime',current_database(),'CREATE')
     OR has_database_privilege('gametest_staging_runtime',current_database(),'TEMP')
     OR NOT has_database_privilege('gametest_staging_runtime',current_database(),'CONNECT') THEN
    RAISE EXCEPTION 'Runtime database privileges are not least-privilege';
  END IF;
  IF NOT has_schema_privilege('gametest_staging_runtime','public','USAGE')
     OR has_schema_privilege('gametest_staging_runtime','public','CREATE') THEN
    RAISE EXCEPTION 'Runtime schema privileges are not least-privilege';
  END IF;
  IF (SELECT nspowner FROM pg_namespace WHERE nspname='public')
       <> 'gametest_staging_owner'::regrole THEN
    RAISE EXCEPTION 'Schema owner mismatch';
  END IF;

  FOR r IN
    SELECT * FROM (VALUES
      ('users',true,false,false,false),
      ('user_sessions',true,true,true,false),
      ('organizations',true,true,false,false),
      ('memberships',true,true,false,false),
      ('roles',true,false,false,false),
      ('permissions',true,false,false,false),
      ('role_permissions',true,false,false,false),
      ('projects',true,true,true,false),
      ('requirement_documents',true,true,false,false),
      ('requirement_document_versions',true,true,false,false),
      ('requirement_analyses',true,true,true,false),
      ('requirement_questions',true,true,false,false),
      ('question_resolution_events',true,true,false,false),
      ('ai_provider_catalog',true,false,false,false),
      ('ai_provider_configs',true,true,true,false),
      ('ai_model_configs',true,true,true,false),
      ('prompt_templates',true,true,true,false),
      ('prompt_versions',true,true,false,false),
      ('ai_tasks',true,true,false,false),
      ('ai_task_attempts',true,true,true,false),
      ('ai_task_events',true,true,false,false),
      ('outbox_events',true,true,true,false),
      ('idempotency_records',true,true,false,true),
      ('ai_worker_heartbeats',true,true,true,false),
      ('stored_files',true,true,true,false),
      ('test_point_generation_batches',true,true,true,false),
      ('test_points',true,true,true,false),
      ('test_point_versions',true,true,false,false),
      ('test_case_generation_batches',true,true,true,false),
      ('test_point_snapshots',true,true,false,false),
      ('test_case_generation_items',true,true,true,false),
      ('test_cases',true,true,true,false),
      ('test_case_versions',true,true,false,false)
    ) AS x(table_name,sel,ins,upd,del)
  LOOP
    expected_count := expected_count + 1;
    SELECT c.oid INTO rel
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname=r.table_name AND c.relkind='r';
    IF rel IS NULL THEN
      RAISE EXCEPTION 'Missing expected table public.%',r.table_name;
    END IF;
    IF has_table_privilege('gametest_staging_runtime',rel,'SELECT') IS DISTINCT FROM r.sel
       OR has_table_privilege('gametest_staging_runtime',rel,'INSERT') IS DISTINCT FROM r.ins
       OR has_table_privilege('gametest_staging_runtime',rel,'UPDATE') IS DISTINCT FROM r.upd
       OR has_table_privilege('gametest_staging_runtime',rel,'DELETE') IS DISTINCT FROM r.del
       OR has_table_privilege('gametest_staging_runtime',rel,'TRUNCATE')
       OR has_table_privilege('gametest_staging_runtime',rel,'REFERENCES')
       OR has_table_privilege('gametest_staging_runtime',rel,'TRIGGER') THEN
      RAISE EXCEPTION 'Effective Runtime privilege mismatch on public.%',r.table_name;
    END IF;
  END LOOP;
  IF has_table_privilege('gametest_staging_runtime','public.ai_tasks','UPDATE') THEN
    RAISE EXCEPTION 'Runtime must not have table-level UPDATE on ai_tasks';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_attribute a
    WHERE a.attrelid='public.ai_tasks'::regclass
      AND a.attnum>0 AND NOT a.attisdropped
      AND has_column_privilege('gametest_staging_runtime','public.ai_tasks',a.attname,'UPDATE')
      AND a.attname NOT IN ('status','progress_current','progress_total','cancel_requested_at','error_code','error_message','started_at','finished_at')
  ) THEN
    RAISE EXCEPTION 'Runtime has unexpected column UPDATE privilege on ai_tasks';
  END IF;
  IF EXISTS (
    SELECT allowed.column_name
    FROM unnest(ARRAY['status','progress_current','progress_total','cancel_requested_at','error_code','error_message','started_at','finished_at']) AS allowed(column_name)
    WHERE NOT has_column_privilege('gametest_staging_runtime','public.ai_tasks',allowed.column_name,'UPDATE')
  ) THEN
    RAISE EXCEPTION 'Runtime is missing an allowed ai_tasks column UPDATE privilege';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger t
    JOIN pg_class c ON c.oid=t.tgrelid
    JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname='ai_tasks'
      AND t.tgname='trg_ai_tasks_execution_snapshot_immutable'
      AND NOT t.tgisinternal AND t.tgenabled='O'
  ) THEN
    RAISE EXCEPTION 'AITask execution_snapshot immutability trigger is missing or disabled';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_trigger t
    JOIN pg_class c ON c.oid=t.tgrelid
    JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname='ai_tasks'
      AND t.tgname='trg_ai_tasks_execution_snapshot_immutable'
      AND NOT t.tgisinternal AND t.tgenabled='O'
  ) THEN
    RAISE EXCEPTION 'AITask execution_snapshot immutability trigger is missing or disabled';
  END IF;

  IF expected_count<>33 THEN
    RAISE EXCEPTION 'Expected 33 ORM tables, found %',expected_count;
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname='alembic_version'
      AND (has_table_privilege('gametest_staging_runtime',c.oid,'SELECT')
        OR has_table_privilege('gametest_staging_runtime',c.oid,'INSERT')
        OR has_table_privilege('gametest_staging_runtime',c.oid,'UPDATE')
        OR has_table_privilege('gametest_staging_runtime',c.oid,'DELETE'))
  ) THEN RAISE EXCEPTION 'Runtime must not have alembic_version privileges'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.prokind='f'
      AND has_function_privilege('gametest_staging_runtime',p.oid,'EXECUTE')
  ) THEN RAISE EXCEPTION 'Runtime has direct function EXECUTE privilege'; END IF;

  -- Verify that the hardened ACL state is present before any new backup.
  IF EXISTS (
    SELECT 1 FROM pg_database d
    CROSS JOIN LATERAL aclexplode(COALESCE(d.datacl,acldefault('d',d.datdba))) a
    WHERE d.datname=current_database() AND a.grantee=0
  ) THEN RAISE EXCEPTION 'PUBLIC database privileges remain'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_namespace n
    CROSS JOIN LATERAL aclexplode(COALESCE(n.nspacl,acldefault('n',n.nspowner))) a
    WHERE n.nspname='public' AND a.grantee=0
  ) THEN RAISE EXCEPTION 'PUBLIC schema privileges remain'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl,acldefault('r',c.relowner))) a
    WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f') AND a.grantee=0
  ) THEN RAISE EXCEPTION 'PUBLIC relation privileges remain'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl,acldefault('f',p.proowner))) a
    WHERE n.nspname='public' AND a.grantee=0 AND a.privilege_type='EXECUTE'
  ) THEN RAISE EXCEPTION 'PUBLIC function EXECUTE remains'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) a
    WHERE n.nspname='public' AND c.relkind IN ('r','p')
      AND a.grantee='gametest_staging_migrator'::regrole
  ) THEN RAISE EXCEPTION 'Migrator has direct table ACL'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_default_acl d
    CROSS JOIN LATERAL aclexplode(d.defaclacl) a
    WHERE d.defaclobjtype='f' AND a.grantee=0 AND a.privilege_type='EXECUTE'
  ) THEN RAISE EXCEPTION 'PUBLIC function EXECUTE remains in default privileges'; END IF;

  IF (SELECT count(*) FROM pg_constraint
      WHERE contype='f' AND connamespace='public'::regnamespace AND convalidated)<>75
  THEN RAISE EXCEPTION 'Validated FK inventory changed'; END IF;
  IF (SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
      JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND NOT t.tgisinternal AND t.tgenabled='O')<>13
  THEN RAISE EXCEPTION 'Enabled business trigger inventory changed'; END IF;
  IF (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname='public' AND p.prokind='f')<>11
  THEN RAISE EXCEPTION 'Public function inventory changed'; END IF;
END $$;

SELECT 'RUNTIME_ACL_CATALOG_PASS' AS result,
       session_user,current_database(),
       pg_get_userbyid((SELECT datdba FROM pg_database WHERE datname=current_database())) AS database_owner;

SELECT d.datname, pg_get_userbyid(d.datdba) AS database_owner,
       has_database_privilege('gametest_staging_runtime',d.datname,'CONNECT') AS runtime_connect,
       has_database_privilege('gametest_staging_runtime',d.datname,'CREATE') AS runtime_create,
       has_database_privilege('gametest_staging_runtime',d.datname,'TEMPORARY') AS runtime_temp
FROM pg_database d WHERE d.datname='gametest_ai_staging';

SELECT n.nspname, pg_get_userbyid(n.nspowner) AS schema_owner,
       has_schema_privilege('gametest_staging_runtime','public','USAGE') AS runtime_usage,
       has_schema_privilege('gametest_staging_runtime','public','CREATE') AS runtime_create
FROM pg_namespace n WHERE n.nspname='public';

SELECT c.relname,
       has_table_privilege('gametest_staging_runtime',c.oid,'SELECT') AS sel,
       has_table_privilege('gametest_staging_runtime',c.oid,'INSERT') AS ins,
       has_table_privilege('gametest_staging_runtime',c.oid,'UPDATE') AS upd,
       has_table_privilege('gametest_staging_runtime',c.oid,'DELETE') AS del,
       has_table_privilege('gametest_staging_runtime',c.oid,'TRUNCATE') AS trunc,
       has_table_privilege('gametest_staging_runtime',c.oid,'REFERENCES') AS refs,
       has_table_privilege('gametest_staging_runtime',c.oid,'TRIGGER') AS trig,
       pg_get_userbyid(c.relowner) AS owner
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind='r'
ORDER BY c.relname;

SELECT p.oid::regprocedure AS function_name,
       pg_get_userbyid(p.proowner) AS owner,
       has_function_privilege('gametest_staging_runtime',p.oid,'EXECUTE') AS runtime_execute,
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
