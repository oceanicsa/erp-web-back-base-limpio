#!/usr/bin/env bash
#
# Día 1 de cada mes: crea el período del mes calendario actual si no existe.
#
# Cron (01:00 — TIME_ZONE Django = America/Bogota):
#
#   0 1 1 * * COMPOSE_FILE=operaciones.yml COMPOSE_PROJECT=ewoa_operaciones /home/ubuntu/apps/erp-web-back/scripts/cron-periodo-mes-actual.sh >> /home/ubuntu/logs/periodo-mes-actual.log 2>&1
#
#   0 1 1 * * COMPOSE_FILE=testing.yml COMPOSE_PROJECT=ewoa_testing /home/ubuntu/apps/erp-web-back/scripts/cron-periodo-mes-actual.sh >> /var/log/periodo-mes-actual.log 2>&1
#
set -o errexit
set -o pipefail
set -o nounset

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-testing.yml}"
COMPOSE_PROJECT="${COMPOSE_PROJECT:-ewoa_testing}"
LOCK_FILE="${LOCK_FILE:-/tmp/erp-periodo-mes-actual-${COMPOSE_PROJECT}.lock}"

cd "$PROJECT_ROOT"

exec flock -n "$LOCK_FILE" \
  docker compose -f "$COMPOSE_FILE" -p "$COMPOSE_PROJECT" exec -T django \
  python manage.py crear_periodo_mes_actual_tenants