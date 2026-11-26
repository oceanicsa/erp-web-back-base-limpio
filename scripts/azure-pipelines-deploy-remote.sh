#!/usr/bin/env bash
# Cuerpo remoto invocado por azure-pipelines.yml vía: ssh ... "VAR=... bash -s" < este archivo
#
# Modos:
#   DEPLOY_USE_REGISTRY_IMAGES=true (recomendado): sin git pull, sin docker build;
#     login opcional al registry, docker compose pull, up -d.
#   DEPLOY_USE_REGISTRY_IMAGES=false: flujo legacy (git pull, build django, up).
#
# Variables habituales: DEPLOY_PATH, COMPOSE_FILE, GIT_BRANCH, DEPLOY_RUN_GIT_PULL,
# RUN_DB_MIGRATIONS, RUN_TENANT_MIGRATIONS, DEPLOY_MIGRATE_WAIT_SECONDS,
# DEPLOY_COMPOSE_LOGS_FOLLOW, DEPLOY_LOGS_SERVICES.
#
# Registry (cuando DEPLOY_USE_REGISTRY_IMAGES=true):
#   DEPLOY_IMAGE_TAG        (obligatoria; p. ej. Build.BuildId desde Azure)
#   DJANGO_REGISTRY_IMAGE   (en .env del servidor, sin tag; ej. registry.digitalocean.com/aicont-oceanic/erp-web-back)
#   DEPLOY_PULL_SERVICES    (opcional; defecto: django; lista separada por espacios)
#   DEPLOY_REGISTRY_LOGIN   (opcional; true para docker login en cada deploy)
#   DOCR_TOKEN              (opcional; PAT de DigitalOcean; usuario y contraseña son el token)
#   DOCR_REGISTRY_HOST      (opcional; defecto: registry.digitalocean.com)
#
# Migraciones: si RUN_DB_MIGRATIONS / RUN_TENANT_MIGRATIONS no se exportan, el defecto en este script es true
# (útil al ejecutar el script a mano); el pipeline en azure-pipelines.yml las envía explícitamente (p. ej. false).

set -euo pipefail

# PATH explícito: no cargar /etc/profile ni .bashrc (byobu y otros scripts rompen con set -u).
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"

echo "=== azure-pipelines-deploy-remote.sh ==="
echo "DEPLOY_PATH=${DEPLOY_PATH:?}"
echo "COMPOSE_FILE=${COMPOSE_FILE:?}"

if [ ! -d "$DEPLOY_PATH" ]; then
  echo "ERROR: no existe el directorio DEPLOY_PATH: ${DEPLOY_PATH}"
  exit 1
fi
cd "$DEPLOY_PATH"

IFS=':' read -ra _preflight_compose <<<"${COMPOSE_FILE}"
for _cf in "${_preflight_compose[@]}"; do
  if [ ! -f "$_cf" ]; then
    echo "ERROR: falta archivo compose en el servidor: ${DEPLOY_PATH}/${_cf}"
    echo "El pipeline copia compose/deploy/*.yml; verifica DEPLOY_PATH y que testing.yml exista (git pull una vez si hace falta)."
    exit 1
  fi
done

# No usar `source .env`: claves con guiones (X-Faclatam-Token) no son válidas en bash.
# Docker Compose lee .env por su cuenta vía env_file en testing.yml.
# DJANGO_REGISTRY_IMAGE y DEPLOY_IMAGE_TAG deben venir del pipeline (SSH).
export DJANGO_REGISTRY_IMAGE="${DJANGO_REGISTRY_IMAGE:-}"
export DEPLOY_IMAGE_TAG="${DEPLOY_IMAGE_TAG:-}"

USE_REGISTRY="${DEPLOY_USE_REGISTRY_IMAGES:-false}"
if [ "$USE_REGISTRY" = "True" ]; then USE_REGISTRY=true; fi
if [ "$USE_REGISTRY" = "False" ]; then USE_REGISTRY=false; fi

