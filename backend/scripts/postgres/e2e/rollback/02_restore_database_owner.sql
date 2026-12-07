\set ON_ERROR_STOP on
-- Connect to maintenance database postgres as controlled superuser.
DO $$
BEGIN
  IF current_database()<>'postgres' THEN RAISE EXCEPTION 'Connect to postgres'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled superuser required';
  END IF;
END $$;
ALTER DATABASE gametest_ai_e2e OWNER TO gametest_e2e;
