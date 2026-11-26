#!/usr/bin/env bash
# Restaura un dump PostgreSQL (pg_dump -Fc) de BD empresa en testing.local.yml
#
# Uso:
#   ./scripts/testing-local-restore-company.sh /ruta/s1012182320260212.dump
#   ./scripts/testing-local-restore-company.sh ./backups/s1012182320260212.dump s1012182320260212
#
# Requisitos:
#   - docker compose -f testing.local.yml up -d postgres
#   - Mismo FERNET_KEY que el entorno del dump (contraseñas en core_suscriptor)
#   - BD admin (ewoa) con registro core_suscriptorempresa para esa empresa
#
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

COMPOSE="docker compose -f testing.local.yml"
DUMP_PATH="${1:?Indique la ruta al archivo .dump}"
DB_NAME="${2:-$(basename "$DUMP_PATH" .dump)}"
CONTAINER="ewoa_testing_local_postgres"

if [ ! -f "$DUMP_PATH" ]; then
  echo "ERROR: no existe: $DUMP_PATH"
  exit 1
fi

# Credenciales locales (.envs/.local/.postgres)
set -a
# shellcheck disable=SC1091
source "$ROOT/.envs/.local/.postgres"
set +a

PGUSER="${POSTGRES_USER:?POSTGRES_USER no definido}"
PGPASSWORD="${POSTGRES_PASSWORD:?POSTGRES_PASSWORD no definido}"
export PGPASSWORD

echo "==> Copiando dump al volumen /backups del contenedor postgres..."
$COMPOSE up -d postgres
docker cp "$DUMP_PATH" "${CONTAINER}:/backups/restore.dump"

echo "==> Recreando base de datos: ${DB_NAME}"
$COMPOSE exec -T postgres psql -U "$PGUSER" -d postgres -v ON_ERROR_STOP=1 <<SQL
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE datname = '${DB_NAME}' AND pid <> pg_backend_pid();
SQL
$COMPOSE exec -T postgres dropdb -U "$PGUSER" --if-exists "$DB_NAME"
$COMPOSE exec -T postgres createdb -U "$PGUSER" -O "$PGUSER" "$DB_NAME"

echo "==> pg_restore (puede mostrar avisos; errores graves abortan)..."
set +e
$COMPOSE exec -T postgres pg_restore \
  -U "$PGUSER" \
  -d "$DB_NAME" \
  --no-owner \
  --role="$PGUSER" \
  --verbose \
  /backups/restore.dump
RESTORE_EXIT=$?
set -e
if [ "$RESTORE_EXIT" -gt 1 ]; then
  echo "ERROR: pg_restore terminó con código $RESTORE_EXIT"
  exit "$RESTORE_EXIT"
fi

echo ""
echo "==> Ajustando registro admin (ewoa) para apuntar a Postgres local..."
$COMPOSE run --rm -T \
  -e "RESTORE_DB_NAME=${DB_NAME}" \
  -e "LOCAL_PG_USER=${PGUSER}" \
  -e "LOCAL_PG_PASSWORD=${PGPASSWORD}" \
  django python manage.py shell <<'PY'
import os
from cryptography.fernet import Fernet
from django.conf import settings
from django.db import connection

db_name = os.environ.get("RESTORE_DB_NAME", "s1012182320260212")
pg_user = os.environ.get("LOCAL_PG_USER", "")
pg_pass = os.environ.get("LOCAL_PG_PASSWORD", "")

key = settings.FERNET_KEY
if isinstance(key, str):
    key = key.encode()
encrypted_pass = Fernet(key).encrypt(pg_pass.encode()).decode()

with connection.cursor() as cursor:
    cursor.execute(
        """
        SELECT se.id, se.nit, se.suscriptor_id
        FROM core_suscriptorempresa se
        WHERE se.bd_schema = %s
        LIMIT 1
        """,
        [db_name],
    )
    row = cursor.fetchone()

if not row:
    print(
        f"AVISO: no hay SuscriptorEmpresa con bd_schema={db_name!r} en la BD ewoa.\n"
        "       Ejecute antes: ./scripts/testing-local-restore-admin.sh ./ewoa_test.dump"
    )
else:
    empresa_id, nit, suscriptor_id = row
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE core_suscriptorempresa
            SET bd_host = %s, bd_port = %s
            WHERE id = %s
            """,
            ["postgres", "5432", empresa_id],
        )
        cursor.execute(
            """
            UPDATE core_suscriptor
            SET bd_user_name = %s, bd_password_user = %s
            WHERE id = %s
            """,
            [pg_user, encrypted_pass, suscriptor_id],
        )
    print(
        f"OK: empresa id={empresa_id} nit={nit} → postgres:5432/{db_name} usuario={pg_user}"
    )
PY

echo ""
echo "=============================================="
echo " Restauración de empresa completada: ${DB_NAME}"
echo " Siguiente: reinicie django y entre al ERP con un usuario de esa empresa"
echo "   docker compose -f testing.local.yml restart django"
echo "=============================================="
