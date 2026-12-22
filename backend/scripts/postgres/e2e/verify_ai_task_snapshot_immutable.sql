\set ON_ERROR_STOP on
BEGIN;

\if :owner_test
SET ROLE gametest_e2e_owner;
\else
DO $$
BEGIN
  IF session_user <> 'gametest_e2e' OR current_user <> 'gametest_e2e' THEN
    RAISE EXCEPTION 'Runtime snapshot test must connect as the non-owner Runtime role';
  END IF;
END;
$$;
\endif

DO $$
DECLARE
  task_id constant uuid := '44444444-4444-4444-8444-444444444444';
  original_snapshot jsonb;
  stored_snapshot jsonb;
BEGIN
  IF current_user NOT IN ('gametest_e2e', 'gametest_e2e_owner') THEN
    RAISE EXCEPTION 'Unexpected execution role: %', current_user;
  END IF;

  SELECT execution_snapshot INTO original_snapshot
  FROM public.ai_tasks
  WHERE id = task_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Snapshot immutability fixture task is missing';
  END IF;

  BEGIN
    UPDATE public.ai_tasks
    SET execution_snapshot = '{"tampered":true}'::jsonb
    WHERE id = task_id;
    RAISE EXCEPTION 'Expected execution_snapshot mutation to be rejected';
  EXCEPTION WHEN SQLSTATE '55000' THEN
    NULL;
  END;

  SELECT execution_snapshot INTO stored_snapshot
  FROM public.ai_tasks
  WHERE id = task_id;
  IF stored_snapshot IS DISTINCT FROM original_snapshot THEN
    RAISE EXCEPTION 'Rejected snapshot update changed the stored value';
  END IF;

  IF current_user = 'gametest_e2e' THEN
    -- Updating the same JSONB value is a permitted no-op.
    UPDATE public.ai_tasks
    SET execution_snapshot = original_snapshot
    WHERE id = task_id;

    -- Worker-owned state, progress, timestamps and error fields remain mutable.
    UPDATE public.ai_tasks
    SET status = 'running',
        progress_current = 2,
        progress_total = 3,
        started_at = now(),
        error_code = 'WORKER_PROGRESS_TEST',
        error_message = 'Worker-owned mutable fields remain writable'
    WHERE id = task_id;

    IF NOT EXISTS (
      SELECT 1 FROM public.ai_tasks
      WHERE id = task_id
        AND execution_snapshot = original_snapshot
        AND status = 'running'
        AND progress_current = 2
        AND progress_total = 3
        AND started_at IS NOT NULL
        AND error_code = 'WORKER_PROGRESS_TEST'
        AND error_message = 'Worker-owned mutable fields remain writable'
    ) THEN
      RAISE EXCEPTION 'Worker-owned task fields did not update as expected';
    END IF;
  END IF;
END;
$$;

\if :owner_test
RESET ROLE;
\endif
COMMIT;

SELECT 'AI_TASK_EXECUTION_SNAPSHOT_IMMUTABLE_PASS' AS result;
