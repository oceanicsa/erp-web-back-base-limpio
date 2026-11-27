#!/bin/bash
# Bootstrap de BD para CI (Azure / GitHub Actions).
# Equivalente a RUN_DEFAULT_MIGRATE=1 en compose/testing/django/start.
# Uso:
#   docker compose -f testing.ci.yml run --rm --no-deps django bash /app/scripts/testing-ci-bootstrap.sh

set -o errexit
set -o pipefail
set -o nounset

echo "==> [CI] Bootstrap on-prem (migrate_on_prem)..."
bash /app/scripts/on-prem-db-bootstrap.sh
echo "==> [CI] Bootstrap de BD completado."