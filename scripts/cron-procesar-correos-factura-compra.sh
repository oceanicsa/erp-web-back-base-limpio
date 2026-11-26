#!/usr/bin/env bash
#
# Procesa buzones de facturas de compra por correo (empresas con índice en catálogo).
# Usa el servicio django del compose del stack (igual que cron-reenviar-facturacion...).
#
# Cron recomendado cada 30 min, una instancia:
#
#   */30 * * * * /home/ubuntu/apps/erp-web-back/scripts/cron-procesar-correos-factura-compra.sh >> /var/log/erp-correo-fc.log 2>&1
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
LOCK_FILE="${LOCK_FILE:-/tmp/erp-procesar-correos-fc.lock}"

cd "$PROJECT_ROOT"

exec flock -n "$LOCK_FILE" \
  docker compose -f "$COMPOSE_FILE" -p "$COMPOSE_PROJECT" exec -T django \
  python manage.py procesar_correos_factura_compra
