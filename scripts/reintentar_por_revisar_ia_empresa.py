"""
Reintenta contabilización IA para filas abiertas en Por revisar (tenant).

Uso:
  docker exec -i ewoa_testing2_django python manage.py shell \\
    < scripts/reintentar_por_revisar_ia_empresa.py

Variable EMPRESA_ID al inicio del script.
"""

from __future__ import annotations

from django.contrib.auth import get_user_model

from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.services.contabilidad_ia_por_revisar_acciones_service import (
    ContabilidadIaPorRevisarAccionesService,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name, set_current_user
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.routers import ensure_company_database

EMPRESA_ID = 13


def main() -> None:
    user_model = get_user_model()
    empresa = SuscriptorEmpresa.objects.get(pk=EMPRESA_ID)
    db = ensure_company_database(empresa)
    set_current_db_name(db)
    user = user_model.objects.filter(is_superuser=True, is_active=True).first()
    user.empresa_id = EMPRESA_ID
    set_current_user(user)

    filas = list(
        ContabilidadIaPorRevisar.objects.filter(resuelto=False).order_by("id")
    )
    print(f"reintentar total={len(filas)}")
    ok = 0
    por_rev = 0
    err = 0
    for idx, fila in enumerate(filas, start=1):
        try:
            res = ContabilidadIaPorRevisarAccionesService.reintentar(
                user,
                int(fila.documento_id),
                origen=fila.origen,
            )
            if res.get("procesado"):
                ok += 1
            elif res.get("por_revisar"):
                por_rev += 1
            else:
                err += 1
        except Exception as exc:
            err += 1
            if err <= 8:
                print(f"  err doc={fila.documento_id} {exc}")
        if idx % 10 == 0 or idx == len(filas):
            print(f"  progreso {idx}/{len(filas)} ok={ok} por_rev={por_rev} err={err}")
    print(f"FIN ok={ok} por_revisar={por_rev} err={err}")
    clear_current_db_name()


main()
