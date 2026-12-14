\set ON_ERROR_STOP on
BEGIN;

DO $$
BEGIN
  IF current_database()<>'gametest_ai_staging' THEN RAISE EXCEPTION 'Wrong database'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Run this initial ACL transition as controlled superuser';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_staging_runtime' AND rolcanlogin) THEN
    RAISE EXCEPTION 'Runtime login missing';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_staging_owner' AND NOT rolcanlogin) THEN
    RAISE EXCEPTION 'Owner role missing or can login';
  END IF;
END $$;

REVOKE ALL PRIVILEGES ON DATABASE gametest_ai_staging FROM PUBLIC;
REVOKE ALL PRIVILEGES ON DATABASE gametest_ai_staging
  FROM gametest_bootstrap, gametest_staging_runtime, gametest_staging_migrator;
GRANT CONNECT ON DATABASE gametest_ai_staging TO gametest_staging_runtime, gametest_staging_migrator;

REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC;
REVOKE ALL PRIVILEGES ON SCHEMA public
  FROM gametest_bootstrap, gametest_staging_runtime, gametest_staging_migrator;
GRANT USAGE ON SCHEMA public TO gametest_staging_runtime, gametest_staging_migrator;

REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;

-- Remove ACL entries inherited by the renamed bootstrap identity, then
-- normalize Runtime/Migrator grants before applying the exact Runtime matrix.
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public
  FROM gametest_bootstrap, gametest_staging_runtime, gametest_staging_migrator;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public
  FROM gametest_bootstrap, gametest_staging_runtime, gametest_staging_migrator;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public
  FROM gametest_bootstrap, gametest_staging_runtime, gametest_staging_migrator;

GRANT SELECT ON TABLE
  public.users, public.roles, public.permissions, public.role_permissions,
  public.ai_provider_catalog
TO gametest_staging_runtime;

GRANT SELECT,INSERT ON TABLE
  public.organizations, public.memberships,
  public.requirement_documents, public.requirement_document_versions,
  public.requirement_questions, public.question_resolution_events,
  public.prompt_versions, public.ai_task_events,
  public.test_point_versions, public.test_point_snapshots,
  public.test_case_versions
TO gametest_staging_runtime;

GRANT SELECT,INSERT,UPDATE ON TABLE
  public.user_sessions, public.projects, public.requirement_analyses,
  public.ai_provider_configs, public.ai_model_configs, public.prompt_templates,
public.ai_task_attempts, public.outbox_events,
  public.ai_worker_heartbeats, public.stored_files,
  public.test_point_generation_batches, public.test_points,
  public.test_case_generation_batches, public.test_case_generation_items,
  public.test_cases
TO gametest_staging_runtime;

GRANT SELECT, INSERT ON TABLE public.ai_tasks TO gametest_staging_runtime;
GRANT UPDATE (status, progress_current, progress_total, cancel_requested_at, error_code, error_message, started_at, finished_at) ON TABLE public.ai_tasks TO gametest_staging_runtime;

GRANT SELECT, INSERT, DELETE ON TABLE public.idempotency_records TO gametest_staging_runtime;

