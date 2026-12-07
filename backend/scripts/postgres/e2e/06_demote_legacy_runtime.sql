\set ON_ERROR_STOP on
-- Final forward security step. The bootstrap superuser cannot be demoted on
-- PostgreSQL 16; retain its SUPERUSER attribute but disable network login.
-- Connect to maintenance database postgres as the separate gametest_admin.
DO $$
BEGIN
  IF current_database()<>'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF session_user<>'gametest_admin' OR current_user<>'gametest_admin' THEN
    RAISE EXCEPTION 'Fresh gametest_admin session required';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='postgres' AND rolsuper
  ) THEN
    RAISE EXCEPTION 'Expected protected bootstrap superuser postgres';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles
    WHERE rolname='gametest_e2e' AND rolcanlogin
      AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
      AND NOT rolreplication AND NOT rolbypassrls AND NOT rolinherit
  ) THEN
    RAISE EXCEPTION 'Replacement Runtime is missing or has unsafe attributes';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_database
    WHERE datname='gametest_ai_e2e'
      AND pg_get_userbyid(datdba)='gametest_e2e_owner'
  ) THEN
    RAISE EXCEPTION 'Database ownership transfer is incomplete';
  END IF;
END $$;

-- Idempotent: repeated local Compose starts may encounter an already-locked bootstrap role.
ALTER ROLE postgres NOLOGIN;

SELECT rolname,rolsuper,rolcreatedb,rolcreaterole,rolcanlogin,
       rolinherit,rolreplication,rolbypassrls
FROM pg_roles WHERE rolname IN ('postgres','gametest_e2e')
ORDER BY rolname;
