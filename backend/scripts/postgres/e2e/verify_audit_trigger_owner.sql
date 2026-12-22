\set ON_ERROR_STOP on
BEGIN;
SET ROLE gametest_e2e_owner;

DO $$
DECLARE
  audit_id constant uuid := 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  stored_count integer;
BEGIN
  IF current_user <> 'gametest_e2e_owner' THEN
    RAISE EXCEPTION 'Trigger behavior test must SET ROLE to the table owner';
  END IF;

  BEGIN
    UPDATE public.ai_configuration_audit_events
    SET request_id = 'owner-tampered'
    WHERE id = audit_id;
    RAISE EXCEPTION 'Expected append-only trigger to reject owner UPDATE';
  EXCEPTION WHEN SQLSTATE '55000' THEN
    NULL;
  END;

  BEGIN
    DELETE FROM public.ai_configuration_audit_events
    WHERE id = audit_id;
    RAISE EXCEPTION 'Expected append-only trigger to reject owner DELETE';
  EXCEPTION WHEN SQLSTATE '55000' THEN
    NULL;
  END;

  SELECT count(*) INTO stored_count
  FROM public.ai_configuration_audit_events
  WHERE id = audit_id AND request_id = 'runtime-append-only-e2e';
  IF stored_count <> 1 THEN
    RAISE EXCEPTION 'Append-only trigger did not preserve the original audit event';
  END IF;
END;
$$;

RESET ROLE;
COMMIT;
