\set ON_ERROR_STOP on
-- READ-ONLY catalog verification. Connect to gametest_ai as gametest_admin.
BEGIN READ ONLY;

DO $$
DECLARE
  r record;
  rel oid;
  revision text;
BEGIN
  IF current_database() <> 'gametest_ai' THEN
    RAISE EXCEPTION 'Connect to gametest_ai';
  END IF;
  IF session_user <> 'gametest_admin'
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Expected gametest_admin superuser session';
  END IF;

  IF (SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database())
       <> 'gametest_dev_owner' THEN
    RAISE EXCEPTION 'Database owner mismatch';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_namespace
    WHERE nspname='public' AND nspowner='gametest_dev_owner'::regrole
  ) THEN
    RAISE EXCEPTION 'Schema owner mismatch';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname='gametest_dev_owner'
      AND NOT rolcanlogin AND NOT rolsuper AND NOT rolcreatedb
      AND NOT rolcreaterole AND NOT rolinherit AND NOT rolreplication
      AND NOT rolbypassrls
  ) THEN RAISE EXCEPTION 'Owner role attributes mismatch'; END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname='gametest_dev_migrator'
      AND rolcanlogin AND NOT rolsuper AND NOT rolcreatedb
      AND NOT rolcreaterole AND NOT rolinherit AND NOT rolreplication
      AND NOT rolbypassrls
  ) OR NOT pg_has_role('gametest_dev_migrator','gametest_dev_owner','SET') THEN
    RAISE EXCEPTION 'Migrator role attributes / SET ROLE membership mismatch';
  END IF;

  IF (
    SELECT count(*) FROM pg_auth_members
    WHERE member='gametest_dev_migrator'::regrole
  ) <> 1 OR NOT EXISTS (
    SELECT 1 FROM pg_auth_members
    WHERE member='gametest_dev_migrator'::regrole
      AND roleid='gametest_dev_owner'::regrole
      AND NOT admin_option
  ) THEN
    RAISE EXCEPTION 'Migrator must have exactly one membership: SET ROLE Owner only';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_auth_members
    WHERE member='gametest_dev_owner'::regrole
  ) THEN RAISE EXCEPTION 'Owner must not inherit other roles'; END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname='gametest_dev'
      AND rolcanlogin AND NOT rolsuper AND NOT rolcreatedb
      AND NOT rolcreaterole AND NOT rolinherit AND NOT rolreplication
      AND NOT rolbypassrls
  ) OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member='gametest_dev'::regrole) THEN
    RAISE EXCEPTION 'Runtime role attributes or membership mismatch';
  END IF;

  IF has_database_privilege('gametest_dev','gametest_ai','CONNECT') IS DISTINCT FROM true
     OR has_database_privilege('gametest_dev','gametest_ai','CREATE')
     OR has_database_privilege('gametest_dev','gametest_ai','TEMP')
     OR NOT has_database_privilege('gametest_dev_migrator','gametest_ai','CONNECT')
     OR has_database_privilege('gametest_dev_migrator','gametest_ai','CREATE')
     OR has_database_privilege('gametest_dev_migrator','gametest_ai','TEMP') THEN
    RAISE EXCEPTION 'Database ACL mismatch';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_database d
    CROSS JOIN LATERAL aclexplode(d.datacl) a
    WHERE d.datname='gametest_ai' AND a.grantee=0
  ) THEN RAISE EXCEPTION 'PUBLIC database ACL remains'; END IF;

  IF has_database_privilege('gametest_dev','gametest_ai_e2e','CONNECT')
     OR has_database_privilege('gametest_dev_migrator','gametest_ai_e2e','CONNECT') THEN
    RAISE EXCEPTION 'Dev roles must not CONNECT to E2E database';
  END IF;

  IF NOT has_schema_privilege('gametest_dev','public','USAGE')
     OR has_schema_privilege('gametest_dev','public','CREATE')
     OR NOT has_schema_privilege('gametest_dev_migrator','public','USAGE')
     OR has_schema_privilege('gametest_dev_migrator','public','CREATE') THEN
    RAISE EXCEPTION 'Schema ACL mismatch';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_namespace n
    CROSS JOIN LATERAL aclexplode(n.nspacl) a
    WHERE n.nspname='public' AND a.grantee=0
  ) THEN RAISE EXCEPTION 'PUBLIC schema ACL remains'; END IF;

  IF (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND c.relkind='r') <> 34 THEN
    RAISE EXCEPTION 'Expected 34 ordinary tables (33 ORM + alembic_version)';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind='r'
      AND pg_get_userbyid(c.relowner)<>'gametest_dev_owner'
  ) THEN RAISE EXCEPTION 'Table owner mismatch'; END IF;

  SELECT version_num INTO revision FROM public.alembic_version;
  IF revision IS DISTINCT FROM '0019_ai_task_snapshot_immutable' THEN
    RAISE EXCEPTION 'Unexpected Alembic revision: %', revision;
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
    SELECT c.oid INTO rel
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname=r.table_name AND c.relkind='r';
    IF rel IS NULL THEN RAISE EXCEPTION 'Missing table public.%',r.table_name; END IF;

    IF has_table_privilege('gametest_dev',rel,'SELECT') IS DISTINCT FROM r.sel
       OR has_table_privilege('gametest_dev',rel,'INSERT') IS DISTINCT FROM r.ins
       OR has_table_privilege('gametest_dev',rel,'UPDATE') IS DISTINCT FROM r.upd
       OR has_table_privilege('gametest_dev',rel,'DELETE') IS DISTINCT FROM r.del
       OR has_table_privilege('gametest_dev',rel,'TRUNCATE')
       OR has_table_privilege('gametest_dev',rel,'REFERENCES')
       OR has_table_privilege('gametest_dev',rel,'TRIGGER')
       OR has_table_privilege('gametest_dev_migrator',rel,'SELECT')
       OR has_table_privilege('gametest_dev_migrator',rel,'INSERT')
       OR has_table_privilege('gametest_dev_migrator',rel,'UPDATE')
       OR has_table_privilege('gametest_dev_migrator',rel,'DELETE')
       OR has_table_privilege('gametest_dev_migrator',rel,'TRUNCATE')
       OR has_table_privilege('gametest_dev_migrator',rel,'REFERENCES')
       OR has_table_privilege('gametest_dev_migrator',rel,'TRIGGER') THEN
      RAISE EXCEPTION 'Runtime or pre-SET ROLE Migrator effective ACL mismatch on public.%',r.table_name;
    END IF;
  END LOOP;
  IF has_table_privilege('gametest_dev','public.ai_tasks','UPDATE') THEN
    RAISE EXCEPTION 'Runtime must not have table-level UPDATE on ai_tasks';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_attribute a
    WHERE a.attrelid='public.ai_tasks'::regclass
      AND a.attnum>0 AND NOT a.attisdropped
      AND has_column_privilege('gametest_dev','public.ai_tasks',a.attname,'UPDATE')
      AND a.attname NOT IN ('status','progress_current','progress_total','cancel_requested_at','error_code','error_message','started_at','finished_at')
  ) THEN
    RAISE EXCEPTION 'Runtime has unexpected column UPDATE privilege on ai_tasks';
  END IF;
  IF EXISTS (
    SELECT allowed.column_name
    FROM unnest(ARRAY['status','progress_current','progress_total','cancel_requested_at','error_code','error_message','started_at','finished_at']) AS allowed(column_name)
    WHERE NOT has_column_privilege('gametest_dev','public.ai_tasks',allowed.column_name,'UPDATE')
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

  IF has_table_privilege('gametest_dev','public.alembic_version','SELECT')
     OR has_table_privilege('gametest_dev','public.alembic_version','INSERT')
     OR has_table_privilege('gametest_dev','public.alembic_version','UPDATE')
     OR has_table_privilege('gametest_dev','public.alembic_version','DELETE') THEN
    RAISE EXCEPTION 'Runtime must not access alembic_version';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind='S'
  ) THEN RAISE EXCEPTION 'Unexpected sequence exists'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.prokind='f'
      AND has_function_privilege('gametest_dev',p.oid,'EXECUTE')
  ) THEN RAISE EXCEPTION 'Runtime has function EXECUTE'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.prokind='f'
      AND has_function_privilege('gametest_dev_migrator',p.oid,'EXECUTE')
  ) THEN RAISE EXCEPTION 'Migrator has function EXECUTE outside SET ROLE'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.prokind='f'
      AND pg_get_userbyid(p.proowner)<>'gametest_dev_owner'
  ) THEN RAISE EXCEPTION 'Function owner mismatch'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.prokind='f'
      AND has_function_privilege('gametest_dev_migrator',p.oid,'EXECUTE')
  ) THEN RAISE EXCEPTION 'Migrator has direct function EXECUTE outside SET ROLE'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_default_acl d
    CROSS JOIN LATERAL aclexplode(d.defaclacl) a
    WHERE d.defaclrole='gametest_dev_owner'::regrole
      AND d.defaclnamespace=0 AND d.defaclobjtype='f' AND a.grantee=0
        AND a.privilege_type='EXECUTE'
  ) THEN RAISE EXCEPTION 'Owner default privileges still grant function EXECUTE to PUBLIC'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(p.proacl) a
    WHERE n.nspname='public' AND a.grantee=0 AND a.privilege_type='EXECUTE'
  ) THEN RAISE EXCEPTION 'PUBLIC function EXECUTE remains'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) a
    WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f')
      AND a.grantee=0
  ) THEN RAISE EXCEPTION 'PUBLIC relation ACL remains'; END IF;

  IF (SELECT count(*) FROM pg_constraint
      WHERE contype='f' AND connamespace='public'::regnamespace AND convalidated) <> 75
  THEN RAISE EXCEPTION 'Validated foreign-key inventory differs from reviewed baseline'; END IF;
  IF (SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
      JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND NOT t.tgisinternal AND t.tgenabled='O') <> 13
  THEN RAISE EXCEPTION 'Enabled business-trigger inventory differs from reviewed baseline'; END IF;
  IF (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname='public' AND p.prokind='f') <> 11
  THEN RAISE EXCEPTION 'Public function inventory differs from reviewed baseline'; END IF;
