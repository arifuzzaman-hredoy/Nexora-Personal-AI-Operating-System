#!/bin/sh
# Runs before the API process. Migrations are idempotent, so running them on
# every start keeps `docker compose up` a single command (Phase 2 exit
# criterion). Set RUN_MIGRATIONS=0 for a read-only replica.
set -eu

if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    echo "entrypoint: applying alembic migrations"
    alembic upgrade head
fi

exec "$@"
