\set ON_ERROR_STOP on
\set QUIET on
\pset pager off
\pset format unaligned
\pset tuples_only on

BEGIN READ ONLY;

DO $$
BEGIN
  IF current_database() NOT LIKE 'gametest_ai_staging%' THEN
    RAISE EXCEPTION 'Unexpected database for Staging data manifest: %', current_database();
  END IF;
  IF current_setting('server_version_num')::integer / 10000 <> 16 THEN
    RAISE EXCEPTION 'Expected PostgreSQL major version 16';
  END IF;
  IF session_user <> 'gametest_staging_admin'
     OR NOT EXISTS (
       SELECT 1 FROM pg_roles
       WHERE rolname=session_user AND rolsuper AND rolcanlogin
     ) THEN
    RAISE EXCEPTION 'Capture Staging data manifest using authenticated gametest_staging_admin';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_bootstrap' AND rolsuper AND NOT rolcanlogin
  ) THEN
    RAISE EXCEPTION 'Initial bootstrap role must remain SUPERUSER NOLOGIN';
  END IF;
END
$$;

SELECT jsonb_pretty(jsonb_build_object(
  'format_version', 1,
  'server_version_num', current_setting('server_version_num')::integer,
  'alembic_revision', (SELECT version_num FROM public.alembic_version),
  'table_row_counts', (
    SELECT jsonb_object_agg(table_name, row_count ORDER BY table_name)
    FROM (
      SELECT table_name,
        ((xpath('/table/row/count/text()',
          query_to_xml(format('SELECT count(*) AS count FROM public.%I', table_name), false, true, '')
        ))[1]::text)::bigint AS row_count
      FROM unnest(ARRAY[
        'users','user_sessions','organizations','memberships','roles','permissions',
        'role_permissions','projects','requirement_documents','requirement_document_versions',
        'requirement_analyses','requirement_analysis_modules',
        'requirement_questions','question_resolution_events',
        'ai_provider_catalog','ai_provider_configs','ai_model_configs','prompt_templates',
        'prompt_versions','ai_tasks','ai_task_attempts','ai_task_events','outbox_events',
        'idempotency_records','ai_worker_heartbeats','stored_files',
        'test_point_generation_batches','test_points','test_point_versions',
        'test_case_generation_batches','test_point_snapshots','test_case_generation_items',
        'test_cases','test_case_versions'
      ]::text[]) AS table_name
    ) counts
  )
));

ROLLBACK;
