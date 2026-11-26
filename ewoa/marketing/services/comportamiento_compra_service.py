"""Consultas de comportamiento de compra para campañas."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from django.db.models import Max, OuterRef, Q, Subquery, Sum

from ewoa.common.models.tercero import Tercero
from ewoa.inventory.models.documentos import Documento
from ewoa.marketing.constants.compra_marketing import CLASES_DOCUMENTO_COMPRA_MARKETING


def _documentos_compra_qs():
    return Documento.objects.filter(
        tipo_de_documento__clase_documento__in=CLASES_DOCUMENTO_COMPRA_MARKETING,
        tercero__isnull=False,
        anulado=False,
    )


def ultima_compra_por_tercero(tercero_ids: list[int]) -> dict[int, date]:
    """Fecha de la compra más reciente por cliente."""
    if not tercero_ids:
        return {}
    filas = (
        _documentos_compra_qs()
        .filter(tercero_id__in=tercero_ids)
        .values("tercero_id")
        .annotate(ultima=Max("fecha"))
    )
    return {int(fila["tercero_id"]): fila["ultima"] for fila in filas if fila["ultima"]}


def monto_ultima_compra(tercero_id: int) -> Optional[Decimal]:
    ultima = (
        _documentos_compra_qs()
        .filter(tercero_id=tercero_id)
        .order_by("-fecha", "-id")
        .values_list("tot_gran_total", flat=True)
        .first()
    )
    if ultima is None:
        return None
    return Decimal(str(ultima))


def montos_ultima_compra_por_terceros(tercero_ids: list[int]) -> dict[int, Decimal]:
    """Monto de la compra más reciente por cliente (una sola consulta)."""
    if not tercero_ids:
        return {}

    ultimo_documento = (
        _documentos_compra_qs()
        .filter(tercero_id=OuterRef("pk"))
        .order_by("-fecha", "-id")
    )
    filas = (
        Tercero.objects.filter(id__in=tercero_ids)
        .annotate(monto_ultima=Subquery(ultimo_documento.values("tot_gran_total")[:1]))
        .values_list("id", "monto_ultima")
    )
    return {
        int(tercero_id): Decimal(str(monto))
        for tercero_id, monto in filas
        if monto is not None
    }


def contar_compras_periodo(tercero_id: int, dias: int, hasta: date) -> int:
    desde = hasta - timedelta(days=dias)
    return (
        _documentos_compra_qs()
        .filter(tercero_id=tercero_id, fecha__gte=desde, fecha__lte=hasta)
        .count()
    )


def terceros_inactivos_por_compras(dias_inactividad: int, hoy: date) -> list[dict]:
    """
    Clientes cuya última compra (cualquier doc de venta configurado) supera el umbral.
    """
    limite = hoy - timedelta(days=dias_inactividad)
    return list(
        _documentos_compra_qs()
        .values("tercero_id")
        .annotate(ultima=Max("fecha"))
        .filter(ultima__lte=limite)
    )


def terceros_con_compras_minimas(
    compras_minimas: int,
    dias_periodo: int,
    hoy: date,
) -> set[int]:
    desde = hoy - timedelta(days=dias_periodo)
    filas = (
        _documentos_compra_qs()
        .filter(fecha__gte=desde, fecha__lte=hoy)
        .values("tercero_id")
        .annotate(total=Count("id"))
        .filter(total__gte=compras_minimas)
    )
    return {int(fila["tercero_id"]) for fila in filas}
