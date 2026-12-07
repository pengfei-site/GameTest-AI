\set ON_ERROR_STOP on
-- Run only after rollback/01 and rollback/02 restored legacy ownership.
-- Connect to gametest_ai_e2e as the separately authenticated cluster administrator.
BEGIN;
-- Emit the exact residual ownership dependencies before the fail-closed guard.
SELECT pg_get_userbyid(d.refobjid) AS owner_role,
       d.classid::regclass AS catalog,
       pg_describe_object(d.classid,d.objid,d.objsubid) AS owned_object
FROM pg_shdepend d
WHERE d.dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
  AND d.refclassid='pg_authid'::regclass
  AND d.refobjid IN ('gametest_e2e_owner'::regrole,'gametest_e2e_migrator'::regrole,'gametest_e2e'::regrole)
  AND d.deptype='o'
ORDER BY 1,2,3;
DO $$
DECLARE owner_oid oid := 'gametest_e2e_owner'::regrole;
DECLARE migrator_oid oid := 'gametest_e2e_migrator'::regrole;
DECLARE runtime_oid oid := 'gametest_e2e'::regrole;
BEGIN
  IF current_database()<>'gametest_ai_e2e' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_e2e';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled cluster superuser required';
  END IF;
  IF (SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database())
       <> 'postgres' THEN
    RAISE EXCEPTION 'Restore database owner before cleaning roles';
  END IF;
  IF (SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname='public')
       <> 'pg_database_owner' THEN
    RAISE EXCEPTION 'Restore public schema owner before cleaning roles';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_shdepend
    WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
      AND refclassid='pg_authid'::regclass
      AND refobjid IN (owner_oid,migrator_oid,runtime_oid)
      AND classid <> 'pg_default_acl'::regclass
      AND deptype='o'
  ) THEN
    RAISE EXCEPTION 'Runtime/Owner/Migrator still own database objects; refusing DROP OWNED';
  END IF;
END $$;

-- DROP OWNED removes this database's grants and default-privilege entries.
-- It is safe here only because the ownership assertions above passed.
DROP OWNED BY gametest_e2e;
DROP OWNED BY gametest_e2e_migrator;
DROP OWNED BY gametest_e2e_owner;
COMMIT;
