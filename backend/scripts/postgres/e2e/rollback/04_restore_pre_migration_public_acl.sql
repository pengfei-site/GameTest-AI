\set ON_ERROR_STOP on
-- Run only after stopping all writers. Execute before rollback/01 and rollback/02.
-- Restores the observed pre-migration ACL posture; ownership is restored by
-- the following rollback scripts. Connect as the separately authenticated
-- cluster administrator to gametest_ai_e2e.
BEGIN;

DO $$
BEGIN
  IF current_database()<>'gametest_ai_e2e' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_e2e';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled cluster superuser required';
  END IF;
END $$;

-- Remove explicit Runtime/Migrator grants introduced by the forward ACL step.
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM gametest_e2e, postgres;
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM gametest_e2e_migrator;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM gametest_e2e, postgres;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM gametest_e2e_migrator;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM gametest_e2e, postgres;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM gametest_e2e_migrator;

-- Remove redundant explicit owner ACL entries introduced when grants were applied.
-- Ownership itself continues to confer the owner's inherent rights; this restores
-- the baseline NULL table/sequence ACL posture rather than retaining owner ACL rows.
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM gametest_e2e_owner;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM gametest_e2e_owner;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM gametest_e2e_owner;

-- Restore the baseline PUBLIC grants observed before migration.
GRANT CONNECT, TEMPORARY ON DATABASE gametest_ai_e2e TO PUBLIC;
GRANT USAGE ON SCHEMA public TO PUBLIC;

-- Restore the original public-schema owner ACL entry observed in the audit.
GRANT USAGE, CREATE ON SCHEMA public TO pg_database_owner;

-- Runtime and Migrator had no explicit database/schema grants in the baseline.
REVOKE CONNECT, TEMPORARY, CREATE ON DATABASE gametest_ai_e2e FROM gametest_e2e, postgres;
REVOKE CONNECT, TEMPORARY, CREATE ON DATABASE gametest_ai_e2e FROM gametest_e2e_migrator;
REVOKE ALL PRIVILEGES ON SCHEMA public FROM gametest_e2e, postgres;
REVOKE ALL PRIVILEGES ON SCHEMA public FROM gametest_e2e_migrator;

-- PUBLIC function EXECUTE is restored after migration-role cleanup
-- by rollback/07_restore_public_function_execute.sql.

COMMIT;
