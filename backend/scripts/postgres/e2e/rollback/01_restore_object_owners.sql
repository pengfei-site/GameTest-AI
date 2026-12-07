\set ON_ERROR_STOP on
-- Stop all E2E writers first. Connect to gametest_ai_e2e as controlled superuser.
BEGIN;
DO $$
BEGIN
  IF current_database()<>'gametest_ai_e2e' THEN RAISE EXCEPTION 'Wrong database'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled superuser required';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e' AND rolcanlogin) THEN
    RAISE EXCEPTION 'Legacy role unavailable';
  END IF;
END $$;

-- PostgreSQL requires the prospective owner to have CREATE on the schema.
GRANT CREATE ON SCHEMA public TO gametest_e2e;
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='public' AND c.relkind='r'
             AND c.relowner='gametest_e2e_owner'::regrole
  LOOP
    EXECUTE format('ALTER TABLE public.%I OWNER TO gametest_e2e',r.relname);
  END LOOP;
  FOR r IN SELECT p.oid::regprocedure AS sig FROM pg_proc p
           JOIN pg_namespace n ON n.oid=p.pronamespace
           WHERE n.nspname='public' AND p.prokind='f'
             AND p.proowner='gametest_e2e_owner'::regrole
  LOOP
    EXECUTE format('ALTER FUNCTION %s OWNER TO gametest_e2e',r.sig);
  END LOOP;
END $$;

-- Enum/range/multirange and domain types are independent schema objects;
-- ALTER TABLE does not restore their owners. Return any such types still
-- owned by the migration Owner to the legacy baseline role before DROP OWNED.
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    SELECT t.typname, t.typtype
    FROM pg_type t
    JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE n.nspname='public'
      AND t.typowner='gametest_e2e_owner'::regrole
      AND t.typtype IN ('e','r','m','d')
    ORDER BY t.typname
  LOOP
    IF r.typtype='d' THEN
      EXECUTE format('ALTER DOMAIN public.%I OWNER TO gametest_e2e',r.typname);
    ELSE
      EXECUTE format('ALTER TYPE public.%I OWNER TO gametest_e2e',r.typname);
    END IF;
  END LOOP;
END $$;

REVOKE CREATE ON SCHEMA public FROM gametest_e2e;
-- Baseline inventory recorded before migration: public was owned by pg_database_owner.
ALTER SCHEMA public OWNER TO pg_database_owner;
COMMIT;
