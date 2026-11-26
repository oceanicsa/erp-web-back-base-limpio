#!/usr/bin/env bash
# Resumen de issues abiertas en SonarQube por regla (proyecto Erp-Back).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ -z "${SONAR_TOKEN:-}" ]] && [[ -f .env ]]; then
  SONAR_TOKEN="$(grep '^SONAR_TOKEN=' .env | cut -d= -f2-)"
  export SONAR_TOKEN
fi
HOST_URL="${SONAR_HOST_URL:-http://localhost:9000}"
PROJECT="${SONAR_PROJECT_KEY:-Erp-Back}"

if [[ -z "${SONAR_TOKEN:-}" ]]; then
  echo "Exporta SONAR_TOKEN o define en .env" >&2
  exit 1
fi

python3 - <<'PY'
import json
import os
import urllib.request

token = os.environ["SONAR_TOKEN"]
host = os.environ.get("SONAR_HOST_URL", "http://localhost:9000")
project = os.environ.get("SONAR_PROJECT_KEY", "Erp-Back")
url = (
    f"{host}/api/issues/search?componentKeys={project}"
    f"&resolved=false&facets=rules&ps=1"
)
req = urllib.request.Request(url)
req.add_header("Authorization", f"Bearer {token}")
with urllib.request.urlopen(req, timeout=30) as resp:
    data = json.load(resp)

print(f"Proyecto: {project}")
print(f"TOTAL abiertas: {data.get('total')}")
for facet in data.get("facets", []):
    if facet.get("property") != "rules":
        continue
    print("\nTop reglas:")
    for item in facet.get("values", [])[:30]:
        print(f"  {item.get('count', 0):>5}  {item.get('val')}")
PY
