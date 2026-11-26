#!/usr/bin/env bash
# Pre-commit hooks: run formatters as host user so bind-mounted files stay owned by you.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
tool="${1:?tool name required (black, isort, ...)}"
shift

# pre-commit pasa rutas absolutas del host; en el contenedor el repo está en /app.
map_args=()
for path in "$@"; do
  case "$path" in
    "$ROOT"/*) map_args+=("${path#"$ROOT"/}") ;;
    *) map_args+=("$path") ;;
  esac
done

# Sin entrypoint: /entrypoint espera Postgres (se cuelga con --no-deps).
docker compose -f testing.local.yml -p erp-web-back-dev run --rm --no-deps \
  --user "$(id -u):$(id -g)" \
  --entrypoint "" \
  --workdir /app \
  -e HOME=/tmp \
  -e PYTHONPATH=/app \
  -e DJANGO_SETTINGS_MODULE=config.settings.test \
  django "$tool" "${map_args[@]}"
