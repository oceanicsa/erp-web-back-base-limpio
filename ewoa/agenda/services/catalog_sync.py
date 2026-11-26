"""
Espejo catálogo: flag recordatorios agenda.
"""

from __future__ import annotations

from typing import Optional

from ewoa.core.middleware import get_current_db_name, get_current_empresa
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import resolve_company_db_alias
from ewoa.users.utils import sync_suscriptorempresa_mirror_to_tenant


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


def set_agenda_recordatorios_cron_activo(empresa_id: int, activo: bool) -> None:
    SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).update(
        agenda_recordatorios_cron_activo=activo
    )


def activar_agenda_recordatorios_cron_desde_uso() -> None:
    """
    Marca el cron en catálogo al usar agenda (como correo_fc_buzon_activo).
    """
    empresa_id = resolve_empresa_id_catalogo()
    if empresa_id is None:
        return
    empresa = (
        SuscriptorEmpresa.objects.using("default")
        .filter(pk=empresa_id)
        .only("id", "agenda_recordatorios_cron_activo", "bd_schema")
        .first()
    )
    if empresa is None or empresa.agenda_recordatorios_cron_activo:
        return
    set_agenda_recordatorios_cron_activo(empresa_id, True)
    db_alias = resolve_company_db_alias(empresa_id)
    if db_alias:
        sync_suscriptorempresa_mirror_to_tenant(db_alias, empresa_id)
