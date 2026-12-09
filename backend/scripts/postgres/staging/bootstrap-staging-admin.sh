#!/bin/sh
set -eu

: "\${PGPASSWORD:?Initial bootstrap database password is required}"
: "\${POSTGRES_BOOTSTRAP_USER:?Initial bootstrap role is required}"
: "\${POSTGRES_ADMIN_USER:?Controlled DBA role is required}"
: "\${STAGING_ADMIN_PASSWORD:?Controlled DBA password is required}"
: "\${APP_DB_NAME:?Target Staging database is required}"

[ "$POSTGRES_BOOTSTRAP_USER" = "gametest_bootstrap" ] || {
  echo "Unexpected initial bootstrap role." >&2; exit 1;
}
[ "$POSTGRES_ADMIN_USER" = "gametest_staging_admin" ] || {
  echo "Unexpected controlled DBA role." >&2; exit 1;
}
[ "$APP_DB_NAME" = "gametest_ai_staging" ] || {
  echo "Unexpected Staging database." >&2; exit 1;
}

bootstrap_psql() {
  psql -X -w -h postgres -U "$POSTGRES_BOOTSTRAP_USER" -d "$1" \
    -v ON_ERROR_STOP=1 -f "$2"
}
admin_psql() {
  PGPASSWORD="$STAGING_ADMIN_PASSWORD" psql -X -w -h postgres \
    -U "$POSTGRES_ADMIN_USER" -d "$1" -v ON_ERROR_STOP=1 -f "$2"
}

# Create the independent DBA while the image-created bootstrap login is still enabled.
bootstrap_psql postgres /scripts/00_create_admin.sql

# Verify a new TCP login before changing ownership or disabling bootstrap.
PGPASSWORD="$STAGING_ADMIN_PASSWORD" psql -X -w -h postgres \
  -U "$POSTGRES_ADMIN_USER" -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT 1" >/dev/null

# Move the target database and public schema away from the bootstrap identity.
admin_psql postgres /scripts/00_transfer_database_owner.sql
admin_psql "$APP_DB_NAME" /scripts/00_transfer_public_schema_owner.sql

# This is deliberately the final transition: bootstrap remains usable if any prior gate fails.
admin_psql postgres /scripts/00_protect_bootstrap.sql

echo STAGING_BOOTSTRAP_LOGIN_PROTECTION_PASS
