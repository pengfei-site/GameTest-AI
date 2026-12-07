\set ON_ERROR_STOP on
\pset pager off
\pset null '<NULL>'
\pset border 2
\x auto

-- Read-only PostgreSQL 16 E2E baseline inventory.
-- Capture client output to a protected operator-controlled file.
BEGIN READ ONLY;

DO $$
BEGIN
  IF current_database()<>'gametest_ai_e2e' THEN
    RAISE EXCEPTION 'Connect to gametest_ai_e2e';
  END IF;
  IF current_setting('server_version_num')::integer / 10000 <> 16 THEN
    RAISE EXCEPTION 'Expected PostgreSQL major version 16; found %',
      current_setting('server_version');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=session_user AND rolsuper) THEN
    RAISE EXCEPTION 'Run baseline capture using the separately authenticated cluster administrator';
  END IF;
END $;

\echo
\echo '=== 00 SESSION AND SERVER ==='
SELECT current_database() AS database_name,
       session_user,
       current_user,
       current_setting('server_version') AS server_version,
       current_setting('server_version_num') AS server_version_num,
       current_setting('search_path') AS search_path,
       current_setting('row_security') AS row_security,
       current_setting('default_transaction_read_only') AS default_transaction_read_only;

\echo
\echo '=== 01 DATABASE OWNER AND RAW ACL ==='
SELECT d.datname,
       pg_get_userbyid(d.datdba) AS database_owner,
       d.datacl::text AS database_acl_raw,
       d.datconnlimit,
       d.datistemplate,
       d.datallowconn
FROM pg_database d
WHERE d.datname=current_database();

\echo
\echo '=== 02 DATABASE ACL EXPANSION ==='
SELECT d.datname,
       CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_database d
CROSS JOIN LATERAL aclexplode(d.datacl) a
WHERE d.datname=current_database()
ORDER BY grantee, a.privilege_type, grantor;

\echo
\echo '=== 03 RELEVANT ROLE ATTRIBUTES (NO PASSWORD MATERIAL) ==='
SELECT r.rolname,r.rolsuper,r.rolinherit,r.rolcreaterole,r.rolcreatedb,
       r.rolcanlogin,r.rolreplication,r.rolbypassrls,
       r.rolconnlimit,r.rolvaliduntil
FROM pg_roles r
WHERE r.rolname IN ('gametest_e2e','gametest_admin',
                    'gametest_e2e_owner','gametest_e2e_migrator')
ORDER BY r.rolname;

\echo
\echo '=== 04 ALL CLUSTER ROLE MEMBERSHIPS ==='
SELECT parent.rolname AS granted_role,
       member.rolname AS member_role,
       grantor.rolname AS grantor_role,
       m.admin_option,
       m.inherit_option,
       m.set_option
FROM pg_auth_members m
JOIN pg_roles parent ON parent.oid=m.roleid
JOIN pg_roles member ON member.oid=m.member
JOIN pg_roles grantor ON grantor.oid=m.grantor
ORDER BY parent.rolname,member.rolname;

\echo
\echo '=== 05 RELEVANT ROLE DATABASE SETTINGS ==='
SELECT COALESCE(r.rolname,'ALL ROLES') AS role_name,
       COALESCE(d.datname,'ALL DATABASES') AS database_name,
       s.setconfig
FROM pg_db_role_setting s
LEFT JOIN pg_roles r ON r.oid=s.setrole
LEFT JOIN pg_database d ON d.oid=s.setdatabase
WHERE s.setrole=0 OR r.rolname IN
  ('gametest_e2e','gametest_admin','gametest_e2e_owner','gametest_e2e_migrator')
ORDER BY role_name,database_name;

\echo
\echo '=== 06 PUBLIC SCHEMA OWNER AND RAW ACL ==='
SELECT n.nspname,
       pg_get_userbyid(n.nspowner) AS schema_owner,
       n.nspacl::text AS schema_acl_raw
FROM pg_namespace n
WHERE n.nspname='public';

\echo
\echo '=== 07 PUBLIC SCHEMA ACL EXPANSION ==='
SELECT n.nspname,
       CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_namespace n
