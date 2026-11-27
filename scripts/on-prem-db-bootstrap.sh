#!/bin/bash
# Esquema + triggers + catálogos maestros (una BD, sin admin SaaS).
# Usado por compose/testing/django/start, CI y setup_on_prem.sh.

set -o pipefail
set -o nounset

echo "==> migrate_on_prem (migrate + triggers + poblar_*)"
python manage.py migrate_on_prem || {
  echo "⚠️ migrate_on_prem terminó con errores parciales (revisar logs)."
}