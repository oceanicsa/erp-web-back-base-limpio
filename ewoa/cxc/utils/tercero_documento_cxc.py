"""
Tercero efectivo en cartera CxC (operador crediticio vs cliente).
"""

from __future__ import annotations

from django.db.models import Q

from ewoa.common.models.tercero import Tercero
from ewoa.inventory.models.documentos import Documento


def tercero_cxc_desde_documento(documento: Documento) -> Tercero | None:
    """
    Operador crediticio en cabecera sustituye al cliente en cartera.
    """
    if documento.operador_crediticio_id:
        return documento.operador_crediticio
    return documento.tercero


def tercero_id_cxc_desde_documento(documento: Documento) -> int | None:
    ter = tercero_cxc_desde_documento(documento)
    return ter.pk if ter else None


def q_documento_pertenece_tercero_cxc(tercero_id: int) -> Q:
    return Q(documento__operador_crediticio_id=tercero_id) | Q(
        documento__operador_crediticio__isnull=True,
        documento__tercero_id=tercero_id,
    )


def q_documento_terceros_cxc_en(tercero_ids: list[int]) -> Q:
    return Q(documento__operador_crediticio_id__in=tercero_ids) | Q(
        documento__operador_crediticio__isnull=True,
        documento__tercero_id__in=tercero_ids,
    )


def q_documento_tipo_tercero_cxc(tipo_tercero_id: int) -> Q:
    return Q(documento__operador_crediticio__tipo_tercero_id=tipo_tercero_id) | Q(
        documento__operador_crediticio__isnull=True,
        documento__tercero__tipo_tercero_id=tipo_tercero_id,
    )


def q_documento_vendedores_cxc(vendedores_ids: list[int]) -> Q:
    return Q(documento__operador_crediticio__vendedor_id__in=vendedores_ids) | Q(
        documento__operador_crediticio__isnull=True,
        documento__tercero__vendedor_id__in=vendedores_ids,
    )


def q_documento_ciudades_cxc(ciudad_ids: list[int]) -> Q:
    return Q(documento__operador_crediticio__ciudad_id__in=ciudad_ids) | Q(
        documento__operador_crediticio__isnull=True,
        documento__tercero__ciudad_id__in=ciudad_ids,
    )