CROSS JOIN LATERAL aclexplode(n.nspacl) a
WHERE n.nspname='public'
ORDER BY grantee,a.privilege_type,grantor;

\echo
\echo '=== 08 PUBLIC RELATION INVENTORY AND RAW ACL ==='
SELECT c.relname,c.relkind,c.relpersistence,
       pg_get_userbyid(c.relowner) AS object_owner,
       c.relacl::text AS object_acl_raw,
       c.relrowsecurity,c.relforcerowsecurity,
       c.reloptions
FROM pg_class c
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public'
ORDER BY c.relkind,c.relname;

\echo
\echo '=== 09 PUBLIC RELATION ACL EXPANSION ==='
SELECT c.relname,c.relkind,
       CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_class c
JOIN pg_namespace n ON n.oid=c.relnamespace
CROSS JOIN LATERAL aclexplode(c.relacl) a
WHERE n.nspname='public'
ORDER BY c.relname,grantee,a.privilege_type,grantor;

\echo
\echo '=== 10 PUBLIC SEQUENCES AND OWNERSHIP DEPENDENCIES ==='
SELECT c.relname AS sequence_name,
       pg_get_userbyid(c.relowner) AS sequence_owner,
       c.relacl::text AS sequence_acl_raw,
       pg_get_serial_sequence(format('%I.%I',tn.nspname,t.relname),a.attname) AS associated_sequence,
       tn.nspname AS table_schema,t.relname AS table_name,a.attname AS column_name
FROM pg_class c
JOIN pg_namespace sn ON sn.oid=c.relnamespace
LEFT JOIN pg_depend dep ON dep.objid=c.oid AND dep.classid='pg_class'::regclass
  AND dep.refclassid='pg_class'::regclass AND dep.deptype IN ('a','i')
LEFT JOIN pg_class t ON t.oid=dep.refobjid
LEFT JOIN pg_namespace tn ON tn.oid=t.relnamespace
LEFT JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=dep.refobjsubid
WHERE sn.nspname='public' AND c.relkind='S'
ORDER BY c.relname;

\echo
\echo '=== 11 PUBLIC FUNCTION INVENTORY AND RAW ACL ==='
SELECT p.oid::regprocedure AS function_signature,
       pg_get_userbyid(p.proowner) AS function_owner,
       p.proacl::text AS function_acl_raw,
       p.prosecdef,p.provolatile,p.prokind,
       p.proconfig,
       md5(pg_get_functiondef(p.oid)) AS definition_md5
FROM pg_proc p
JOIN pg_namespace n ON n.oid=p.pronamespace
WHERE n.nspname='public'
ORDER BY p.oid::regprocedure::text;

\echo
\echo '=== 12 PUBLIC FUNCTION ACL EXPANSION ==='
SELECT p.oid::regprocedure AS function_signature,
       CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_proc p
JOIN pg_namespace n ON n.oid=p.pronamespace
CROSS JOIN LATERAL aclexplode(p.proacl) a
WHERE n.nspname='public'
ORDER BY function_signature,grantee,a.privilege_type,grantor;

\echo
\echo '=== 13 DEFAULT PRIVILEGES (ALL GRANTORS IN THIS DATABASE) ==='
SELECT pg_get_userbyid(d.defaclrole) AS grantor_role,
       CASE WHEN d.defaclnamespace=0 THEN '<GLOBAL>'
            ELSE n.nspname END AS schema_name,
       d.defaclobjtype,
       d.defaclacl::text AS default_acl_raw
FROM pg_default_acl d
LEFT JOIN pg_namespace n ON n.oid=d.defaclnamespace
ORDER BY grantor_role,schema_name,d.defaclobjtype;

\echo
\echo '=== 14 DEFAULT PRIVILEGE ACL EXPANSION ==='
SELECT pg_get_userbyid(d.defaclrole) AS grantor_role,
       CASE WHEN d.defaclnamespace=0 THEN '<GLOBAL>'
            ELSE n.nspname END AS schema_name,
       d.defaclobjtype,
       CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,
       pg_get_userbyid(a.grantor) AS acl_grantor,
       a.privilege_type,
       a.is_grantable
