\set ON_ERROR_STOP on
-- Run after Migrator credentials are provisioned, using a fresh Migrator login.
-- Connect directly to gametest_ai_staging as gametest_staging_migrator.
DO $$
DECLARE
  m record;
BEGIN
  IF current_database()<>'gametest_ai_staging' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_staging';
  END IF;
  IF session_user<>'gametest_staging_migrator' OR current_user<>'gametest_staging_migrator' THEN
    RAISE EXCEPTION 'Fresh Migrator login required; session_user/current_user mismatch';
  END IF;
  SELECT am.inherit_option,am.set_option,am.admin_option
    INTO m
  FROM pg_auth_members am
  JOIN pg_roles parent_role ON parent_role.oid=am.roleid
  JOIN pg_roles member_role ON member_role.oid=am.member
  WHERE parent_role.rolname='gametest_staging_owner'
    AND member_role.rolname='gametest_staging_migrator';
  IF NOT FOUND OR m.inherit_option OR NOT m.set_option OR m.admin_option THEN
    RAISE EXCEPTION 'Owner membership must be INHERIT FALSE, SET TRUE, ADMIN FALSE';
  END IF;
  IF (SELECT count(*) FROM pg_auth_members
      WHERE member='gametest_staging_migrator'::regrole) <> 1 THEN
    RAISE EXCEPTION 'Migrator must have exactly one role membership (Owner)';
  END IF;
  IF has_schema_privilege(current_user,'public','CREATE') THEN
    RAISE EXCEPTION 'Migrator unexpectedly has schema CREATE before SET ROLE';
  END IF;
END $$;

SET ROLE gametest_staging_owner;
DO $$
BEGIN
  IF session_user<>'gametest_staging_migrator'
     OR current_user<>'gametest_staging_owner' THEN
    RAISE EXCEPTION 'SET ROLE did not establish the expected identity';
  END IF;
  -- This verifier runs after ownership transfer. Migrator must not have
  -- schema CREATE before SET ROLE; Owner must have database/schema DDL rights
  -- after SET ROLE so Alembic can create and alter migration objects.
  IF NOT has_schema_privilege(current_user,'public','CREATE') THEN
    RAISE EXCEPTION 'Owner lacks public CREATE after ownership transfer';
  END IF;
  IF NOT has_database_privilege(current_user,current_database(),'CREATE') THEN
    RAISE EXCEPTION 'Owner lacks database CREATE after ownership transfer';
  END IF;
END $$;

RESET ROLE;
DO $$
BEGIN
  IF session_user<>'gametest_staging_migrator'
     OR current_user<>'gametest_staging_migrator' THEN
    RAISE EXCEPTION 'RESET ROLE did not restore Migrator identity';
  END IF;
END $$;

SELECT 'MIGRATOR_SET_ROLE_PASS' AS result,
       session_user,current_user,current_database();
