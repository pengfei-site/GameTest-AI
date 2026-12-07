\set ON_ERROR_STOP on
-- Restores only the observed pre-migration PUBLIC grants. This does not
-- revoke the explicitly granted Runtime permissions or recreate other ACLs.
BEGIN;
GRANT CONNECT, TEMPORARY ON DATABASE gametest_ai_e2e TO PUBLIC;
GRANT USAGE ON SCHEMA public TO PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO PUBLIC;
COMMIT;
