#!/usr/bin/env bash
# Restaura dump de BD admin (ewoa_test) sobre la BD local "ewoa" del compose testing.local
#
# Uso:
#   ./scripts/testing-local-restore-admin.sh /ruta/ewoa_test.dump
#
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

COMPOSE="docker compose -f testing.local.yml"
DUMP_PATH="${1:?Indique la ruta al dump admin}"
DB_NAME="${2:-ewoa}"
CONTAINER="ewoa_testing_local_postgres"

if [ ! -f "$DUMP_PATH" ]; then
  echo "ERROR: no existe: $DUMP_PATH"
  exit 1
fi

set -a
# shellcheck disable=SC1091
source "$ROOT/.envs/.local/.postgres"
set +a

PGUSER="${POSTGRES_USER:?}"
PGPASSWORD="${POSTGRES_PASSWORD:?}"
export PGPASSWORD

echo "==> Restaurando BD admin en: ${DB_NAME}"
$COMPOSE up -d postgres
docker cp "$DUMP_PATH" "${CONTAINER}:/backups/admin-restore.dump"

$COMPOSE exec -T postgres psql -U "$PGUSER" -d postgres -v ON_ERROR_STOP=1 <<SQL
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE datname = '${DB_NAME}' AND pid <> pg_backend_pid();
SQL
$COMPOSE exec -T postgres dropdb -U "$PGUSER" --if-exists "$DB_NAME"
$COMPOSE exec -T postgres createdb -U "$PGUSER" -O "$PGUSER" "$DB_NAME"

set +e
$COMPOSE exec -T postgres pg_restore \
  -U "$PGUSER" \
  -d "$DB_NAME" \
  --no-owner \
  --role="$PGUSER" \
  --verbose \
  /backups/admin-restore.dump
RESTORE_EXIT=$?
set -e
if [ "$RESTORE_EXIT" -gt 1 ]; then
  exit "$RESTORE_EXIT"
fi

echo "==> Alineando django_migrations users (0005/0006) con el código actual..."
"$ROOT/scripts/fix-users-migration-0006-fake.sh"

echo ""
echo "OK: BD admin restaurada."
echo "  docker compose -f testing.local.yml restart django"
echo "  (Django omitirá migrate si detecta datos en core_suscriptorempresa)"
