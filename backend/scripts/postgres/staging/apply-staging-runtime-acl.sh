#!/bin/sh
set -eu

: "${PGPASSWORD:?Controlled DBA password is required}"
: "${APP_DB_ADMIN_USER:?Controlled DBA user is required}"
: "${APP_DB_NAME:?Target database is required}"
: "${APP_MIGRATOR_USER:?Migrator role is required}"
: "${APP_MIGRATOR_PASSWORD:?Migrator password is required}"
: "${APP_RUNTIME_USER:?Runtime role is required}"
: "${APP_RUNTIME_PASSWORD:?Runtime password is required}"

[ "$APP_DB_ADMIN_USER" = "gametest_staging_admin" ] || {
  echo "Refusing unexpected controlled DBA role." >&2
  exit 1
}

[ "$APP_DB_NAME" = "gametest_ai_staging" ] || {
  echo "Refusing Runtime ACL operation against unexpected database." >&2
  exit 1
}

admin_psql() {
  psql -X -w -h postgres -U "$APP_DB_ADMIN_USER" -d "$1" \
    -v ON_ERROR_STOP=1 -f "$2"
}

admin_psql "$APP_DB_NAME" /scripts/04_apply_runtime_acl.sql

PGPASSWORD="$APP_MIGRATOR_PASSWORD" psql -X -w -h postgres \
  -U "$APP_MIGRATOR_USER" -d "$APP_DB_NAME" \
  -v ON_ERROR_STOP=1 -f /scripts/verify_migrator_set_role.sql

PGPASSWORD="$APP_RUNTIME_PASSWORD" psql -X -w -h postgres \
  -U "$APP_RUNTIME_USER" -d "$APP_DB_NAME" \
  -v ON_ERROR_STOP=1 -f /scripts/verify_runtime_login.sql

admin_psql "$APP_DB_NAME" /scripts/05_verify_catalog.sql

echo STAGING_RUNTIME_ACL_AND_CATALOG_VERIFICATION_PASS
