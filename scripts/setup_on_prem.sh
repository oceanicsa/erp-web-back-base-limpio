#!/bin/bash
# Instalación on-prem completa (misma BD). Ejecutar dentro del contenedor django o con manage.py en PATH.
#
#   docker compose -f testing.local.yml exec -T django bash /app/scripts/setup_on_prem.sh \
#     --email admin@empresa.local --password 'TU_CLAVE'
#
# Variables opcionales: ON_PREM_ADMIN_EMAIL, ON_PREM_ADMIN_PASSWORD, ON_PREM_NIT, ON_PREM_RAZON_SOCIAL

set -o pipefail
set -o nounset

APP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

ADMIN_EMAIL="${ON_PREM_ADMIN_EMAIL:-}"
ADMIN_PASSWORD="${ON_PREM_ADMIN_PASSWORD:-}"
NIT="${ON_PREM_NIT:-900123456}"
RAZON_SOCIAL="${ON_PREM_RAZON_SOCIAL:-Mi Empresa}"
SKIP_MIGRATE=0
SKIP_BOOTSTRAP=0

while [ $# -gt 0 ]; do
  case "$1" in
    --email)
      ADMIN_EMAIL="${2:-}"
      shift 2
      ;;
    --password)
      ADMIN_PASSWORD="${2:-}"
      shift 2
      ;;
    --nit)
      NIT="${2:-}"
      shift 2
      ;;
    --razon-social)
      RAZON_SOCIAL="${2:-}"
      shift 2
      ;;
    --skip-migrate)
      SKIP_MIGRATE=1
      shift
      ;;
    --skip-bootstrap)
      SKIP_BOOTSTRAP=1
      shift
      ;;
    *)
      echo "Argumento desconocido: $1" >&2
      exit 1
      ;;
  esac
done

if [ "${SKIP_MIGRATE}" -eq 0 ]; then
  bash "${APP_ROOT}/scripts/on-prem-db-bootstrap.sh"
fi

if [ "${SKIP_BOOTSTRAP}" -eq 0 ]; then
  python manage.py bootstrap_on_prem \
    --nit "${NIT}" \
    --razon-social "${RAZON_SOCIAL}" \
    --link-superusers
  python manage.py poblar_periodo_inicial \
    || echo "⚠️ poblar_periodo_inicial (puede que ya exista)"
  python manage.py poblar_centro_costo_default \
    || echo "⚠️ poblar_centro_costo_default (puede que ya exista)"
fi

if [ -n "${ADMIN_EMAIL}" ] && [ -n "${ADMIN_PASSWORD}" ]; then
  python manage.py ensure_on_prem_administrator \
    --email "${ADMIN_EMAIL}" \
    --password "${ADMIN_PASSWORD}"
else
  echo "==> Sin --email/--password: omitiendo ensure_on_prem_administrator."
fi

echo "==> setup_on_prem completado."