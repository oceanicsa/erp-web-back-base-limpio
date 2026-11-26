#!/usr/bin/env bash
# Análisis SonarQube local (erp-web-back). Requiere SonarQube UP y SONAR_TOKEN.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SONAR_HOME="${SONAR_HOME:-$ROOT/../sonarqube-25.9.0.112764}"
SCANNER="${SONAR_SCANNER:-$SONAR_HOME/sonar-scanner/bin/sonar-scanner}"
HOST_URL="${SONAR_HOST_URL:-http://localhost:9000}"

if [[ -z "${SONAR_TOKEN:-}" ]]; then
  echo "Exporta SONAR_TOKEN (token de usuario en SonarQube)." >&2
  exit 1
fi

if [[ ! -x "$SCANNER" ]]; then
  echo "No se encontró sonar-scanner en: $SCANNER" >&2
  exit 1
fi

export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-21-openjdk-amd64}"
export SONAR_JAVA_PATH="${SONAR_JAVA_PATH:-$JAVA_HOME/bin/java}"

if [[ ! -f "$ROOT/sonar-project.properties" ]]; then
  cp "$ROOT/sonar-project.properties.example" "$ROOT/sonar-project.properties"
  echo "Creado sonar-project.properties desde .example"
fi

cd "$ROOT"
"$SCANNER" \
  -Dsonar.host.url="$HOST_URL" \
  -Dsonar.token="$SONAR_TOKEN"
