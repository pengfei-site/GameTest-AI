#!/bin/sh
set -eu

: "${PGPASSWORD:?Controlled DBA password is required}"
: "${APP_DB_ADMIN_USER:?Controlled DBA user is required}"
: "${APP_DB_NAME:?Target database is required}"
: "${APP_DB_OWNER:?Expected Owner role is required}"
: "${APP_MIGRATOR_USER:?Expected Migrator role is required}"
: "${APP_RUNTIME_USER:?Expected Runtime role is required}"

[ "$APP_DB_ADMIN_USER" = "gametest_staging_admin" ] || { echo "Unexpected controlled DBA role." >&2; exit 1; }
[ "$APP_DB_NAME" = "gametest_ai_staging" ] || { echo "Unexpected staging database." >&2; exit 1; }

psql -X -w -h postgres -U "$APP_DB_ADMIN_USER" -d postgres \
  -v ON_ERROR_STOP=1 \
  -v admin_user="$APP_DB_ADMIN_USER" \
  -v db_name="$APP_DB_NAME" \
  -v owner_role="$APP_DB_OWNER" \
  -v migrator_role="$APP_MIGRATOR_USER" \
  -v runtime_role="$APP_RUNTIME_USER" \
  -f /scripts/00_preflight_cluster.sql

psql -X -w -h postgres -U "$APP_DB_ADMIN_USER" -d "$APP_DB_NAME" \
  -v ON_ERROR_STOP=1 \
  -v admin_user="$APP_DB_ADMIN_USER" \
  -v db_name="$APP_DB_NAME" \
  -f /scripts/00_preflight_target.sql

echo STAGING_DATABASE_PREFLIGHT_PASS
