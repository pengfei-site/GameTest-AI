#!/bin/sh
set -eu
BACKUP_DIR=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --backup-dir) [ "$#" -ge 2 ] || exit 2; BACKUP_DIR=$2; shift 2 ;;
    *) echo "Usage: $0 --backup-dir PATH" >&2; exit 2 ;;
  esac
done
[ -n "$BACKUP_DIR" ] && [ -d "$BACKUP_DIR" ] || { echo "Valid --backup-dir required." >&2; exit 2; }
[ -f .env.staging ] || { echo ".env.staging is missing." >&2; exit 1; }
BACKUP_DIR=$(CDPATH= cd -- "$BACKUP_DIR" && pwd)
(
  cd "$BACKUP_DIR"
  sha256sum -c SHA256SUMS
)
for file in database.dump database.toc.txt acl-manifest.json data-manifest.json files.tar.gz metadata.txt; do
  test -s "$BACKUP_DIR/$file" || { echo "Backup file missing or empty: $file" >&2; exit 1; }
done
# An empty application volume is valid; its manifest must exist but may contain zero entries.
test -f "$BACKUP_DIR/files-manifest.sha256" || {
  echo "Backup file missing: files-manifest.sha256" >&2; exit 1;
}
tar -tzf "$BACKUP_DIR/files.tar.gz" >/dev/null
for archive in caddy-data.tar.gz caddy-config.tar.gz; do
  if [ -f "$BACKUP_DIR/$archive" ]; then tar -tzf "$BACKUP_DIR/$archive" >/dev/null; fi
done
docker compose --env-file .env.staging -f docker-compose.staging.yml \
  exec -T postgres pg_restore --list \
  < "$BACKUP_DIR/database.dump" \
  > /tmp/gametest-staging-restore-toc.$$
test -s /tmp/gametest-staging-restore-toc.$$
rm -f /tmp/gametest-staging-restore-toc.$$
echo STAGING_BACKUP_ARCHIVE_VERIFICATION_PASS