if ! command -v docker >/dev/null 2>&1; then
  echo "ERROR: comando 'docker' no encontrado en PATH=${PATH}"
  echo "En tmux: define DEPLOY_USE_TMUX=false en Azure o asegura docker en /usr/bin."
  exit 127
fi
if docker compose version >/dev/null 2>&1; then
  COMPOSE_BIN=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE_BIN=(docker-compose)
else
  echo "ERROR: ni 'docker compose' ni 'docker-compose' disponibles."
  exit 127
fi

IFS=':' read -ra _compose_paths <<<"${COMPOSE_FILE:?}"
COMPOSE_ARGS=("${COMPOSE_BIN[@]}")
for _cf in "${_compose_paths[@]}"; do
  COMPOSE_ARGS+=(-f "$_cf")
done

dc() {
  "${COMPOSE_ARGS[@]}" "$@"
}

# testing.yml fija container_name; si `compose down` no los ve (proyecto distinto,
# servicio nuevo, contenedor huérfano), `up` falla con "already in use".
# Mantener alineado con container_name en testing.yml.
_STACK_FIXED_CONTAINER_NAMES=(
  init_pgbouncer_userlist
  ewoa_testing_django
  ewoa_testing_mcp
  ewoa_testing_contabilidad_worker
  ewoa_testing_pgbouncer
  ewoa_testing_postgres
  ewoa_testing_redis
  ewoa_testing_nginx
  ewoa_testing_traefik
  ewoa_testing_pgadmin
)

remove_stale_testing_stack_containers() {
  local name cid
  for name in "${_STACK_FIXED_CONTAINER_NAMES[@]}"; do
    docker rm -f "$name" 2>/dev/null || true
  done
  # Residual: cualquier otro ewoa_testing_* (runs manuales, nombres viejos)
  while IFS= read -r cid; do
    if [ -n "$cid" ]; then
      docker rm -f "$cid" 2>/dev/null || true
    fi
  done < <(docker ps -aq --filter "name=ewoa_testing_" 2>/dev/null || true)
}

registry_login() {
  local reg_host="${DOCR_REGISTRY_HOST:-registry.digitalocean.com}"
  local login="${DEPLOY_REGISTRY_LOGIN:-false}"
  if [ -n "${DOCR_TOKEN:-}" ]; then
    echo "Docker: login en ${reg_host} (DOCR_TOKEN desde pipeline)..."
    printf '%s' "$DOCR_TOKEN" | docker login "$reg_host" -u "$DOCR_TOKEN" --password-stdin
    return 0
  fi
  if [ "$login" = "true" ] || [ "$login" = "True" ]; then
    echo "ERROR: DEPLOY_REGISTRY_LOGIN=true pero DOCR_TOKEN no llegó al servidor. Defínelo como secreto en Azure."
    exit 1
  fi
  echo "AVISO: sin DOCR_TOKEN en este deploy; se asume 'docker login' ya hecho en la EC2 para ${reg_host}."
}

if [ "$USE_REGISTRY" = "true" ]; then
  if [ -z "${DEPLOY_IMAGE_TAG:-}" ]; then
    echo "ERROR: DEPLOY_IMAGE_TAG vacío. En Azure no dejes DEPLOY_IMAGE_TAG='' sin AZURE_BUILD_ID, o define un tag explícito."
    exit 1
  fi
  if [ -z "${DJANGO_REGISTRY_IMAGE:-}" ]; then
    echo "ERROR: falta DJANGO_REGISTRY_IMAGE en ${DEPLOY_PATH}/.env"
    echo "Ejemplo: DJANGO_REGISTRY_IMAGE=registry.digitalocean.com/aicont-oceanic/erp-web-back"
    exit 1
  fi
  echo "Modo registry: ${DJANGO_REGISTRY_IMAGE}:${DEPLOY_IMAGE_TAG} (sin git pull ni docker build)."
  export DEPLOY_IMAGE_TAG
  registry_login
