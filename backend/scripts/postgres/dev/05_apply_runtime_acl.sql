\set ON_ERROR_STOP on
-- WRITE: run only after Alembic has completed successfully at revision 0019.
-- Connect to gametest_ai as gametest_admin.
BEGIN;

DO $$
DECLARE
  admin_is_super boolean;
  revision text;
BEGIN
  IF current_database() <> 'gametest_ai' THEN
    RAISE EXCEPTION 'Connect to gametest_ai';
  END IF;
  SELECT rolsuper INTO admin_is_super FROM pg_roles WHERE rolname=session_user;
  IF session_user <> 'gametest_admin' OR admin_is_super IS DISTINCT FROM true THEN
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
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_dev' AND rolcanlogin AND NOT rolsuper
      AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolinherit
      AND NOT rolreplication AND NOT rolbypassrls
  ) THEN
    RAISE EXCEPTION 'Runtime role attributes mismatch';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_dev_migrator' AND rolcanlogin AND NOT rolsuper
      AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolinherit
      AND NOT rolreplication AND NOT rolbypassrls
  ) OR NOT pg_has_role('gametest_dev_migrator','gametest_dev_owner','SET') THEN
    RAISE EXCEPTION 'Migrator role attributes or SET ROLE membership mismatch';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_auth_members WHERE member='gametest_dev'::regrole
  ) THEN
    RAISE EXCEPTION 'Runtime must not have role memberships';
  END IF;
  IF to_regclass('public.alembic_version') IS NULL THEN
    RAISE EXCEPTION 'alembic_version missing; run Alembic first';
  END IF;
  SELECT version_num INTO revision FROM public.alembic_version;
  IF revision IS DISTINCT FROM '0019_ai_task_snapshot_immutable' THEN
    RAISE EXCEPTION 'Expected Alembic revision 0019_ai_task_snapshot_immutable, found %', revision;
  END IF;
  IF (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND c.relkind='r') <> 34 THEN
    RAISE EXCEPTION 'Expected 34 ordinary tables (33 ORM + alembic_version)';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind='r'
      AND pg_get_userbyid(c.relowner)<>'gametest_dev_owner'
  ) THEN
    RAISE EXCEPTION 'One or more tables are not owned by gametest_dev_owner';
  END IF;
END $$;

REVOKE ALL PRIVILEGES ON DATABASE gametest_ai FROM PUBLIC, gametest_dev, gametest_dev_migrator;
GRANT CONNECT ON DATABASE gametest_ai TO gametest_dev, gametest_dev_migrator;

REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC, gametest_dev, gametest_dev_migrator;
GRANT USAGE ON SCHEMA public TO gametest_dev, gametest_dev_migrator;

REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public
  FROM PUBLIC, gametest_dev, gametest_dev_migrator;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public
  FROM PUBLIC, gametest_dev, gametest_dev_migrator;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public
  FROM PUBLIC, gametest_dev, gametest_dev_migrator;

GRANT SELECT ON TABLE
  public.users, public.roles, public.permissions, public.role_permissions,
  public.ai_provider_catalog
TO gametest_dev;

GRANT SELECT, INSERT ON TABLE
  public.organizations, public.memberships,
  public.requirement_documents, public.requirement_document_versions,
  public.requirement_questions, public.question_resolution_events,
  public.prompt_versions, public.ai_task_events,
  public.test_point_versions, public.test_point_snapshots,
  public.test_case_versions
TO gametest_dev;

GRANT SELECT, INSERT, UPDATE ON TABLE
  public.user_sessions, public.projects, public.requirement_analyses,
  public.ai_provider_configs, public.ai_model_configs, public.prompt_templates,
public.ai_task_attempts, public.outbox_events,
  public.ai_worker_heartbeats, public.stored_files,
  public.test_point_generation_batches, public.test_points,
  public.test_case_generation_batches, public.test_case_generation_items,
  public.test_cases
TO gametest_dev;

GRANT SELECT, INSERT ON TABLE public.ai_tasks TO gametest_dev;
GRANT UPDATE (status, progress_current, progress_total, cancel_requested_at, error_code, error_message, started_at, finished_at) ON TABLE public.ai_tasks TO gametest_dev;

GRANT SELECT, INSERT, DELETE ON TABLE public.idempotency_records TO gametest_dev;

