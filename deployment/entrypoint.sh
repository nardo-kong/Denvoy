#!/bin/sh
set -e

echo "running database migrations"
alembic upgrade head

exec "$@"