-- PostgreSQL's default function EXECUTE is global. A per-schema REVOKE
-- cannot subtract a global default privilege, so revoke it globally for Owner.
-- Tables and sequences have no PUBLIC privileges by PostgreSQL default;
-- avoid creating redundant per-schema default-ACL entries for them.
ALTER DEFAULT PRIVILEGES FOR ROLE gametest_staging_owner
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- Assertions use explicit ACL entries, not has_table_privilege().
-- The bootstrap login is still SUPERUSER at this stage, so has_table_privilege()
-- would report privileges via superuser bypass and is not a valid ACL test here.
DO $$
DECLARE r record;
DECLARE runtime_oid oid := 'gametest_staging_runtime'::regrole;
DECLARE relation_oid oid;
DECLARE expected_count integer := 0;
DECLARE actual_count integer;
BEGIN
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
    SELECT c.oid INTO relation_oid
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname=r.table_name AND c.relkind='r';
    IF relation_oid IS NULL THEN
      RAISE EXCEPTION 'Expected table public.% is missing',r.table_name;
    END IF;

    SELECT count(*) INTO actual_count
    FROM aclexplode((SELECT c.relacl FROM pg_class c WHERE c.oid=relation_oid)) a
    WHERE a.grantee=runtime_oid
      AND (
        (a.privilege_type='SELECT' AND r.sel) OR
        (a.privilege_type='INSERT' AND r.ins) OR
        (a.privilege_type='UPDATE' AND r.upd) OR
        (a.privilege_type='DELETE' AND r.del)
      );

    IF actual_count <> (r.sel::int+r.ins::int+r.upd::int+r.del::int) THEN
      RAISE EXCEPTION 'Runtime ACL mismatch for public.%',r.table_name;
    END IF;

    IF EXISTS (
      SELECT 1
      FROM aclexplode((SELECT c.relacl FROM pg_class c WHERE c.oid=relation_oid)) a
      WHERE a.grantee=runtime_oid
        AND NOT (
          (a.privilege_type='SELECT' AND r.sel) OR
          (a.privilege_type='INSERT' AND r.ins) OR
          (a.privilege_type='UPDATE' AND r.upd) OR
          (a.privilege_type='DELETE' AND r.del)
        )
    ) THEN
      RAISE EXCEPTION 'Runtime has unexpected direct table privilege on public.%',r.table_name;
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

  IF expected_count <> 33 THEN
    RAISE EXCEPTION 'Permission matrix row count changed: %',expected_count;
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) a
    WHERE n.nspname='public' AND c.relkind='r'
      AND a.grantee=runtime_oid AND c.relname='alembic_version'
  ) THEN
    RAISE EXCEPTION 'Runtime has explicit alembic_version ACL';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) a
    WHERE n.nspname='public' AND c.relkind='S'
      AND a.grantee IN (runtime_oid,'gametest_staging_migrator'::regrole)
  ) THEN
    RAISE EXCEPTION 'Runtime or Migrator has direct sequence ACL';
  END IF;
END $$;

-- Verify there are no PUBLIC table/function grants after revocation.
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) a
    WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f')
      AND a.grantee=0
  ) THEN RAISE EXCEPTION 'PUBLIC table ACL remains'; END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(p.proacl) a
    WHERE n.nspname='public' AND a.grantee=0 AND a.privilege_type='EXECUTE'
  ) THEN RAISE EXCEPTION 'PUBLIC function EXECUTE remains'; END IF;
END $$;


-- Fail closed on explicit grants to principals outside the intended ACL
-- allowlists. This prevents legacy direct grants from silently surviving.
DO $$
DECLARE
  owner_oid oid := 'gametest_staging_owner'::regrole;
  runtime_oid oid := 'gametest_staging_runtime'::regrole;
  migrator_oid oid := 'gametest_staging_migrator'::regrole;
BEGIN
  IF EXISTS (
    SELECT 1
    FROM pg_database d
    CROSS JOIN LATERAL aclexplode(d.datacl) a
    WHERE d.datname=current_database()
      AND NOT (
        a.grantee=owner_oid OR
        (a.grantee IN (runtime_oid,migrator_oid)
         AND a.privilege_type='CONNECT')
      )
  ) THEN
    RAISE EXCEPTION 'Unexpected database ACL principal or privilege remains';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM pg_namespace n
    CROSS JOIN LATERAL aclexplode(n.nspacl) a
    WHERE n.nspname='public'
      AND NOT (
        a.grantee IN (n.nspowner,'pg_database_owner'::regrole) OR
        (a.grantee IN (runtime_oid,migrator_oid)
         AND a.privilege_type='USAGE')
      )
  ) THEN
    RAISE EXCEPTION 'Unexpected public schema ACL principal or privilege remains';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM pg_class c
    JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) a
    WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f')
      AND a.grantee NOT IN (c.relowner,runtime_oid)
  ) THEN
    RAISE EXCEPTION 'Unexpected table/view ACL principal remains in public';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM pg_class c
    JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) a
    WHERE n.nspname='public' AND c.relkind='S'
      AND a.grantee<>c.relowner
  ) THEN
    RAISE EXCEPTION 'Unexpected sequence ACL principal remains in public';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(p.proacl) a
    WHERE n.nspname='public'
      AND a.grantee<>p.proowner
  ) THEN
    RAISE EXCEPTION 'Unexpected function ACL principal remains in public';
  END IF;
END $$;

COMMIT;