FROM pg_default_acl d
LEFT JOIN pg_namespace n ON n.oid=d.defaclnamespace
CROSS JOIN LATERAL aclexplode(d.defaclacl) a
ORDER BY grantor_role,schema_name,d.defaclobjtype,grantee,a.privilege_type;

\echo
\echo '=== 15 PUBLIC TABLE COLUMNS ==='
SELECT c.relname,a.attnum,a.attname,
       format_type(a.atttypid,a.atttypmod) AS data_type,
       a.attnotnull,a.attidentity,a.attgenerated,
       pg_get_expr(ad.adbin,ad.adrelid) AS default_expression
FROM pg_class c
JOIN pg_namespace n ON n.oid=c.relnamespace
JOIN pg_attribute a ON a.attrelid=c.oid
LEFT JOIN pg_attrdef ad ON ad.adrelid=c.oid AND ad.adnum=a.attnum
WHERE n.nspname='public' AND c.relkind IN ('r','p') AND a.attnum>0
  AND NOT a.attisdropped
ORDER BY c.relname,a.attnum;

\echo
\echo '=== 16 PUBLIC CONSTRAINTS ==='
SELECT c.relname AS table_name,con.conname,con.contype,
       con.convalidated,con.condeferrable,con.condeferred,
       pg_get_constraintdef(con.oid,true) AS definition
FROM pg_constraint con
JOIN pg_class c ON c.oid=con.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public'
ORDER BY c.relname,con.conname;

\echo
\echo '=== 17 PUBLIC INDEXES ==='
SELECT c.relname AS table_name,i.relname AS index_name,
       pg_get_userbyid(i.relowner) AS index_owner,
       i.relacl::text AS index_acl_raw,
       pg_get_indexdef(i.oid) AS definition
FROM pg_index x
JOIN pg_class c ON c.oid=x.indrelid
JOIN pg_class i ON i.oid=x.indexrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public'
ORDER BY c.relname,i.relname;

\echo
\echo '=== 18 PUBLIC TRIGGERS ==='
SELECT c.relname AS table_name,t.tgname,t.tgenabled,
       t.tgfoid::regprocedure AS trigger_function,
       pg_get_triggerdef(t.oid,true) AS definition
FROM pg_trigger t
JOIN pg_class c ON c.oid=t.tgrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND NOT t.tgisinternal
ORDER BY c.relname,t.tgname;

\echo
\echo '=== 19 PUBLIC OBJECT COUNTS ==='
SELECT c.relkind,count(*) AS object_count
FROM pg_class c
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public'
GROUP BY c.relkind
ORDER BY c.relkind;

SELECT count(*) FILTER (WHERE con.contype='f') AS foreign_key_count,
       count(*) FILTER (WHERE con.contype='f' AND con.convalidated) AS validated_foreign_key_count
FROM pg_constraint con
JOIN pg_class c ON c.oid=con.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public';

SELECT count(*) FILTER (WHERE NOT t.tgisinternal) AS user_trigger_count,
       count(*) FILTER (WHERE NOT t.tgisinternal AND t.tgenabled='O') AS enabled_origin_triggers
FROM pg_trigger t
JOIN pg_class c ON c.oid=t.tgrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public';

\echo
\echo '=== 20 ALEMBIC REVISION ==='
SELECT version_num FROM public.alembic_version;

\echo
\echo '=== 21 OBJECT OWNERSHIP DEPENDENCIES FOR MIGRATION ROLES ==='
SELECT pg_get_userbyid(sd.refobjid) AS referenced_role,
       CASE WHEN sd.dbid=0 THEN '<SHARED>'
            ELSE COALESCE(d.datname,'<UNKNOWN DATABASE>') END AS dependency_database,
       sd.classid::regclass AS dependent_catalog,
       sd.objid,
       sd.objsubid,
       sd.deptype,
       sd.dbid
FROM pg_shdepend sd
LEFT JOIN pg_database d ON d.oid=sd.dbid
WHERE sd.refclassid='pg_authid'::regclass
  AND sd.refobjid IN (
    SELECT oid FROM pg_roles
    WHERE rolname IN ('gametest_e2e','gametest_e2e_owner','gametest_e2e_migrator')
  )
ORDER BY referenced_role,dependency_database,dependent_catalog::text,sd.objid,sd.objsubid;

ROLLBACK;
