"""
Crea la cuenta comodín del mapa IA en el PUC tenant si falta (pruebas).

Uso:
  docker exec -i -e EMPRESA_ID=13 -e COMODIN=419595 ewoa_testing2_django \\
    python manage.py shell < scripts/asegurar_cuenta_comodin_ia_empresa.py
"""

from __future__ import annotations

import os

from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.routers import ensure_company_database

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
COMODIN = os.environ.get("COMODIN", "419595").strip()
PADRE_CUENTA = os.environ.get("PADRE_CUENTA", "4194").strip()


def main() -> None:
    empresa = SuscriptorEmpresa.objects.get(pk=EMPRESA_ID)
    set_current_db_name(ensure_company_database(empresa))
    existente = PlanDeCuentas.objects.filter(cuenta_contable=COMODIN).first()
    if existente is not None:
        if existente.tipo_cuenta != TipoCuentaChoices.DETALLE:
            existente.tipo_cuenta = TipoCuentaChoices.DETALLE
            existente.save(update_fields=["tipo_cuenta", "updated_at"])
            print(f"actualizado tipo detalle cuenta={COMODIN}")
        else:
            print(f"ya_existe cuenta={COMODIN}")
        clear_current_db_name()
        return

    padre = PlanDeCuentas.objects.filter(cuenta_contable=PADRE_CUENTA).first()
    PlanDeCuentas.objects.create(
        cuenta_contable=COMODIN,
        descripcion="Ajustes contables IA (comodín)",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        naturaleza=NaturalezaChoices.CREDITO,
        requiere_nit=False,
        requiere_centro_costo=False,
        cuenta_padre=padre,
    )
    print(f"creada cuenta={COMODIN} padre={PADRE_CUENTA}")
    clear_current_db_name()


main()
