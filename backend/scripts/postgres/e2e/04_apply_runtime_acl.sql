\set ON_ERROR_STOP on
BEGIN;

DO $$
BEGIN
  IF current_database()<>'gametest_ai_e2e' THEN RAISE EXCEPTION 'Wrong database'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Run this initial ACL transition as controlled superuser';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e' AND rolcanlogin) THEN
    RAISE EXCEPTION 'Runtime login missing';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_owner' AND NOT rolcanlogin) THEN
    RAISE EXCEPTION 'Owner role missing or can login';
  END IF;
END $$;

REVOKE ALL PRIVILEGES ON DATABASE gametest_ai_e2e FROM PUBLIC;
GRANT CONNECT ON DATABASE gametest_ai_e2e TO gametest_e2e, gametest_e2e_migrator;

REVOKE ALL PRIVILEGES ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO gametest_e2e, gametest_e2e_migrator;

REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;

GRANT SELECT ON TABLE
  public.users, public.roles, public.permissions, public.role_permissions,
  public.ai_provider_catalog
TO gametest_e2e;

GRANT SELECT,INSERT ON TABLE
  public.organizations, public.memberships,
  public.requirement_documents, public.requirement_document_versions,
  public.requirement_questions, public.question_resolution_events,
  public.prompt_versions, public.ai_task_events,
  public.test_point_versions, public.test_point_snapshots,
  public.test_case_versions
TO gametest_e2e;

GRANT SELECT,INSERT,UPDATE ON TABLE
  public.user_sessions, public.projects, public.requirement_analyses,
  public.ai_provider_configs, public.ai_model_configs, public.prompt_templates,
  public.ai_tasks, public.ai_task_attempts, public.outbox_events,
  public.ai_worker_heartbeats, public.stored_files,
  public.test_point_generation_batches, public.test_points,
  public.test_case_generation_batches, public.test_case_generation_items,
  public.test_cases
TO gametest_e2e;

GRANT SELECT,INSERT,DELETE ON TABLE public.idempotency_records TO gametest_e2e;

-- Future objects created as Owner must not grant default access to PUBLIC.
ALTER DEFAULT PRIVILEGES FOR ROLE gametest_e2e_owner IN SCHEMA public
  REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE gametest_e2e_owner IN SCHEMA public
  REVOKE ALL ON SEQUENCES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE gametest_e2e_owner IN SCHEMA public
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- Assertions: exact runtime privilege booleans for every relation.
DO $$
DECLARE r record;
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
      ('ai_tasks',true,true,true,false),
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
    IF NOT has_table_privilege('gametest_e2e',format('public.%I',r.table_name),'SELECT') IS NOT r.sel
       OR NOT has_table_privilege('gametest_e2e',format('public.%I',r.table_name),'INSERT') IS NOT r.ins
       OR NOT has_table_privilege('gametest_e2e',format('public.%I',r.table_name),'UPDATE') IS NOT r.upd
       OR NOT has_table_privilege('gametest_e2e',format('public.%I',r.table_name),'DELETE') IS NOT r.del
    THEN RAISE EXCEPTION 'Runtime privilege matrix mismatch for %',r.table_name; END IF;
  END LOOP;
END $$;

-- Alembic table must not be accessible to Runtime.
DO $$
BEGIN
  IF has_table_privilege('gametest_e2e','public.alembic_version','SELECT')
     OR has_table_privilege('gametest_e2e','public.alembic_version','INSERT')
     OR has_table_privilege('gametest_e2e','public.alembic_version','UPDATE')
     OR has_table_privilege('gametest_e2e','public.alembic_version','DELETE')
  THEN RAISE EXCEPTION 'Runtime has unexpected alembic_version access'; END IF;
END $$;

COMMIT;
