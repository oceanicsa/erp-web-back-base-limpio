"""Quita IDs PrintNode de KDS y bodegas al pasar a PrintBridge."""

from __future__ import annotations

import logging

from django.db.models import Q
from django.utils.translation import gettext as _

from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion
from ewoa.pos.models.kds import PosKdsSeccion

logger = logging.getLogger(__name__)


def limpiar_asignaciones_printnode() -> dict[str, int]:
    """
    Borra impresora_id / nombre_impresora guardados para PrintNode.
    El asistente debe reasignar impresoras PrintBridge.
    """
    kds_qs = PosKdsSeccion.objects.filter(
        Q(impresora_id__isnull=False)
        | (Q(nombre_impresora__isnull=False) & ~Q(nombre_impresora=""))
    )
    bodega_qs = PosBodegaConfiguracion.objects.filter(
        Q(impresora_id__isnull=False)
        | (Q(nombre_impresora__isnull=False) & ~Q(nombre_impresora=""))
    )
    kds_count = kds_qs.count()
    bodega_count = bodega_qs.count()
    kds_qs.update(impresora_id=None, nombre_impresora=None)
    bodega_qs.update(impresora_id=None, nombre_impresora=None)
    logger.info(
        "PrintNode asignaciones limpiadas: kds_secciones=%s bodegas=%s",
        kds_count,
        bodega_count,
    )
    return {
        "kds_secciones": kds_count,
        "bodegas_configuracion": bodega_count,
    }


def limpiar_asignaciones_printnode_empresa(empresa_id: int) -> dict[str, int]:
    """Limpia en la BD tenant (p. ej. llamada internal desde admin al activar)."""
    from ewoa.core.middleware import clear_current_db_name, set_current_db_name
    from ewoa.core.models.suscriptor import SuscriptorEmpresa
    from ewoa.core.services.company_db_resolver import CompanyDbResolver

    eid = int(empresa_id)
    if (
        not SuscriptorEmpresa.objects.using("default")
        .filter(pk=eid)
        .exists()
    ):
        raise ValueError(_("Empresa no encontrada."))
    db_alias = CompanyDbResolver.resolve_company_db(eid)
    set_current_db_name(db_alias)
    try:
        return limpiar_asignaciones_printnode()
    finally:
        clear_current_db_name()
