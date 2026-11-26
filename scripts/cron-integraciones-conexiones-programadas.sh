#!/usr/bin/env bash
#
# Ejecuta conexiones integración pull/envío programadas (índice catálogo).
#
# Cron recomendado cada hora (una instancia por stack):
#
#   5 * * * * COMPOSE_FILE=testing.yml COMPOSE_PROJECT=ewoa_testing /home/ubuntu/apps/erp-web-back/scripts/cron-integraciones-conexiones-programadas.sh >> /var/log/integraciones-conexiones-programadas.log 2>&1
#
# Por entorno (variables en la línea de cron):
#   testing:     COMPOSE_FILE=testing.yml COMPOSE_PROJECT=ewoa_testing
#   testing_2:   COMPOSE_FILE=testing_2.yml COMPOSE_PROJECT=ewoa_testing2
#   operaciones: COMPOSE_FILE=operaciones.yml COMPOSE_PROJECT=ewoa_operaciones
#
set -o errexit
set -o pipefail
set -o nounset

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-testing.yml}"
COMPOSE_PROJECT="${COMPOSE_PROJECT:-ewoa_testing}"
LOCK_FILE="${LOCK_FILE:-/tmp/erp-integraciones-conexiones-programadas-${COMPOSE_PROJECT}.lock}"

cd "$PROJECT_ROOT"

exec flock -n "$LOCK_FILE" \
  docker compose -f "$COMPOSE_FILE" -p "$COMPOSE_PROJECT" exec -T django \
  python manage.py run_integraciones_conexiones_programadas
