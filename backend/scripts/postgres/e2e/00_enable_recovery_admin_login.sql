\set ON_ERROR_STOP on
-- Run only after setting a password interactively with psql \password.
-- This file refuses to enable LOGIN if no password verifier is present.
DO $$
BEGIN
  IF current_database() <> 'postgres' THEN
    RAISE EXCEPTION 'Connect to maintenance database postgres';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_roles WHERE rolname = session_user AND rolsuper
  ) THEN
    RAISE EXCEPTION 'Controlled superuser session required';
  END IF;
  IF NOT EXISTS (
    SELECT 1
    FROM pg_authid
    WHERE rolname = 'gametest_admin'
      AND rolsuper
      AND NOT rolcanlogin
      AND rolpassword IS NOT NULL
  ) THEN
    RAISE EXCEPTION 'Expected NOLOGIN superuser with a configured password; run psql \password first';
  END IF;
END
$$;

ALTER ROLE gametest_admin LOGIN;

SELECT rolname, rolsuper, rolcanlogin, rolinherit
FROM pg_roles WHERE rolname = 'gametest_admin';
