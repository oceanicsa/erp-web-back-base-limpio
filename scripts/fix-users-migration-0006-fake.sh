#!/usr/bin/env bash
# Repara historial: users.0007 en django_migrations pero sin users.0006.
# Django ejecuta check_consistent_history ANTES de "migrate ... --fake".
# Ver docs/TESTING_LOCAL.md
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
COMPOSE=(docker compose -f testing.local.yml)

SQL="$(cat <<'EOSQL'
INSERT INTO django_migrations (app, name, applied)
SELECT 'users', '0005_alter_usuarioimprimirmarcado_configuracion', NOW()
WHERE NOT EXISTS (
  SELECT 1 FROM django_migrations
  WHERE app = 'users' AND name = '0005_alter_usuarioimprimirmarcado_configuracion'
);
INSERT INTO django_migrations (app, name, applied)
SELECT 'users', '0006_user_empresa_bodega_fk', NOW()
WHERE NOT EXISTS (
  SELECT 1 FROM django_migrations
  WHERE app = 'users' AND name = '0006_user_empresa_bodega_fk'
);
EOSQL
)"

echo "$SQL" | "${COMPOSE[@]}" exec -T postgres bash -lc 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

echo "Listo: users.0005 y users.0006 registradas en django_migrations (solo metadatos)."
echo "Con dump restaurado no ejecute migrate en default; reinicie django:"
echo "  docker compose -f testing.local.yml restart django"
