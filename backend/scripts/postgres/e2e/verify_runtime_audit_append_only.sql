\set ON_ERROR_STOP on
BEGIN;

DO $$
DECLARE
  audit_id constant uuid := 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  rejected_insert_id constant uuid := 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  org_id constant uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  actor_id constant uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
  stored_count integer;
BEGIN
  IF session_user <> 'gametest_e2e' THEN
    RAISE EXCEPTION 'Append-only behavior test must connect as Runtime';
  END IF;

  INSERT INTO public.ai_configuration_audit_events (
    id, organization_id, actor_user_id, action, resource_type, resource_id,
    after_snapshot, changed_fields, result, request_id
  ) VALUES (
    audit_id, org_id, actor_id, 'provider.created', 'provider',
    'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee',
    '{"display_name":"Runtime append-only test"}'::jsonb,
    '["display_name"]'::jsonb, 'success', 'runtime-append-only-e2e'
  );

  SELECT count(*) INTO stored_count
  FROM public.ai_configuration_audit_events
  WHERE id = audit_id;
  IF stored_count <> 1 THEN
    RAISE EXCEPTION 'Runtime could not read back its appended audit event';
  END IF;

  BEGIN
    INSERT INTO public.ai_configuration_audit_events (
      id, organization_id, actor_user_id, action, resource_type, resource_id, result
    ) VALUES (
      rejected_insert_id, org_id, actor_id, 'provider.created', 'provider',
      'eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee', 'failure'
    );
    RAISE EXCEPTION 'Expected failure result to be rejected';
  EXCEPTION WHEN check_violation THEN
    NULL;
  END;

  SELECT count(*) INTO stored_count
  FROM public.ai_configuration_audit_events
  WHERE id = rejected_insert_id;
  IF stored_count <> 0 THEN
    RAISE EXCEPTION 'Failure result must not be stored as a configuration audit event';
  END IF;

  BEGIN
    UPDATE public.ai_configuration_audit_events
    SET request_id = 'tampered'
    WHERE id = audit_id;
    RAISE EXCEPTION 'Expected Runtime UPDATE to be rejected by table ACL';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;

  BEGIN
    DELETE FROM public.ai_configuration_audit_events
    WHERE id = audit_id;
    RAISE EXCEPTION 'Expected Runtime DELETE to be rejected by table ACL';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;

  SELECT count(*) INTO stored_count
  FROM public.ai_configuration_audit_events
  WHERE id = audit_id;
  IF stored_count <> 1 THEN
    RAISE EXCEPTION 'Audit history changed after rejected mutation attempts';
  END IF;
END;
$$;

COMMIT;