-- Fail closed if a new/unexpected public relation or owner appears.
DO $$
DECLARE
  r record;
  rel oid;
  actual_count integer;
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
    SELECT c.oid INTO rel
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname=r.table_name AND c.relkind='r';
    IF rel IS NULL THEN
      RAISE EXCEPTION 'Expected table public.% is missing',r.table_name;
    END IF;

    IF has_table_privilege('gametest_dev',rel,'SELECT') IS DISTINCT FROM r.sel
       OR has_table_privilege('gametest_dev',rel,'INSERT') IS DISTINCT FROM r.ins
       OR has_table_privilege('gametest_dev',rel,'UPDATE') IS DISTINCT FROM r.upd
       OR has_table_privilege('gametest_dev',rel,'DELETE') IS DISTINCT FROM r.del
       OR has_table_privilege('gametest_dev',rel,'TRUNCATE')
       OR has_table_privilege('gametest_dev',rel,'REFERENCES')
       OR has_table_privilege('gametest_dev',rel,'TRIGGER') THEN
      RAISE EXCEPTION 'Effective Runtime privilege mismatch on public.%',r.table_name;
    END IF;

    SELECT count(*) INTO actual_count
    FROM aclexplode((SELECT relacl FROM pg_class WHERE oid=rel)) a
    WHERE a.grantee='gametest_dev'::regrole
      AND ((a.privilege_type='SELECT' AND r.sel)
        OR (a.privilege_type='INSERT' AND r.ins)
        OR (a.privilege_type='UPDATE' AND r.upd)
        OR (a.privilege_type='DELETE' AND r.del));
    IF actual_count <> (r.sel::int+r.ins::int+r.upd::int+r.del::int) THEN
      RAISE EXCEPTION 'Direct Runtime ACL mismatch on public.%',r.table_name;
    END IF;
    IF EXISTS (
      SELECT 1 FROM aclexplode((SELECT relacl FROM pg_class WHERE oid=rel)) a
      WHERE a.grantee='gametest_dev'::regrole
        AND NOT ((a.privilege_type='SELECT' AND r.sel)
          OR (a.privilege_type='INSERT' AND r.ins)
          OR (a.privilege_type='UPDATE' AND r.upd)
          OR (a.privilege_type='DELETE' AND r.del))
    ) THEN
      RAISE EXCEPTION 'Unexpected direct Runtime ACL on public.%',r.table_name;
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

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind='r'
      AND c.relname NOT IN (
        'users','user_sessions','organizations','memberships','roles','permissions',
        'role_permissions','projects','requirement_documents','requirement_document_versions',
        'requirement_analyses','requirement_questions','question_resolution_events',
        'ai_provider_catalog','ai_provider_configs','ai_model_configs','prompt_templates',
        'prompt_versions','ai_tasks','ai_task_attempts','ai_task_events','outbox_events',
        'idempotency_records','ai_worker_heartbeats','stored_files',
        'test_point_generation_batches','test_points','test_point_versions',
        'test_case_generation_batches','test_point_snapshots','test_case_generation_items',
        'test_cases','test_case_versions','alembic_version'
      )
  ) THEN
    RAISE EXCEPTION 'Unexpected public ordinary table found; update reviewed allowlist first';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) a
    WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f')
      AND a.grantee=0
  ) THEN
    RAISE EXCEPTION 'PUBLIC relation ACL remains';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    CROSS JOIN LATERAL aclexplode(p.proacl) a
    WHERE n.nspname='public' AND a.grantee=0 AND a.privilege_type='EXECUTE'
  ) THEN
    RAISE EXCEPTION 'PUBLIC function EXECUTE remains';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.prokind='f'
      AND has_function_privilege('gametest_dev',p.oid,'EXECUTE')
  ) THEN
    RAISE EXCEPTION 'Runtime has effective direct function EXECUTE';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind='S'
  ) THEN
    RAISE EXCEPTION 'Unexpected sequence found; review before granting any sequence ACL';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname='alembic_version'
      AND (has_table_privilege('gametest_dev',c.oid,'SELECT')
        OR has_table_privilege('gametest_dev',c.oid,'INSERT')
        OR has_table_privilege('gametest_dev',c.oid,'UPDATE')
        OR has_table_privilege('gametest_dev',c.oid,'DELETE'))
  ) THEN
    RAISE EXCEPTION 'Runtime must not access alembic_version';
  END IF;
END $$;

COMMIT;
