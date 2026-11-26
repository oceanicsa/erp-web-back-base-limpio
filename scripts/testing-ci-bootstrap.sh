#!/bin/bash
# Bootstrap de BD para CI (Azure / GitHub Actions).
# Equivalente al bloque RUN_DEFAULT_MIGRATE=1 de compose/testing/django/start,
# sin levantar uvicorn. Uso:
#   docker compose -f testing.ci.yml run --rm --no-deps django bash /app/scripts/testing-ci-bootstrap.sh

set -o errexit
set -o pipefail
set -o nounset

echo "==> [CI] Bootstrap de BD de pruebas (migrate + triggers + poblaciones)..."

python /app/manage_prod.py migrate
python manage.py migrate --noinput

python manage.py instalar_trigger_saldos \
  || echo "⚠️ instalar_trigger_saldos (puede que ya exista)"
python manage.py instalar_trigger_verificacion_saldos \
  || echo "⚠️ instalar_trigger_verificacion_saldos (puede que ya exista)"
python manage.py instalar_trigger_verificar_totales \
  || echo "⚠️ instalar_trigger_verificar_totales (puede que ya exista)"
python manage.py instalar_trigger_saldos_contables \
  || echo "⚠️ instalar_trigger_saldos_contables (puede que ya exista)"

python manage.py crear_superadmin

for cmd in \
  poblar_unidades_dian \
  poblar_unidades_medida \
  poblar_medios_pago_dian \
  poblar_formas_pago \
  poblar_tipos_identificacion \
  poblar_tercero_consumidor_final \
  poblar_paises \
  poblar_regiones \
  poblar_ciudades \
  poblar_responsabilidades_dian \
  poblar_tipos_impuesto_dian \
  poblar_motivos_notas_dc \
  poblar_tipos_operacion_dian \
  poblar_motivos_ajuste_ds \
  poblar_tipos_documento \
  poblar_plan_de_cuentas \
  poblar_nomenclatura_direcciones_dian \
  poblar_icui_tarifa \
  poblar_ibua_impuesto \
  poblar_ibua_tarifa
do
  python manage.py "$cmd" || echo "⚠️ $cmd (puede que ya exista)"
done

echo "==> [CI] Bootstrap de BD completado."
