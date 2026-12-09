\set ON_ERROR_STOP on
-- Run using a fresh TCP connection authenticated as gametest_staging_runtime.
BEGIN READ ONLY;

DO $$
BEGIN
  IF current_database() <> 'gametest_ai_staging'
     OR session_user <> 'gametest_staging_runtime'
     OR current_user <> 'gametest_staging_runtime' THEN
    RAISE EXCEPTION 'Expected fresh Staging Runtime login to gametest_ai_staging';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname=session_user
      AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolinherit OR rolreplication OR rolbypassrls)
  ) THEN
    RAISE EXCEPTION 'Staging Runtime role attributes are unsafe';
  END IF;
  IF has_table_privilege(session_user,'public.requirement_documents','UPDATE')
     OR has_table_privilege(session_user,'public.requirement_documents','DELETE')
     OR has_table_privilege(session_user,'public.requirement_document_versions','UPDATE')
     OR has_table_privilege(session_user,'public.requirement_document_versions','DELETE') THEN
    RAISE EXCEPTION 'Runtime must not mutate append-only requirement history';
  END IF;
  IF has_table_privilege(session_user,'public.alembic_version','SELECT')
     OR has_table_privilege(session_user,'public.alembic_version','UPDATE') THEN
    RAISE EXCEPTION 'Runtime must not access Alembic metadata';
  END IF;
END $$;

SELECT 'STAGING_RUNTIME_LOGIN_PASS' AS result,
       session_user,
       current_database(),
       current_setting('server_version') AS server_version;

ROLLBACK;
