#!/usr/bin/env bash
#
# Recordatorios de cita ~1 h antes por correo (SES). Empresas con
# agenda_recordatorios_cron_activo en catálogo admin.
#
# Cron recomendado cada 10 min, una instancia por stack:
#
#   */10 * * * * COMPOSE_FILE=operaciones.yml COMPOSE_PROJECT=ewoa_operaciones /home/ubuntu/apps/erp-web-back/scripts/cron-recordatorios-agenda.sh >> /home/ubuntu/logs/recordatorios-agenda.log 2>&1
#
#   */10 * * * * COMPOSE_FILE=testing.yml COMPOSE_PROJECT=ewoa_testing /home/ubuntu/apps/erp-web-back/scripts/cron-recordatorios-agenda.sh >> /var/log/recordatorios-agenda.log 2>&1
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
LOCK_FILE="${LOCK_FILE:-/tmp/erp-recordatorios-agenda-${COMPOSE_PROJECT}.lock}"

cd "$PROJECT_ROOT"

exec flock -n "$LOCK_FILE" \
  docker compose -f "$COMPOSE_FILE" -p "$COMPOSE_PROJECT" exec -T django \
  python manage.py enviar_recordatorios_agenda
