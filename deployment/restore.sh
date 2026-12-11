#!/bin/sh
# Restore a dump into a fresh Denvoy database. Stops API/worker first.
set -eu

cd "$(dirname "$0")/.."

if [ $# -lt 1 ]; then
  echo "usage: $0 backups/denvoy-<stamp>.dump[.gpg]" >&2
  exit 1
fi

SRC=$1
if [ ! -f "$SRC" ]; then
  echo "no such file: $SRC" >&2
  exit 1
fi

WORK=$SRC
if [ "${SRC##*.}" = "gpg" ]; then
  WORK=$(mktemp)
  gpg --batch --yes --decrypt --output "$WORK" "$SRC"
fi

USER=${POSTGRES_USER:-messenger}
DB=${POSTGRES_DB:-messenger}

docker compose stop api worker

docker compose exec -T db dropdb -U "$USER" --if-exists "$DB"
docker compose exec -T db createdb -U "$USER" "$DB"
docker compose exec -T db pg_restore -U "$USER" -d "$DB" --clean --if-exists < "$WORK"

docker compose start api worker

[ "$WORK" = "$SRC" ] || rm -f "$WORK"
echo "restore complete; run health checks and a message round-trip"
