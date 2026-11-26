"""Sincroniza flags de buzón FC en catálogo (SuscriptorEmpresa)."""

from __future__ import annotations

from typing import Optional

from ewoa.core.middleware import get_current_db_name, get_current_empresa
from ewoa.core.models.suscriptor import SuscriptorEmpresa


def resolve_empresa_id_catalogo() -> Optional[int]:
    empresa = get_current_empresa()
    if empresa is not None:
        return empresa.id
    db_name = get_current_db_name()
    if db_name and db_name.startswith("empresa_"):
        suffix = db_name.split("_", 1)[1]
        if suffix.isdigit():
            return int(suffix)
    return None


def set_correo_fc_buzon_activo(empresa_id: int, activo: bool) -> None:
    SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).update(
        correo_fc_buzon_activo=activo
    )


def sync_correo_fc_buzon_desde_tenant(activo: bool) -> None:
    empresa_id = resolve_empresa_id_catalogo()
    if empresa_id is None:
        return
    set_correo_fc_buzon_activo(empresa_id, activo)
