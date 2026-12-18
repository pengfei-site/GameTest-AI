#!/bin/sh
set -eu

: "${PGPASSWORD:?Database administrator password is required}"
: "${APP_ENV:?APP_ENV is required}"
: "${APP_DB_ADMIN_USER:?Database administrator user is required}"
: "${APP_DB_NAME:?Target database is required}"
: "${APP_MIGRATOR_USER:?Migrator role is required}"
: "${APP_MIGRATOR_PASSWORD:?Migrator password is required}"
: "${APP_RUNTIME_USER:?Runtime role is required}"
: "${APP_RUNTIME_PASSWORD:?Runtime password is required}"

admin_psql() {
  psql -X -w -h postgres -U "$APP_DB_ADMIN_USER" -d "$1" \
    -v ON_ERROR_STOP=1 -f "$2"
}

case "$APP_ENV" in
  development)
    [ "$APP_DB_NAME" = "gametest_ai" ] || {
      echo "Refusing Dev ACL operation against unexpected database." >&2
      exit 1
    }
    admin_psql "$APP_DB_NAME" /scripts/dev/05_apply_runtime_acl.sql
    admin_psql "$APP_DB_NAME" /scripts/dev/06_verify_catalog.sql
    ;;
  test)
    [ "$APP_DB_NAME" = "gametest_ai_e2e" ] || {
      echo "Refusing E2E ACL operation against unexpected database." >&2
      exit 1
    }
    admin_psql "$APP_DB_NAME" /scripts/e2e/04_apply_runtime_acl.sql

    PGPASSWORD="$APP_MIGRATOR_PASSWORD" psql -X -w -h postgres \
      -U "$APP_MIGRATOR_USER" -d "$APP_DB_NAME" \
      -v ON_ERROR_STOP=1 -f /scripts/e2e/verify_migrator_set_role.sql

    PGPASSWORD="$APP_RUNTIME_PASSWORD" psql -X -w -h postgres \
      -U "$APP_RUNTIME_USER" -d "$APP_DB_NAME" \
      -v ON_ERROR_STOP=1 -f /scripts/e2e/verify_runtime_login.sql

    admin_psql postgres /scripts/e2e/06_demote_legacy_runtime.sql
    admin_psql "$APP_DB_NAME" /scripts/e2e/05_verify_catalog.sql
    ;;
  *)
    echo "Unsupported APP_ENV '$APP_ENV'; expected development or test." >&2
    exit 1
    ;;
esac

echo RUNTIME_ACL_AND_CATALOG_VERIFICATION_PASS
