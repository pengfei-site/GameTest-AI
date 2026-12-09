#!/bin/sh
set -eu

: "${PGPASSWORD:?Bootstrap database password is required}"
: "${APP_DB_ADMIN_USER:?Bootstrap database user is required}"
: "${APP_DB_NAME:?Target database is required}"
: "${APP_DB_OWNER:?Owner role is required}"
: "${APP_MIGRATOR_USER:?Migrator role is required}"
: "${APP_MIGRATOR_PASSWORD:?Migrator password is required}"
: "${APP_RUNTIME_USER:?Runtime role is required}"
: "${APP_RUNTIME_PASSWORD:?Runtime password is required}"

[ "$APP_DB_ADMIN_USER" = "gametest_bootstrap" ] || { echo "Unexpected bootstrap role." >&2; exit 1; }
[ "$APP_DB_NAME" = "gametest_ai_staging" ] || { echo "Unexpected staging database." >&2; exit 1; }

psql -X -w -h postgres -U "$APP_DB_ADMIN_USER" -d postgres \
  -v ON_ERROR_STOP=1 \
  -v admin_user="$APP_DB_ADMIN_USER" \
  -v db_name="$APP_DB_NAME" \
  -v owner_role="$APP_DB_OWNER" \
  -v migrator_role="$APP_MIGRATOR_USER" \
  -v runtime_role="$APP_RUNTIME_USER" \
  -v migrator_password="$APP_MIGRATOR_PASSWORD" \
  -v runtime_password="$APP_RUNTIME_PASSWORD" \
  -f /scripts/01_provision_roles_cluster.sql

psql -X -w -h postgres -U "$APP_DB_ADMIN_USER" -d "$APP_DB_NAME" \
  -v ON_ERROR_STOP=1 \
  -v admin_user="$APP_DB_ADMIN_USER" \
  -v db_name="$APP_DB_NAME" \
  -v owner_role="$APP_DB_OWNER" \
  -v migrator_role="$APP_MIGRATOR_USER" \
  -v runtime_role="$APP_RUNTIME_USER" \
  -f /scripts/02_configure_database.sql

echo STAGING_ROLE_PROVISIONING_PASS
