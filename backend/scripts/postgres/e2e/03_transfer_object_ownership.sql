\set ON_ERROR_STOP on
BEGIN;

DO $$
DECLARE n integer;
BEGIN
  IF current_database() <> 'gametest_ai_e2e' THEN RAISE EXCEPTION 'Wrong database'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Run as controlled superuser for this initial migration';
  END IF;
  IF (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND c.relkind='r') <> 34 THEN
    RAISE EXCEPTION 'Expected 34 ordinary tables (33 ORM business + alembic_version)';
  END IF;
  IF (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname='public' AND p.prokind='f') <> 11 THEN
    RAISE EXCEPTION 'Expected exactly 11 public functions';
  END IF;
  IF (SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
      JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND NOT t.tgisinternal) <> 13 THEN
    RAISE EXCEPTION 'Expected exactly 13 user triggers';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
             WHERE n.nspname='public' AND c.relkind='r'
             AND c.relowner <> 'gametest_e2e'::regrole) THEN
    RAISE EXCEPTION 'Unexpected table owner in baseline';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
             WHERE n.nspname='public' AND p.prokind='f'
             AND p.proowner <> 'gametest_e2e'::regrole) THEN
    RAISE EXCEPTION 'Unexpected function owner in baseline';
  END IF;
END $$;

CREATE TEMP TABLE _before_tables ON COMMIT DROP AS
SELECT c.oid, c.relname,
       md5(
         coalesce((SELECT string_agg(
           format('COL|%s|%s|%s|%s|%s|%s|%s',a.attnum,a.attname,
                  format_type(a.atttypid,a.atttypmod),a.attnotnull,
                  a.attidentity,a.attgenerated,a.atttypid),
           E'\n' ORDER BY a.attnum)
           FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped),'')
         || E'\n' ||
         coalesce((SELECT string_agg('IDX|'||pg_get_indexdef(i.indexrelid),E'\n' ORDER BY i.indexrelid)
           FROM pg_index i WHERE i.indrelid=c.oid),'')
         || E'\n' ||
         coalesce((SELECT string_agg('CON|'||con.contype::text||'|'||con.conname||'|'||
                    pg_get_constraintdef(con.oid,true),E'\n' ORDER BY con.conname)
           FROM pg_constraint con WHERE con.conrelid=c.oid),'')
         || E'\n' || coalesce(array_to_string(c.reloptions,','),'')
       ) AS fingerprint
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind='r';

CREATE TEMP TABLE _before_functions ON COMMIT DROP AS
SELECT p.oid, md5(pg_get_functiondef(p.oid)) AS fingerprint,
       p.prosecdef, p.provolatile
FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE n.nspname='public' AND p.prokind='f';

CREATE TEMP TABLE _before_triggers ON COMMIT DROP AS
SELECT t.oid, t.tgenabled, t.tgfoid, pg_get_triggerdef(t.oid,true) AS definition
FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND NOT t.tgisinternal;

CREATE TEMP TABLE _before_fks ON COMMIT DROP AS
SELECT con.oid, con.convalidated, pg_get_constraintdef(con.oid,true) AS definition
FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND con.contype='f';

CREATE TEMP TABLE _before_revision ON COMMIT DROP AS
SELECT version_num FROM public.alembic_version;

-- PostgreSQL requires the new schema owner to hold CREATE on the schema.
GRANT CREATE ON SCHEMA public TO gametest_e2e_owner;
ALTER SCHEMA public OWNER TO gametest_e2e_owner;
-- Retain explicit DDL privileges for Alembic after ownership transfer.
-- Schema ownership alone does not make has_schema_privilege(CREATE) true.
GRANT USAGE, CREATE ON SCHEMA public TO gametest_e2e_owner;

DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='public' AND c.relkind='r' ORDER BY c.relname
  LOOP
    EXECUTE format('ALTER TABLE public.%I OWNER TO gametest_e2e_owner',r.relname);
  END LOOP;
  FOR r IN SELECT p.oid::regprocedure AS sig FROM pg_proc p
           JOIN pg_namespace n ON n.oid=p.pronamespace
           WHERE n.nspname='public' AND p.prokind='f'
  LOOP
    EXECUTE format('ALTER FUNCTION %s OWNER TO gametest_e2e_owner',r.sig);
  END LOOP;
