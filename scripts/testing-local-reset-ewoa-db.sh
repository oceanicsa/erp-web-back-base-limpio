#!/usr/bin/env bash
# Destruye y recrea únicamente la BD admin LOGIN (PostgreSQL DATABASE_URL / POSTGRES_DB, ej. "ewoa"),
# ejecuta migrate (manage_prod.py + manage.py, como compose/testing/django/start).
#
# Consecuencia: pierdes registros admin (SuscriptorEmpresa, usuarios login, django_migrations de default).
# Otras BD en el mismo contenedor Postgres (bases empresa por nombre físico, ej. s1012...) pueden seguir ahí pero
# pueden quedar desalineadas con admin; revisa registros empresa o migra/importa admin de nuevo si hace falta.
#
# Uso (desde la raíz de erp-web-back):
#   ./scripts/testing-local-reset-ewoa-db.sh
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
COMPOSE=(docker compose -f testing.local.yml)

set -a
# shellcheck disable=SC1091
source "$ROOT/.envs/.local/.postgres"
set +a

PGUSER="${POSTGRES_USER:?}"
PGPASSWORD="${POSTGRES_PASSWORD:?}"
DBNAME="${POSTGRES_DB:?}"

export PGPASSWORD

echo "==> Deteniendo conexiones a ${DBNAME} y recreando BD (solo admin local)..."
"${COMPOSE[@]}" up -d postgres

"${COMPOSE[@]}" exec -T postgres psql -U "$PGUSER" -d postgres -v ON_ERROR_STOP=1 <<SQL
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE datname = '${DBNAME}' AND pid <> pg_backend_pid();
DROP DATABASE IF EXISTS "${DBNAME}";
CREATE DATABASE "${DBNAME}" OWNER "${PGUSER}";
SQL

echo "==> Migrate en default/admin (iguales comandos que en arranque de django)..."
"${COMPOSE[@]}" run --rm django python /app/manage_prod.py migrate --noinput
"${COMPOSE[@]}" run --rm django python manage.py migrate --noinput

echo ""
echo "Listo: BD ${DBNAME} vacía y migraciones aplicadas. Levanta: docker compose -f testing.local.yml up -d"
echo "Recuerda: si usas BD empresa en el mismo servidor, ejecuta migrate_empresa <id> y/o registra empresa de nuevo desde admin."
