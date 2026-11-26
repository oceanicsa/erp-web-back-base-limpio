#!/usr/bin/env bash
#
# Ejecuta el comando reenviar_facturacion_electronica_errores dentro del contenedor Django.
# Pensado para ser invocado por cron a una hora fija cada día.
#
# Requisitos:
#   - Docker y Docker Compose instalados.
#   - Stack levantado: docker compose -f testing.yml -p erp-web-back-dev up -d
#
# Uso directo:
#   ./scripts/cron-reenviar-facturacion-electronica-errores.sh
#
# Uso desde cron (ejemplo: todos los días a las 06:00, hora Colombia):
#   0 6 * * * /ruta/al/erp-web-back/scripts/cron-reenviar-facturacion-electronica-errores.sh >> /var/log/erp-reenvio-facturacion.log 2>&1
#
set -o errexit
set -o pipefail
set -o nounset

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-testing.yml}"
COMPOSE_PROJECT="${COMPOSE_PROJECT:-erp-web-back-dev}"

cd "$PROJECT_ROOT"

docker compose -f "$COMPOSE_FILE" -p "$COMPOSE_PROJECT" exec -T django \
    python manage.py reenviar_facturacion_electronica_errores
