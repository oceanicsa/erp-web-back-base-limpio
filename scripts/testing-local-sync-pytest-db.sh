#!/bin/bash
# Sincroniza ewoa_test y la BD de pytest (test_ewoa_test) tras nuevas migraciones.
# Uso (desde erp-web-back):
#   docker compose -f testing.local.yml exec django bash /app/scripts/testing-local-sync-pytest-db.sh

set -o errexit
set -o pipefail
set -o nounset

echo "==> migrate (manage_prod + manage.py) en ewoa_test..."
python /app/manage_prod.py migrate --noinput
python manage.py migrate --noinput

echo "==> Recrear test_ewoa_test con migraciones (--create-db, un test mínimo)..."
python -m pytest \
  ewoa/contabilidad/tests/test_parametros_contables_resumen_api.py::TestParametrosContablesResumenApi::test_resumen_requiere_autenticacion \
  --create-db -q --tb=line

echo "==> BD de pytest alineada."
