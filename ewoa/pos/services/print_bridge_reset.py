"""
Reinicio PrintBridge en tenant (agentes, impresoras, emparejamiento).
"""

from __future__ import annotations

import logging

from django.db import transaction
from django.db.utils import ProgrammingError
from django.utils.translation import gettext

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.pos.models.print_bridge import (
    PrintBridgeAgente,
    PrintBridgeEnrollCode,
    PrintBridgeImpresora,
    PrintBridgeJob,
)
from ewoa.pos.models.print_bridge_enroll_code_index import PrintBridgeEnrollCodeIndex
from ewoa.pos.models.print_bridge_tenant_key_index import PrintBridgeTenantKeyIndex
from ewoa.pos.services.printnode_asignaciones_cleanup import (
    limpiar_asignaciones_printnode,
)

logger = logging.getLogger(__name__)


def _delete_catalog_indexes(empresa_id: int) -> dict[str, int]:
    eid = int(empresa_id)
    enroll_deleted = 0
    tenant_deleted = 0
    try:
        with transaction.atomic():
            enroll_deleted, _ = (
                PrintBridgeEnrollCodeIndex.objects.using("default")
                .filter(empresa_id=eid)
                .delete()
            )
            tenant_deleted, _ = (
                PrintBridgeTenantKeyIndex.objects.using("default")
                .filter(empresa_id=eid)
                .delete()
            )
    except ProgrammingError:
        logger.exception(
            "PrintBridge reset: índices catálogo no disponibles empresa_id=%s",
            eid,
        )
    return {
        "enroll_index": enroll_deleted,
        "tenant_key_index": tenant_deleted,
    }


def reset_print_bridge_configuration(
    *,
    empresa_id: int,
    borrar_tenant_key: bool = True,
) -> dict[str, int]:
    """Borra agentes, impresoras, cola y códigos; limpia asignaciones POS.

    Opcionalmente rota tenant_key (re-descargar instalador).
    """
    if not empresa_id:
        raise ValueError(gettext("Empresa no identificada."))

    with transaction.atomic():
        jobs_deleted, _ = PrintBridgeJob.objects.all().delete()
        impresoras_deleted, _ = PrintBridgeImpresora.objects.all().delete()
        agentes_deleted, _ = PrintBridgeAgente.objects.all().delete()
        enroll_deleted, _ = PrintBridgeEnrollCode.objects.all().delete()
        asign_stats = limpiar_asignaciones_printnode()

        tenant_key_deleted = 0
        if borrar_tenant_key:
            tenant_key_deleted, _ = ConfiguracionGeneral.objects.filter(
                configuracion="print_bridge_tenant_key",
            ).delete()

    index_stats: dict[str, int] = {}
    if borrar_tenant_key:
        index_stats = _delete_catalog_indexes(int(empresa_id))

    stats = {
        "jobs": jobs_deleted,
        "impresoras": impresoras_deleted,
        "agentes": agentes_deleted,
        "enroll_codes": enroll_deleted,
        "kds_secciones": asign_stats.get("kds_secciones", 0),
        "bodegas_configuracion": asign_stats.get("bodegas_configuracion", 0),
        "tenant_key": tenant_key_deleted,
        "enroll_index": index_stats.get("enroll_index", 0),
        "tenant_key_index": index_stats.get("tenant_key_index", 0),
    }
    logger.info(
        "PrintBridge reset empresa_id=%s stats=%s",
        empresa_id,
        stats,
    )
    return stats
