"""Consultas de solo lectura sobre cuentas por pagar (CxP)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from django.db import router
from django.db.models import QuerySet, Sum

from ewoa.common.models.tercero import Tercero
from ewoa.cxp.models.documento_saldo import DocumentoCxp
from ewoa.mcp.selectors.cartera_filtros import aplicar_filtros_vencimiento
from ewoa.mcp.utils.db_schema import campos_disponibles, filtrar_only

_CANDIDATOS_CXP = (
    "id",
    "saldo",
    "valor_obligacion",
    "fecha_vencimiento",
    "documento_id",
    "documento__id",
    "documento__prefijo",
    "documento__numero_documento",
    "documento__fecha",
    "documento__tipo_de_documento_id",
    "documento__tipo_de_documento__descripcion",
    "documento__tercero_id",
    "documento__tercero__descripcion",
    "documento__tercero__identificacion",
)


def _campos_cxp_only(db_alias: str) -> tuple[str, ...]:
    return filtrar_only(DocumentoCxp, db_alias, _CANDIDATOS_CXP)


def documentos_pendientes(
    *,
    tercero_id: int | None = None,
    saldo_minimo: Decimal = Decimal("0"),
    fecha_corte: date | None = None,
    solo_vencidos: bool = False,
    dias_vencimiento_min: int | None = None,
    dias_vencimiento_max: int | None = None,
) -> QuerySet[DocumentoCxp]:
    db_alias = router.db_for_read(DocumentoCxp)
    consulta = (
        DocumentoCxp.objects.select_related(
            "documento",
            "documento__tercero",
            "documento__tipo_de_documento",
        )
        .only(*_campos_cxp_only(db_alias))
        .filter(saldo__gt=0)
        .order_by("documento__tercero__descripcion", "fecha_vencimiento")
    )

    if tercero_id:
        consulta = consulta.filter(documento__tercero_id=tercero_id)

    if saldo_minimo > 0:
        consulta = consulta.filter(saldo__gte=saldo_minimo)

    consulta = aplicar_filtros_vencimiento(
        consulta,
        fecha_corte=fecha_corte,
        solo_vencidos=solo_vencidos,
        dias_vencimiento_min=dias_vencimiento_min,
        dias_vencimiento_max=dias_vencimiento_max,
    )

    return consulta


def saldo_pendiente_total(
    *,
    tercero_id: int | None = None,
    saldo_minimo: Decimal = Decimal("0"),
    fecha_corte: date | None = None,
    solo_vencidos: bool = False,
    dias_vencimiento_min: int | None = None,
    dias_vencimiento_max: int | None = None,
) -> Decimal:
    consulta = documentos_pendientes(
        tercero_id=tercero_id,
        saldo_minimo=saldo_minimo,
        fecha_corte=fecha_corte,
        solo_vencidos=solo_vencidos,
        dias_vencimiento_min=dias_vencimiento_min,
        dias_vencimiento_max=dias_vencimiento_max,
    )
    agregado = consulta.aggregate(total=Sum("saldo"))
    return agregado["total"] or Decimal("0")


def _query_terceros_agregados(
    consulta: QuerySet[DocumentoCxp],
    *,
    saldo_minimo: Decimal,
) -> QuerySet:
    db_alias = router.db_for_read(Tercero)
    tercero_cols = campos_disponibles(
        db_alias,
        Tercero._meta.db_table,
        ("identificacion", "descripcion"),
    )
    values_fields = ["documento__tercero_id"]
    if "descripcion" in tercero_cols:
        values_fields.append("documento__tercero__descripcion")
    if "identificacion" in tercero_cols:
        values_fields.append("documento__tercero__identificacion")

    return (
        consulta.values(*values_fields)
        .annotate(saldo_total=Sum("saldo"))
        .filter(saldo_total__gte=saldo_minimo, documento__tercero_id__isnull=False)
        .order_by("-saldo_total")
    )


def contar_terceros_con_saldo(
    *,
    saldo_minimo: Decimal,
    fecha_corte: date | None = None,
    solo_vencidos: bool = False,
    dias_vencimiento_min: int | None = None,
    dias_vencimiento_max: int | None = None,
) -> int:
    consulta = documentos_pendientes(
        saldo_minimo=saldo_minimo,
        fecha_corte=fecha_corte,
        solo_vencidos=solo_vencidos,
        dias_vencimiento_min=dias_vencimiento_min,
        dias_vencimiento_max=dias_vencimiento_max,
    )
    return _query_terceros_agregados(consulta, saldo_minimo=saldo_minimo).count()


def terceros_con_saldo(
    *,
    saldo_minimo: Decimal,
    fecha_corte: date | None = None,
    solo_vencidos: bool = False,
    dias_vencimiento_min: int | None = None,
    dias_vencimiento_max: int | None = None,
    offset: int = 0,
    limite: int | None = None,
) -> list[dict]:
    consulta = documentos_pendientes(
        saldo_minimo=saldo_minimo,
        fecha_corte=fecha_corte,
        solo_vencidos=solo_vencidos,
        dias_vencimiento_min=dias_vencimiento_min,
        dias_vencimiento_max=dias_vencimiento_max,
    )
    agregados = _query_terceros_agregados(consulta, saldo_minimo=saldo_minimo)
    if limite is not None:
        agregados = agregados[offset : offset + limite]

    return [
        {
            "tercero_id": fila["documento__tercero_id"],
            "identificacion": fila.get("documento__tercero__identificacion") or "",
            "razon_social": fila.get("documento__tercero__descripcion") or "",
            "saldo_total": fila["saldo_total"],
        }
        for fila in agregados
    ]


def obtener_tercero(tercero_id: int) -> Tercero | None:
    db_alias = router.db_for_read(Tercero)
    campos = filtrar_only(
        Tercero,
        db_alias,
        ("id", "identificacion", "descripcion"),
    )
    return Tercero.objects.only(*campos).filter(pk=tercero_id).first()


def serializar_documento_cxp(documento_cxp: DocumentoCxp) -> dict[str, Any]:
    documento = documento_cxp.documento
    fila: dict[str, Any] = {
        "documento_id": documento.id,
        "tipo_documento": documento.tipo_de_documento.descripcion,
        "prefijo": documento.prefijo,
        "numero_documento": documento.numero_documento,
        "fecha": documento.fecha.isoformat(),
        "saldo": float(documento_cxp.saldo),
    }

    db_alias = router.db_for_read(DocumentoCxp)
    cxp_cols = campos_disponibles(
        db_alias,
        DocumentoCxp._meta.db_table,
        ("valor_obligacion", "fecha_vencimiento"),
    )
    if "valor_obligacion" in cxp_cols:
        fila["valor_obligacion"] = float(documento_cxp.valor_obligacion)
    if "fecha_vencimiento" in cxp_cols:
        fila["fecha_vencimiento"] = documento_cxp.fecha_vencimiento.isoformat()

    return fila
