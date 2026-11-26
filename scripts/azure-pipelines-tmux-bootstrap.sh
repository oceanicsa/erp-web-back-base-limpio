#!/usr/bin/env bash
# Ejecutado en el servidor por azure-pipelines.yml cuando DEPLOY_USE_TMUX=true.
# Argumento: ruta al script ya copiado (azure-pipelines-deploy-remote.sh).
# Variables de entorno: DEPLOY_PATH, COMPOSE_FILE, GIT_BRANCH, DEPLOY_RUN_GIT_PULL,
# RUN_DB_MIGRATIONS, RUN_TENANT_MIGRATIONS, DEPLOY_MIGRATE_WAIT_SECONDS,
# DEPLOY_TMUX_TARGET, DEPLOY_TMUX_WAIT_MAX_SECONDS, DEPLOY_REMOTE_TOKEN,
# DEPLOY_COMPOSE_LOGS_FOLLOW, DEPLOY_LOGS_SERVICES,
# DEPLOY_USE_REGISTRY_IMAGES, DEPLOY_IMAGE_TAG, DEPLOY_PULL_SERVICES,
# DEPLOY_REGISTRY_LOGIN, DOCR_TOKEN, DOCR_REGISTRY_HOST.

set -euo pipefail

DEPLOY_SCRIPT="${1:?Uso: $0 /ruta/al/azure-pipelines-deploy-remote.sh}"
TMUX_TARGET="${DEPLOY_TMUX_TARGET:-erp_web:erp_back_PRODUCCION}"
MAX_WAIT="${DEPLOY_TMUX_WAIT_MAX_SECONDS:-3600}"
TOKEN="${DEPLOY_REMOTE_TOKEN:-local}"

RUNNER="/tmp/azure-pipelines-runner-${TOKEN}.sh"
STATUS="/tmp/azure-pipelines-deploy-${TOKEN}.status"
DONE="/tmp/azure-pipelines-deploy-${TOKEN}.done"
rm -f "$STATUS" "$DONE"

{
  echo '#!/usr/bin/env bash'
  echo 'set -euo pipefail'
  echo 'export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"'
  echo 'command -v docker >/dev/null || { echo "ERROR: docker no en PATH en tmux. Usa DEPLOY_USE_TMUX=false."; exit 127; }'
  printf 'export DEPLOY_PATH=%q\n' "${DEPLOY_PATH:?}"
  printf 'export COMPOSE_FILE=%q\n' "${COMPOSE_FILE:?}"
  printf 'export GIT_BRANCH=%q\n' "${GIT_BRANCH:-deploy-pipeline}"
  printf 'export DEPLOY_RUN_GIT_PULL=%q\n' "${DEPLOY_RUN_GIT_PULL:-false}"
  printf 'export RUN_DB_MIGRATIONS=%q\n' "${RUN_DB_MIGRATIONS:-false}"
  printf 'export RUN_TENANT_MIGRATIONS=%q\n' "${RUN_TENANT_MIGRATIONS:-false}"
  printf 'export DEPLOY_MIGRATE_WAIT_SECONDS=%q\n' "${DEPLOY_MIGRATE_WAIT_SECONDS:?}"
  printf 'export DEPLOY_COMPOSE_LOGS_FOLLOW=%q\n' "${DEPLOY_COMPOSE_LOGS_FOLLOW:-false}"
  printf 'export DEPLOY_LOGS_SERVICES=%q\n' "${DEPLOY_LOGS_SERVICES:-django}"
  printf 'export DEPLOY_USE_REGISTRY_IMAGES=%q\n' "${DEPLOY_USE_REGISTRY_IMAGES:-false}"
  printf 'export DEPLOY_IMAGE_TAG=%q\n' "${DEPLOY_IMAGE_TAG:-}"
  printf 'export DJANGO_REGISTRY_IMAGE=%q\n' "${DJANGO_REGISTRY_IMAGE:-}"
  printf 'export DEPLOY_PULL_SERVICES=%q\n' "${DEPLOY_PULL_SERVICES:-django}"
  printf 'export DEPLOY_REGISTRY_LOGIN=%q\n' "${DEPLOY_REGISTRY_LOGIN:-false}"
  printf 'export DOCR_REGISTRY_HOST=%q\n' "${DOCR_REGISTRY_HOST:-registry.digitalocean.com}"
  if [ -n "${DOCR_TOKEN:-}" ]; then
    printf 'export DOCR_TOKEN=%q\n' "$DOCR_TOKEN"
  fi
  echo 'export DEPLOY_REMOTE_VIA_TMUX=1'
  printf 'exec bash %q\n' "$DEPLOY_SCRIPT"
} >"$RUNNER"
chmod +x "$RUNNER"

if ! command -v tmux >/dev/null 2>&1; then
  echo "tmux no está en PATH en el servidor."
  exit 1
fi

TMUX_SESSION="${TMUX_TARGET%%:*}"
if ! tmux has-session -t "$TMUX_SESSION" 2>/dev/null; then
  echo "No existe la sesión tmux '${TMUX_SESSION}' (objetivo: ${TMUX_TARGET})."
  exit 1
fi

tmux send-keys -t "$TMUX_TARGET" C-u
tmux send-keys -t "$TMUX_TARGET" "bash ${RUNNER}; EC=\$?; echo \$EC >${STATUS}; touch ${DONE}" C-m

i=0
while [ ! -f "$DONE" ]; do
  i=$((i + 1))
  if [ "$i" -gt "$MAX_WAIT" ]; then
    echo "Timeout (${MAX_WAIT}s) esperando despliegue en tmux (${TMUX_TARGET})."
    exit 1
  fi
  sleep 1
done

EC="$(cat "$STATUS")"
if [ "$EC" != "0" ]; then
  echo "Despliegue en tmux falló con código ${EC} (127 = comando no encontrado, p. ej. docker fuera de PATH)."
  echo "--- Últimas líneas de la pestaña ${TMUX_TARGET} ---"
  tmux capture-pane -t "$TMUX_TARGET" -p -S -80 2>/dev/null | tail -40 || true
  echo "--- fin ---"
fi
exit "$EC"
