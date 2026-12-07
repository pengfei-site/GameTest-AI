\set ON_ERROR_STOP on
-- Connect to database "postgres" as controlled cluster administrator.
DO $$
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Controlled superuser session required';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_e2e_owner' AND NOT rolcanlogin AND NOT rolsuper) THEN
    RAISE EXCEPTION 'gametest_e2e_owner missing or unsafe';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_database WHERE datname='gametest_ai_e2e' AND pg_get_userbyid(datdba)='gametest_e2e') THEN
    RAISE EXCEPTION 'Unexpected current database owner; refusing transfer';
  END IF;
END $$;

-- PostgreSQL requires the new owner to have CREATE on the database before transfer.
GRANT CREATE ON DATABASE gametest_ai_e2e TO gametest_e2e_owner;
ALTER DATABASE gametest_ai_e2e OWNER TO gametest_e2e_owner;
-- The new owner has inherent database privileges; remove the temporary ACL entry.
REVOKE CREATE ON DATABASE gametest_ai_e2e FROM gametest_e2e_owner;

SELECT datname, pg_get_userbyid(datdba) AS database_owner
FROM pg_database WHERE datname='gametest_ai_e2e';
