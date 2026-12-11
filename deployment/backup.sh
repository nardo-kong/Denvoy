#!/bin/sh
# Backup the Denvoy database. Run from the repository root.
# Optional: BACKUP_GPG_RECIPIENT to encrypt at rest; otherwise the dump is plain
# (still protected by filesystem permissions).
set -eu

cd "$(dirname "$0")/.."

BACKUP_DIR=${BACKUP_DIR:-./backups}
RETENTION_DAYS=${RETENTION_DAYS:-14}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

USER=${POSTGRES_USER:-messenger}
DB=${POSTGRES_DB:-messenger}
OUT="$BACKUP_DIR/denvoy-$STAMP.dump"

docker compose exec -T db pg_dump -U "$USER" -Fc "$DB" > "$OUT"

if [ -n "${BACKUP_GPG_RECIPIENT:-}" ]; then
  gpg --batch --yes --encrypt --recipient "$BACKUP_GPG_RECIPIENT" "$OUT"
  shred -u "$OUT"
  OUT="$OUT.gpg"
fi

chmod 600 "$OUT"
find "$BACKUP_DIR" -type f -name 'denvoy-*' -mtime "+$RETENTION_DAYS" -delete

echo "backup written: $OUT"
