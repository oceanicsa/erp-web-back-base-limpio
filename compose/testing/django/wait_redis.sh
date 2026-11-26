#!/bin/sh
# Espera DNS de Redis antes de arrancar workers (evita carrera al recrear compose).
REDIS_HOST="${REDIS_WAIT_HOST:-redis}"
MAX_ATTEMPTS="${REDIS_WAIT_MAX_ATTEMPTS:-90}"
SLEEP_SEC="${REDIS_WAIT_SLEEP_SEC:-2}"

attempt=1
while [ "$attempt" -le "$MAX_ATTEMPTS" ]; do
  if getent hosts "$REDIS_HOST" >/dev/null 2>&1; then
    exec "$@"
  fi
  echo "Esperando Redis (${REDIS_HOST})... intento ${attempt}/${MAX_ATTEMPTS}"
  attempt=$((attempt + 1))
  sleep "$SLEEP_SEC"
done

echo "Redis no disponible tras ${MAX_ATTEMPTS} intentos."
exit 1
