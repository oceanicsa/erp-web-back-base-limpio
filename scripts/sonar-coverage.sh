#!/usr/bin/env bash
# Cobertura XML para SonarQube (erp-web-back). Stack: testing.local.yml
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
docker compose -f testing.local.yml exec -T django pytest ewoa -q \
  --cov=ewoa \
  --cov-report=xml:coverage.xml \
  --cov-report=term-missing:skip-covered

# El XML nace con <source>/app/ewoa</source> y filename relativo a esa
# carpeta. Sonar resuelve filename dentro de <source>; sources del
# proyecto es ewoa/, así que no hay que anteponer ewoa/ al filename.
sed -i 's|<source>/app/ewoa</source>|<source>ewoa</source>|' coverage.xml