END $$;

SELECT 'DEV_CATALOG_VERIFY_PASS' AS result,
       session_user, current_database(),
       current_setting('server_version') AS server_version,
       (SELECT version_num FROM public.alembic_version) AS alembic_revision;

SELECT c.relname,
       has_table_privilege('gametest_dev',c.oid,'SELECT') AS sel,
       has_table_privilege('gametest_dev',c.oid,'INSERT') AS ins,
       has_table_privilege('gametest_dev',c.oid,'UPDATE') AS upd,
       has_table_privilege('gametest_dev',c.oid,'DELETE') AS del,
       has_table_privilege('gametest_dev',c.oid,'TRUNCATE') AS trunc,
       has_table_privilege('gametest_dev',c.oid,'REFERENCES') AS refs,
       has_table_privilege('gametest_dev',c.oid,'TRIGGER') AS trig,
       pg_get_userbyid(c.relowner) AS owner
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind='r'
ORDER BY c.relname;

SELECT p.oid::regprocedure AS function_name,
       pg_get_userbyid(p.proowner) AS owner,
       has_function_privilege('gametest_dev',p.oid,'EXECUTE') AS runtime_execute,
       p.prosecdef
FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE n.nspname='public' AND p.prokind='f'
ORDER BY 1;

ROLLBACK;
