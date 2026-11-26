#!/bin/bash
# Ejecutar EN EL SERVIDOR una vez para aplicar max_connections y que Django use PgBouncer.
# Causa del error "remaining connection slots...": Django puede estar yendo directo a Postgres
# si .env o .envs/.testing/.postgres tenían ADMIN_POSTGRES_HOST=host.docker.internal.
# Este script recrea postgres (para que max_connections=1000 aplique) y reinicia el stack.

set -e
cd "$(dirname "$0")/.."
COMPOSE_FILE="${1:-testing.yml}"
PROJECT_NAME="${2:-erp-web-back-dev}"

echo "=== Recreando postgres y levantando stack ($COMPOSE_FILE) ==="
docker compose -f "$COMPOSE_FILE" -p "$PROJECT_NAME" up -d --force-recreate postgres
echo "Esperando a que Postgres esté listo..."
sleep 5
docker compose -f "$COMPOSE_FILE" -p "$PROJECT_NAME" up -d --force-recreate pgbouncer django
echo "=== Listo. Verificar max_connections en Postgres: ==="
docker compose -f "$COMPOSE_FILE" -p "$PROJECT_NAME" exec postgres psql -U "${POSTGRES_USER:-postgres}" -d postgres -t -c "SHOW max_connections;" 2>/dev/null || true
echo "=== Verificar que Django use pgbouncer: ==="
docker compose -f "$COMPOSE_FILE" -p "$PROJECT_NAME" exec django env | grep -E "ADMIN_POSTGRES_HOST|COMPANY_DB_HOST" || true
