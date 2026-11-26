#!/bin/sh
set -e
# RDS: auth_file dinámico. Crear userlist mínimo (postgres) si no existe
mkdir -p /etc/pgbouncer/userlist_mount
USERLIST="/etc/pgbouncer/userlist_mount/userlist.txt"
if [ ! -s "$USERLIST" ]; then
  if [ -z "$POSTGRES_USER" ] || [ -z "$POSTGRES_PASSWORD" ]; then
    echo "Falta POSTGRES_USER o POSTGRES_PASSWORD" >&2
    exit 1
  fi
  echo "\"$POSTGRES_USER\" \"$POSTGRES_PASSWORD\"" > "$USERLIST"
  echo "userlist inicial (postgres) creado; ejecutar sync_pgbouncer_userlist para usuarios de empresa"
fi
PGHOST="${PGBOUNCER_SERVER_HOST:-${POSTGRES_HOST:-postgres}}"
PGPORT="${PGBOUNCER_SERVER_PORT:-${POSTGRES_PORT:-5432}}"
sed -e "s|__PGHOST__|$PGHOST|g" -e "s|__PGPORT__|$PGPORT|g" \
  /etc/pgbouncer/pgbouncer.ini > /tmp/pgbouncer.ini && mv /tmp/pgbouncer.ini /etc/pgbouncer/pgbouncer.ini
exec /usr/bin/pgbouncer /etc/pgbouncer/pgbouncer.ini
