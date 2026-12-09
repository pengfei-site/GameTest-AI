\set ON_ERROR_STOP on
\set QUIET on
\pset pager off
\pset format unaligned
\pset tuples_only on

-- Read-only, deterministic ACL / ownership manifest for PostgreSQL 16.
-- Database name is intentionally omitted so a restore drill can compare
-- against a differently named isolated database. Database owner and ACL remain included.
BEGIN READ ONLY;

DO $$
BEGIN
  IF current_database() NOT LIKE 'gametest_ai_staging%' THEN
    RAISE EXCEPTION 'Unexpected database for Staging ACL manifest: %', current_database();
  END IF;
  IF current_setting('server_version_num')::integer / 10000 <> 16 THEN
    RAISE EXCEPTION 'Expected PostgreSQL major version 16';
  END IF;
  IF session_user <> 'gametest_staging_admin'
     OR NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper AND rolcanlogin) THEN
    RAISE EXCEPTION 'Capture ACL manifest using authenticated gametest_staging_admin';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gametest_bootstrap' AND rolsuper AND NOT rolcanlogin) THEN
    RAISE EXCEPTION 'Initial bootstrap role must remain SUPERUSER NOLOGIN';
  END IF;
END
$$;

SELECT jsonb_pretty(jsonb_build_object(
  'format_version', 1,
  'server_version_num', current_setting('server_version_num')::integer,
  'database', (
    SELECT jsonb_build_object(
      'owner', pg_get_userbyid(d.datdba),
      'acl', COALESCE((
        SELECT jsonb_agg(jsonb_build_object(
          'grantee', CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END,
          'grantor', pg_get_userbyid(a.grantor),
          'privilege', a.privilege_type,
          'grantable', a.is_grantable
        ) ORDER BY a.grantee, a.privilege_type, a.grantor, a.is_grantable)
        FROM aclexplode(COALESCE(d.datacl, acldefault('d', d.datdba))) a
      ), '[]'::jsonb)
    )
    FROM pg_database d WHERE d.datname=current_database()
  ),
  'roles', COALESCE((
    SELECT jsonb_agg(jsonb_build_object(
      'name', r.rolname,
      'superuser', r.rolsuper,
      'inherit', r.rolinherit,
      'create_role', r.rolcreaterole,
      'create_db', r.rolcreatedb,
      'login', r.rolcanlogin,
      'replication', r.rolreplication,
      'bypass_rls', r.rolbypassrls,
      'connection_limit', r.rolconnlimit,
      'valid_until', r.rolvaliduntil
    ) ORDER BY r.rolname)
    FROM pg_roles r
    WHERE r.rolname IN (
      'gametest_bootstrap','gametest_staging_admin','gametest_staging_runtime',
      'gametest_staging_owner','gametest_staging_migrator'
    )
  ), '[]'::jsonb),
  'memberships', COALESCE((
    SELECT jsonb_agg(jsonb_build_object(
      'granted_role', parent.rolname,
      'member_role', member.rolname,
      'grantor', grantor.rolname,
      'admin_option', m.admin_option,
      'inherit_option', m.inherit_option,
      'set_option', m.set_option
    ) ORDER BY parent.rolname, member.rolname, grantor.rolname)
    FROM pg_auth_members m
    JOIN pg_roles parent ON parent.oid=m.roleid
    JOIN pg_roles member ON member.oid=m.member
    JOIN pg_roles grantor ON grantor.oid=m.grantor
    WHERE parent.rolname IN (
      'gametest_bootstrap','gametest_staging_admin','gametest_staging_runtime',
      'gametest_staging_owner','gametest_staging_migrator'
    )
       OR member.rolname IN (
      'gametest_bootstrap','gametest_staging_admin','gametest_staging_runtime',
      'gametest_staging_owner','gametest_staging_migrator'
    )
  ), '[]'::jsonb),
  'schema', (
    SELECT jsonb_build_object(
      'name', n.nspname,
      'owner', pg_get_userbyid(n.nspowner),
      'acl', COALESCE((
        SELECT jsonb_agg(jsonb_build_object(
          'grantee', CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END,
          'grantor', pg_get_userbyid(a.grantor),
          'privilege', a.privilege_type,
          'grantable', a.is_grantable
        ) ORDER BY a.grantee, a.privilege_type, a.grantor, a.is_grantable)
        FROM aclexplode(COALESCE(n.nspacl, acldefault('n', n.nspowner))) a
      ), '[]'::jsonb)
    )
    FROM pg_namespace n WHERE n.nspname='public'
  ),
  'relations', COALESCE((
    SELECT jsonb_agg(jsonb_build_object(
      'name', c.relname,
      'kind', c.relkind,
      'owner', pg_get_userbyid(c.relowner),
      'acl', CASE WHEN c.relkind IN ('i','I') THEN '[]'::jsonb ELSE COALESCE((
        SELECT jsonb_agg(jsonb_build_object(
          'grantee', CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END,
          'grantor', pg_get_userbyid(a.grantor),
          'privilege', a.privilege_type,
          'grantable', a.is_grantable
        ) ORDER BY a.grantee, a.privilege_type, a.grantor, a.is_grantable)
        FROM aclexplode(COALESCE(
          c.relacl,
          acldefault((CASE WHEN c.relkind='S' THEN 'S' ELSE 'r' END)::"char", c.relowner)
        )) a
      ), '[]'::jsonb) END
    ) ORDER BY c.relkind, c.relname)
    FROM pg_class c
    JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind IN ('r','p','i','I','v','m','S','f')
  ), '[]'::jsonb),
  'functions', COALESCE((
    SELECT jsonb_agg(jsonb_build_object(
      'signature', format('%I.%I(%s)', n.nspname, p.proname,
                          pg_get_function_identity_arguments(p.oid)),
      'kind', p.prokind,
      'owner', pg_get_userbyid(p.proowner),
      'security_definer', p.prosecdef,
      'acl', COALESCE((
        SELECT jsonb_agg(jsonb_build_object(
          'grantee', CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END,
          'grantor', pg_get_userbyid(a.grantor),
          'privilege', a.privilege_type,
          'grantable', a.is_grantable
        ) ORDER BY a.grantee, a.privilege_type, a.grantor, a.is_grantable)
        FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) a
      ), '[]'::jsonb)
    ) ORDER BY p.proname, pg_get_function_identity_arguments(p.oid))
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.prokind IN ('f','p')
  ), '[]'::jsonb),
  'default_privileges', COALESCE((
    SELECT jsonb_agg(jsonb_build_object(
      'grantor_role', pg_get_userbyid(d.defaclrole),
      'schema', CASE WHEN d.defaclnamespace=0 THEN '<GLOBAL>' ELSE n.nspname END,
      'object_type', d.defaclobjtype,
      'acl', COALESCE((
        SELECT jsonb_agg(jsonb_build_object(
          'grantee', CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END,
          'grantor', pg_get_userbyid(a.grantor),
          'privilege', a.privilege_type,
          'grantable', a.is_grantable
        ) ORDER BY a.grantee, a.privilege_type, a.grantor, a.is_grantable)
        FROM aclexplode(d.defaclacl) a
      ), '[]'::jsonb)
    ) ORDER BY d.defaclrole, d.defaclnamespace, d.defaclobjtype)
    FROM pg_default_acl d
    LEFT JOIN pg_namespace n ON n.oid=d.defaclnamespace
    WHERE d.defaclnamespace=0 OR n.nspname='public'
  ), '[]'::jsonb)
));

ROLLBACK;
