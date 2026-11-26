#!/usr/bin/env bash
#
# Ejecuta las campañas de Servicio al Cliente (cumpleaños, inactividad, visitas)
# dentro del contenedor Django. Pensado para cron diario.
#
# Requisitos:
#   - Docker y Docker Compose instalados.
#   - Stack levantado.
#
# Uso directo:
#   ./scripts/cron-ejecutar-campanias-marketing.sh
#
# Uso desde cron (ejemplo: todos los días a las 09:00, hora Colombia):
#   0 9 * * * /ruta/al/erp-web-back/scripts/cron-ejecutar-campanias-marketing.sh >> /var/log/erp-campanias-marketing.log 2>&1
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
    python manage.py ejecutar_campanias_marketing