END $$;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM _before_tables b FULL JOIN (
      SELECT c.oid, md5(
        coalesce((SELECT string_agg(
          format('COL|%s|%s|%s|%s|%s|%s|%s',a.attnum,a.attname,
                 format_type(a.atttypid,a.atttypmod),a.attnotnull,
                 a.attidentity,a.attgenerated,a.atttypid),
          E'\n' ORDER BY a.attnum)
          FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped),'')
        || E'\n' ||
        coalesce((SELECT string_agg('IDX|'||pg_get_indexdef(i.indexrelid),E'\n' ORDER BY i.indexrelid)
          FROM pg_index i WHERE i.indrelid=c.oid),'')
        || E'\n' ||
        coalesce((SELECT string_agg('CON|'||con.contype::text||'|'||con.conname||'|'||
                   pg_get_constraintdef(con.oid,true),E'\n' ORDER BY con.conname)
          FROM pg_constraint con WHERE con.conrelid=c.oid),'')
        || E'\n' || coalesce(array_to_string(c.reloptions,','),'')
      ) AS fingerprint
      FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND c.relkind='r'
    ) a USING(oid) WHERE b.oid IS NULL OR a.oid IS NULL OR b.fingerprint<>a.fingerprint
  ) THEN RAISE EXCEPTION 'Table/column fingerprint changed'; END IF;

  IF EXISTS (
    SELECT 1 FROM _before_functions b FULL JOIN (
      SELECT p.oid, md5(pg_get_functiondef(p.oid)) AS fingerprint,p.prosecdef,p.provolatile
      FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname='public' AND p.prokind='f'
    ) a USING(oid)
    WHERE b.oid IS NULL OR a.oid IS NULL OR b.fingerprint<>a.fingerprint
       OR b.prosecdef<>a.prosecdef OR b.provolatile<>a.provolatile
  ) THEN RAISE EXCEPTION 'Function fingerprint changed'; END IF;

  IF EXISTS (
    SELECT 1 FROM _before_triggers b FULL JOIN (
      SELECT t.oid,t.tgenabled,t.tgfoid,pg_get_triggerdef(t.oid,true) AS definition
      FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
      JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND NOT t.tgisinternal
    ) a USING(oid)
    WHERE b.oid IS NULL OR a.oid IS NULL OR b.tgenabled<>a.tgenabled
       OR b.tgfoid<>a.tgfoid OR b.definition<>a.definition
  ) THEN RAISE EXCEPTION 'Trigger definition/state changed'; END IF;

  IF EXISTS (
    SELECT 1 FROM _before_fks b FULL JOIN (
      SELECT con.oid,con.convalidated,pg_get_constraintdef(con.oid,true) AS definition
      FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid
      JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND con.contype='f'
    ) a USING(oid)
    WHERE b.oid IS NULL OR a.oid IS NULL OR b.convalidated<>a.convalidated
       OR b.definition<>a.definition
  ) THEN RAISE EXCEPTION 'Foreign-key definition/state changed'; END IF;

  IF EXISTS (SELECT version_num FROM _before_revision EXCEPT SELECT version_num FROM public.alembic_version)
     OR EXISTS (SELECT version_num FROM public.alembic_version EXCEPT SELECT version_num FROM _before_revision)
  THEN RAISE EXCEPTION 'Alembic revision changed'; END IF;

  IF EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
             WHERE n.nspname='public' AND c.relkind='r'
             AND c.relowner<>'gametest_e2e_owner'::regrole)
  THEN RAISE EXCEPTION 'Table owner verification failed'; END IF;
  IF EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
             WHERE n.nspname='public' AND p.prokind='f'
             AND p.proowner<>'gametest_e2e_owner'::regrole)
  THEN RAISE EXCEPTION 'Function owner verification failed'; END IF;
END $$;

COMMIT;
