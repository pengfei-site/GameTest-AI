#!/bin/sh
set -eu
BACKUP_DIR=""
RESTORE_DB=""
RESTORE_FILES_VOLUME=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --backup-dir) [ "$#" -ge 2 ] || exit 2; BACKUP_DIR=$2; shift 2 ;;
    --restore-db) [ "$#" -ge 2 ] || exit 2; RESTORE_DB=$2; shift 2 ;;
    --restore-files-volume) [ "$#" -ge 2 ] || exit 2; RESTORE_FILES_VOLUME=$2; shift 2 ;;
    *) echo "Usage: $0 --backup-dir PATH --restore-db gametest_ai_staging_restore_SUFFIX --restore-files-volume gametest-ai-staging-files-restore-SUFFIX" >&2; exit 2 ;;
  esac
done
[ -n "$BACKUP_DIR" ] && [ -d "$BACKUP_DIR" ] || { echo "Valid --backup-dir required." >&2; exit 2; }
printf '%s\n' "$RESTORE_DB" | grep -Eq '^gametest_ai_staging_restore_[a-z0-9_]+$' || {
  echo "Unsafe restore database name." >&2; exit 2;
}
printf '%s\n' "$RESTORE_FILES_VOLUME" | grep -Eq '^gametest-ai-staging-files-restore-[a-z0-9-]+$' || {
  echo "Unsafe restore volume name." >&2; exit 2;
}
[ -f .env.staging ] || { echo ".env.staging is missing." >&2; exit 1; }
BACKUP_DIR=$(CDPATH= cd -- "$BACKUP_DIR" && pwd)

compose() { docker compose --env-file .env.staging -f docker-compose.staging.yml "$@"; }
sh "$(dirname "$0")/verify-staging-backup.sh" --backup-dir "$BACKUP_DIR"

running_services=$(compose --profile ingress --profile ops ps --services --status running || true)
for service in api worker web ingress migrate db-preflight db-provision runtime-acl; do
  if printf '%s\n' "$running_services" | grep -qx "$service"; then
    echo "Refusing restore drill while service '$service' is running." >&2; exit 1
  fi
done

compose exec -T postgres pg_isready -U "gametest_staging_admin" -d gametest_ai_staging >/dev/null || {
  echo "PostgreSQL is not accepting connections." >&2; exit 1;
}
other_sessions=$(compose exec -T postgres psql -X -w -U "gametest_staging_admin" -d gametest_ai_staging -Atc "SELECT count(*) FROM pg_stat_activity WHERE backend_type='client backend' AND pid <> pg_backend_pid()")
[ "$other_sessions" = "0" ] || {
  echo "Refusing restore drill: $other_sessions other PostgreSQL client session(s) remain." >&2; exit 1;
}

existing_db=$(compose exec -T postgres psql -X -w -U "gametest_staging_admin" -d postgres -Atc \
  "SELECT count(*) FROM pg_database WHERE datname='$RESTORE_DB'")
[ "$existing_db" = "0" ] || { echo "Restore database already exists; refusing overwrite." >&2; exit 1; }
docker volume inspect "$RESTORE_FILES_VOLUME" >/dev/null 2>&1 && {
  echo "Restore file volume already exists; refusing overwrite." >&2; exit 1;
}
restore_suffix=${RESTORE_DB#gametest_ai_staging_restore_}
for entry in "caddy-data.tar.gz:gametest-ai-staging-caddy-data-restore-$restore_suffix" "caddy-config.tar.gz:gametest-ai-staging-caddy-config-restore-$restore_suffix"; do
  archive=${entry%%:*}
  volume=${entry#*:}
  if [ -f "$BACKUP_DIR/$archive" ] && docker volume inspect "$volume" >/dev/null 2>&1; then
    echo "Caddy restore volume already exists: $volume" >&2; exit 1
  fi
done

compose exec -T postgres createdb -U "gametest_staging_admin" -O gametest_staging_owner "$RESTORE_DB"
compose exec -T postgres psql -X -w -U "gametest_staging_admin" -d postgres \
  -v restore_db="$RESTORE_DB" <<'SQL'
\set ON_ERROR_STOP on
REVOKE ALL PRIVILEGES ON DATABASE :"restore_db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"restore_db"
  TO gametest_staging_runtime, gametest_staging_migrator;
SQL

compose exec -T postgres pg_restore --exit-on-error \
  -U "gametest_staging_admin" --dbname "$RESTORE_DB" \
  < "$BACKUP_DIR/database.dump"

docker volume create "$RESTORE_FILES_VOLUME" >/dev/null
docker run --rm \
  --volume "$RESTORE_FILES_VOLUME:/restore" \
  --volume "$BACKUP_DIR:/backup:ro" \
  alpine:3.22 tar -xzf /backup/files.tar.gz -C /restore

compose exec -T postgres psql -X -w -U "gametest_staging_admin" -d "$RESTORE_DB" \
  < backend/scripts/postgres/staging/06_capture_acl_manifest.sql \
  > /tmp/gametest-staging-restore-acl.$$
cmp "$BACKUP_DIR/acl-manifest.json" /tmp/gametest-staging-restore-acl.$$
rm -f /tmp/gametest-staging-restore-acl.$$

compose exec -T postgres psql -X -w -U "gametest_staging_admin" -d "$RESTORE_DB" \
  < backend/scripts/postgres/staging/07_capture_data_manifest.sql \
  > /tmp/gametest-staging-restore-data.$$
cmp "$BACKUP_DIR/data-manifest.json" /tmp/gametest-staging-restore-data.$$
rm -f /tmp/gametest-staging-restore-data.$$

docker run --rm \
  --volume "$RESTORE_FILES_VOLUME:/restore:ro" \
  alpine:3.22 sh -ec \
  'cd /restore && find . -type f -exec sha256sum {} \; | sort' \
  > /tmp/gametest-staging-restore-files.$$
cmp "$BACKUP_DIR/files-manifest.sha256" /tmp/gametest-staging-restore-files.$$
rm -f /tmp/gametest-staging-restore-files.$$

restore_suffix=${RESTORE_DB#gametest_ai_staging_restore_}
for entry in "caddy-data.tar.gz:gametest-ai-staging-caddy-data-restore-$restore_suffix" "caddy-config.tar.gz:gametest-ai-staging-caddy-config-restore-$restore_suffix"; do
  archive=${entry%%:*}
  volume=${entry#*:}
  if [ -f "$BACKUP_DIR/$archive" ]; then
    docker volume inspect "$volume" >/dev/null 2>&1 && {
      echo "Caddy restore volume already exists: $volume" >&2; exit 1;
    }
    docker volume create "$volume" >/dev/null
    docker run --rm --volume "$volume:/restore" --volume "$BACKUP_DIR:/backup:ro" \
      alpine:3.22 tar -xzf "/backup/$archive" -C /restore
    echo "Optional Caddy state restored to isolated volume: $volume"
  fi
done

echo STAGING_BACKUP_RESTORE_VERIFICATION_PASS
echo "Isolated restore database retained: $RESTORE_DB"
echo "Isolated restore file volume retained: $RESTORE_FILES_VOLUME"
echo "No source database, source volume, or backup artifact was modified."