else
  if [ "${DEPLOY_RUN_GIT_PULL:-true}" = "true" ]; then
    echo "Git: fetch y pull de '${GIT_BRANCH}'..."
    git fetch origin "${GIT_BRANCH}"
    git checkout "${GIT_BRANCH}"
    git pull --ff-only origin "${GIT_BRANCH}"
  else
    echo "DEPLOY_RUN_GIT_PULL=false: se usa el código ya presente en disco."
  fi
fi

echo "Docker: deteniendo stack previo (down --remove-orphans, sin -v para conservar volúmenes de BD)..."
dc down --remove-orphans || true
remove_stale_testing_stack_containers

if [ "$USE_REGISTRY" = "true" ]; then
  echo "Docker: pull (${COMPOSE_FILE}) servicios: ${DEPLOY_PULL_SERVICES:-django}..."
  read -r -a _pull_svc <<<"${DEPLOY_PULL_SERVICES:-django}"
  if [ "${#_pull_svc[@]}" -eq 0 ]; then
    _pull_svc=(django)
  fi
  dc pull "${_pull_svc[@]}"
  echo "Docker: up -d (${COMPOSE_FILE})..."
  dc up -d
else
  echo "Docker: build django + up -d (${COMPOSE_FILE})..."
  dc build django
  dc up -d
fi

RUN_DB="${RUN_DB_MIGRATIONS:-true}"
RUN_TENANT="${RUN_TENANT_MIGRATIONS:-true}"

if [ "$RUN_DB" = "true" ] || [ "$RUN_TENANT" = "true" ]; then
  echo "Esperando ${DEPLOY_MIGRATE_WAIT_SECONDS:-15}s antes del primer migrate..."
  sleep "${DEPLOY_MIGRATE_WAIT_SECONDS:-15}"
fi

if [ "$RUN_DB" = "true" ]; then
  echo "RUN_DB_MIGRATIONS: manage_prod.py migrate + manage.py migrate --noinput"
  dc exec -T django bash -lc \
    'cd /app && python /app/manage_prod.py migrate && python manage.py migrate --noinput'
else
  echo "RUN_DB_MIGRATIONS=false: se omiten migraciones estándar."
fi

if [ "$RUN_TENANT" = "true" ]; then
  echo "RUN_TENANT_MIGRATIONS: migrate_empresa --noinput"
  dc exec -T django bash -lc \
    'cd /app && python manage.py migrate_empresa --noinput'
else
  echo "RUN_TENANT_MIGRATIONS=false: se omite migrate_empresa."
fi

if [ "$RUN_DB" != "true" ] && [ "$RUN_TENANT" != "true" ]; then
  echo "Ningún migrate ejecutado (RUN_DB_MIGRATIONS y RUN_TENANT_MIGRATIONS desactivados)."
fi

# Seguir logs sin bloquear el job de Azure: solo con TTY (p. ej. pestaña tmux) o vía runner tmux.
FOLLOW="${DEPLOY_COMPOSE_LOGS_FOLLOW:-false}"
if [ "$FOLLOW" = "true" ] || [ "$FOLLOW" = "True" ]; then
  if [ "${DEPLOY_REMOTE_VIA_TMUX:-}" != "1" ] && [ ! -t 1 ]; then
    echo "DEPLOY_COMPOSE_LOGS_FOLLOW=true omitido (sin TTY ni DEPLOY_REMOTE_VIA_TMUX; en SSH de CI se perdería el tail)."
  else
    echo "Dejando 'docker compose logs -f' en segundo plano en esta consola (Ctrl+C lo detiene)."
    if [ "${DEPLOY_LOGS_SERVICES:-django}" = "ALL" ]; then
      dc logs -f &
    else
      read -r -a _log_svc <<<"${DEPLOY_LOGS_SERVICES:-django}"
      if [ "${#_log_svc[@]}" -eq 0 ]; then
        _log_svc=(django)
      fi
      dc logs -f "${_log_svc[@]}" &
    fi
    disown "$!" 2>/dev/null || true
  fi
fi
