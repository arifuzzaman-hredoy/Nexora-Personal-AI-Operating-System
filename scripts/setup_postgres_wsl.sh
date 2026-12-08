#!/usr/bin/env bash
# ============================================================================
# NEXORA — native PostgreSQL 18 + pgvector setup for WSL2 Ubuntu
#
# Run from the repository root with an administrator account:
#
#     sudo bash scripts/setup_postgres_wsl.sh
#
# Why sudo: installing system packages and starting a PostgreSQL cluster both
# require root. Nothing else in NEXORA requires elevated privileges.
#
# What this script does:
#   1. Installs postgresql-18 and postgresql-18-pgvector (Ubuntu 26.04 packages)
#   2. Starts the cluster
#   3. Creates the `nexora` role and `nexora` / `nexora_test` databases using the
#      password already present in .env (never printed)
#   4. Enables the `vector` extension in both databases
#   5. Verifies the result and prints a summary
#
# It is idempotent: re-running it is safe.
# It refuses to run if .env is missing or lacks a usable password.
# ============================================================================
set -euo pipefail

PG_VERSION="${PG_VERSION:-18}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$SCRIPT_DIR")"
ENV_FILE="$REPO_DIR/.env"

if [[ $EUID -ne 0 ]]; then
  echo "ERROR: run this script with sudo: sudo bash scripts/setup_postgres_wsl.sh" >&2
  exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: $ENV_FILE not found. Create it first (see docs/DEPLOYMENT_GUIDE.md)." >&2
  exit 1
fi

# --- read configuration without printing secrets ---------------------------
DB_USER="$(grep -E '^POSTGRES_USER=' "$ENV_FILE" | head -1 | cut -d= -f2- | tr -d '\r')"
DB_NAME="$(grep -E '^POSTGRES_DB=' "$ENV_FILE" | head -1 | cut -d= -f2- | tr -d '\r')"
DB_PASS="$(grep -E '^POSTGRES_PASSWORD=' "$ENV_FILE" | head -1 | cut -d= -f2- | tr -d '\r')"
DB_USER="${DB_USER:-nexora}"
DB_NAME="${DB_NAME:-nexora}"
TEST_DB="${DB_NAME}_test"

if [[ -z "$DB_PASS" ]]; then
  echo "ERROR: POSTGRES_PASSWORD is empty in .env" >&2
  exit 1
fi
if [[ ! "$DB_PASS" =~ ^[A-Za-z0-9]+$ ]]; then
  echo "ERROR: POSTGRES_PASSWORD must be alphanumeric for this script (found other characters)." >&2
  exit 1
fi
if [[ ! "$DB_USER" =~ ^[a-z_][a-z0-9_]*$ ]]; then
  echo "ERROR: POSTGRES_USER must be a lowercase identifier." >&2
  exit 1
fi

echo "==> Installing PostgreSQL $PG_VERSION and pgvector"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends "postgresql-$PG_VERSION" "postgresql-$PG_VERSION-pgvector"

echo "==> Starting cluster"
if ! pg_isready -q; then
  pg_ctlcluster "$PG_VERSION" main start || true
fi
for _ in $(seq 1 30); do
  pg_isready -q && break
  sleep 1
done
if ! pg_isready -q; then
  echo "ERROR: PostgreSQL did not become ready. Check: pg_lsclusters" >&2
  exit 1
fi

echo "==> Creating role and databases (idempotent)"
runuser -u postgres -- psql -v ON_ERROR_STOP=1 -q <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$DB_USER') THEN
    CREATE ROLE "$DB_USER" LOGIN PASSWORD '$DB_PASS';
  ELSE
    ALTER ROLE "$DB_USER" WITH LOGIN PASSWORD '$DB_PASS';
  END IF;
END
\$\$;
SQL

for db in "$DB_NAME" "$TEST_DB"; do
  exists="$(runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname = '$db'")"
  if [[ "$exists" != "1" ]]; then
    runuser -u postgres -- createdb -O "$DB_USER" "$db"
    echo "    created database: $db"
  else
    echo "    database already exists: $db"
  fi
  runuser -u postgres -- psql -v ON_ERROR_STOP=1 -q -d "$db" -c "CREATE EXTENSION IF NOT EXISTS vector;"
done

echo "==> Verifying"
PG_SERVER_VERSION="$(runuser -u postgres -- psql -tAc 'SHOW server_version')"
VECTOR_VERSION="$(runuser -u postgres -- psql -tAc "SELECT extversion FROM pg_extension WHERE extname='vector'" -d "$DB_NAME")"
VECTOR_TEST="$(runuser -u postgres -- psql -tAc "SELECT extversion FROM pg_extension WHERE extname='vector'" -d "$TEST_DB")"

# The app role must own its tables so Alembic can create the core schema.
runuser -u postgres -- psql -v ON_ERROR_STOP=1 -q -d "$DB_NAME" -c "GRANT ALL ON SCHEMA public TO \"$DB_USER\";"
runuser -u postgres -- psql -v ON_ERROR_STOP=1 -q -d "$TEST_DB" -c "GRANT ALL ON SCHEMA public TO \"$DB_USER\";"

echo
echo "============================================================"
echo " PostgreSQL : $PG_SERVER_VERSION (cluster ${PG_VERSION}/main)"
echo " pgvector   : ${VECTOR_VERSION:-MISSING}  (test db: ${VECTOR_TEST:-MISSING})"
echo " Role       : $DB_USER"
echo " Databases  : $DB_NAME, $TEST_DB"
echo " Listening  : 127.0.0.1:5432"
echo " Password   : (stored in .env — not displayed)"
echo "============================================================"
echo
echo "Next step:"
echo "  cd \"$REPO_DIR\""
echo "  cd apps/api && source .venv/bin/activate && alembic upgrade head"
echo
