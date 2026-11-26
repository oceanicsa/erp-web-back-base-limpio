"""Filtrado de clientes por segmento de marketing."""

from __future__ import annotations

from datetime import date
from typing import Iterable, Optional, Set

from ewoa.common.models.tercero import Tercero
from ewoa.marketing.models.segmento import SegmentoMarketing
from ewoa.marketing.services import comportamiento_compra_service as compras


def ids_terceros_en_segmento(segmento: SegmentoMarketing, hoy: date) -> Set[int]:
    """Resuelve los IDs de clientes activos que cumplen el segmento."""
    if not segmento.activo:
        return set()
    qs = Tercero.objects.filter(activo=True, es_cliente=True)
    if segmento.ciudad_id:
        qs = qs.filter(ciudad_id=segmento.ciudad_id)
    etiqueta_ids = list(segmento.etiquetas.values_list("id", flat=True))
    if etiqueta_ids:
        qs = qs.filter(etiquetas__in=etiqueta_ids).distinct()
    if segmento.compras_minimas and segmento.dias_periodo_compras:
        ids_compras = compras.terceros_con_compras_minimas(
            segmento.compras_minimas,
            segmento.dias_periodo_compras,
            hoy,
        )
        qs = qs.filter(id__in=ids_compras)
    if segmento.monto_minimo_ultima_compra is not None:
        candidatos = list(qs.values_list("id", flat=True))
        montos = compras.montos_ultima_compra_por_terceros(candidatos)
        ids_monto = {
            tid
            for tid in candidatos
            if (monto := montos.get(tid)) is not None
            and monto >= segmento.monto_minimo_ultima_compra
        }
        qs = qs.filter(id__in=ids_monto)
    return set(qs.values_list("id", flat=True))


def filtrar_terceros_por_segmento(
    tercero_ids: Iterable[int],
    segmento: Optional[SegmentoMarketing],
    hoy: date,
) -> Set[int]:
    base = {int(tid) for tid in tercero_ids if tid}
    if not segmento:
        return base
    permitidos = ids_terceros_en_segmento(segmento, hoy)
    return base & permitidos
