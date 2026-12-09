#!/bin/sh
set -eu
CONFIRM_QUIESCED=0
OUTPUT_ROOT=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --confirm-quiesced) CONFIRM_QUIESCED=1; shift ;;
    --output-root) [ "$#" -ge 2 ] || exit 2; OUTPUT_ROOT=$2; shift 2 ;;
    *) echo "Usage: $0 --confirm-quiesced --output-root PATH" >&2; exit 2 ;;
  esac
done
[ "$CONFIRM_QUIESCED" -eq 1 ] || { echo "Explicit --confirm-quiesced is required." >&2; exit 2; }
[ -n "$OUTPUT_ROOT" ] || { echo "--output-root is required." >&2; exit 2; }
[ -f .env.staging ] || { echo ".env.staging is missing." >&2; exit 1; }

compose() { docker compose --env-file .env.staging -f docker-compose.staging.yml "$@"; }
compose config --quiet
running_services=$(compose --profile ingress --profile ops ps --services --status running || true)
for service in api worker web ingress migrate db-preflight db-provision runtime-acl; do
  if printf '%s\n' "$running_services" | grep -qx "$service"; then
    echo "Refusing backup while service '$service' is running." >&2; exit 1
  fi
done
printf '%s\n' "$running_services" | grep -qx postgres || {
  echo "PostgreSQL service must be running." >&2; exit 1;
}
compose exec -T postgres pg_isready -U "gametest_staging_admin" -d gametest_ai_staging >/dev/null || {
  echo "PostgreSQL is not accepting connections." >&2; exit 1;
}
other_sessions=$(compose exec -T postgres psql -X -w -U "gametest_staging_admin" -d gametest_ai_staging -Atc "SELECT count(*) FROM pg_stat_activity WHERE backend_type='client backend' AND pid <> pg_backend_pid()")
[ "$other_sessions" = "0" ] || {
  echo "Refusing backup: $other_sessions other PostgreSQL client session(s) remain." >&2; exit 1;
}

db_revision=$(compose exec -T postgres sh -ec \
  'psql -X -w -U "gametest_staging_admin" -d "$POSTGRES_DB" -Atc "SELECT version_num FROM public.alembic_version"')
db_version=$(compose exec -T postgres sh -ec \
  'psql -X -w -U "gametest_staging_admin" -d "$POSTGRES_DB" -Atc "SHOW server_version"')

mkdir -p "$OUTPUT_ROOT"
OUTPUT_ROOT=$(CDPATH= cd -- "$OUTPUT_ROOT" && pwd)
timestamp=$(date -u +%Y%m%dT%H%M%SZ)
backup_dir="$OUTPUT_ROOT/gametest_ai_staging-$timestamp"
[ ! -e "$backup_dir" ] || { echo "Backup destination exists." >&2; exit 1; }
# Keep the private backup directory mode 0700 without changing permissions
# on a caller-supplied parent directory such as /var/backups.
mkdir -m 700 "$backup_dir"

compose exec -T postgres sh -ec \
  'pg_dump -Fc -U "gametest_staging_admin" -d "$POSTGRES_DB"' \
  > "$backup_dir/database.dump"
compose exec -T postgres pg_restore --list \
  < "$backup_dir/database.dump" > "$backup_dir/database.toc.txt"
test -s "$backup_dir/database.toc.txt"

compose exec -T postgres psql -X -w -U "gametest_staging_admin" -d gametest_ai_staging \
  < backend/scripts/postgres/staging/06_capture_acl_manifest.sql \
  > "$backup_dir/acl-manifest.json"
compose exec -T postgres psql -X -w -U "gametest_staging_admin" -d gametest_ai_staging \
  < backend/scripts/postgres/staging/07_capture_data_manifest.sql \
  > "$backup_dir/data-manifest.json"

files_volume=gametest-ai-staging-files
docker volume inspect "$files_volume" >/dev/null 2>&1 || {
  echo "Required application file volume '$files_volume' does not exist." >&2; exit 1;
}
docker run --rm --volume "$files_volume:/source:ro" --volume "$backup_dir:/backup" \
  alpine:3.22 sh -ec \
  'tar -czf /backup/files.tar.gz -C /source .; cd /source; find . -type f -exec sha256sum {} \; | sort > /backup/files-manifest.sha256'

caddy_data_present=false
caddy_config_present=false
for entry in "gametest-ai-staging-caddy-data:caddy-data.tar.gz" "gametest-ai-staging-caddy-config:caddy-config.tar.gz"; do
  volume=${entry%%:*}
  archive=${entry#*:}
  if docker volume inspect "$volume" >/dev/null 2>&1; then
    docker run --rm --volume "$volume:/source:ro" --volume "$backup_dir:/backup" \
      alpine:3.22 tar -czf "/backup/$archive" -C /source .
    [ "$volume" = "gametest-ai-staging-caddy-data" ] && caddy_data_present=true
    [ "$volume" = "gametest-ai-staging-caddy-config" ] && caddy_config_present=true
  fi
done

cat > "$backup_dir/metadata.txt" <<EOF
format_version=1
created_at_utc=$timestamp
database=gametest_ai_staging
postgres_version=$db_version
alembic_revision=$db_revision
files_volume=$files_volume
caddy_data_included=$caddy_data_present
caddy_config_included=$caddy_config_present
EOF
(
  cd "$backup_dir"
  for file in *; do [ "$file" = "SHA256SUMS" ] || sha256sum "$file"; done
) > "$backup_dir/SHA256SUMS"

echo STAGING_BACKUP_CREATED_PASS
echo "Backup directory: $backup_dir"
echo "Database revision: $db_revision"
echo "PostgreSQL: $db_version"
echo "Copy this directory to encrypted storage in an independent failure domain and verify SHA256 there."
