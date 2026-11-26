# -*- coding: utf-8 -*-
"""
Persistencia de líneas RF/RI en ``inm_documento_impuesto``.

Puente entre:
- Orquestador / cálculo automático (escribe detalle al aplicar reglas).
- Modal manual (reemplaza filas y recalcula cabecera con la suma).
- Impresión / GET retención (lee detalle; fallback a totales de cabecera).

Al guardar con ``impuestos[]``, ``totales_desde_detalle`` actualiza
``tot_valor_retefuente`` / ``tot_valor_reteica`` en el documento.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Optional

from django.db import transaction

from ewoa.inventory.models.documento_impuesto import (
    DocumentoImpuesto,
    OrigenDocumentoImpuestoChoices,
    TipoDocumentoImpuestoChoices,
)
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.services.retenciones.constants import SEIS_DECIMALES

_Q6 = SEIS_DECIMALES


def _q6(valor: Any) -> Decimal:
    return Decimal(str(valor or 0)).quantize(_Q6, rounding=ROUND_HALF_UP)


def _clave_linea_impuesto(
    tipo: str,
    grupo_id: Any,
    gasto_id: Any,
) -> tuple[str, Any, Any]:
    return (tipo, grupo_id, gasto_id)


def _fusionar_linea_impuesto(
    acumulado: dict[str, Any],
    *,
    base: Decimal,
    valor: Decimal,
    porcentaje: Decimal,
) -> None:
    """Fusiona duplicados (mismo tipo/grupo/gasto); no duplica valor si la base es igual."""
    base_prev = _q6(acumulado["base"])
    valor_prev = _q6(acumulado["valor"])
    if base_prev == _q6(base):
        acumulado["valor"] = max(valor_prev, _q6(valor))
        if _q6(acumulado["porcentaje"]) <= 0 and _q6(porcentaje) > 0:
            acumulado["porcentaje"] = _q6(porcentaje)
        return
    acumulado["base"] = base_prev + _q6(base)
    acumulado["valor"] = valor_prev + _q6(valor)


def _agregar_lineas_impuesto_agregadas(
    agregados: dict[tuple, dict[str, Any]],
    raw: dict[str, Any],
) -> None:
    tipo = str(raw.get("tipo") or "").strip().lower()
    if tipo not in TipoDocumentoImpuestoChoices.values:
        return
    valor = _q6(raw.get("valor"))
    if valor <= 0:
        return
    grupo_id = raw.get("grupo_id") or raw.get("grupo")
    gasto_id = raw.get("gasto_id") or raw.get("gasto")
    clave = _clave_linea_impuesto(tipo, grupo_id, gasto_id)
    base = _q6(raw.get("base"))
    pct = _q6(raw.get("porcentaje"))
    if clave not in agregados:
        agregados[clave] = {
            "tipo": tipo,
            "grupo_id": grupo_id,
            "gasto_id": gasto_id,
            "concepto_retencion_id": raw.get("concepto_retencion_id")
            or raw.get("concepto_retencion"),
            "base": base,
            "porcentaje": pct,
            "valor": valor,
            "origen": str(
                raw.get("origen") or OrigenDocumentoImpuestoChoices.ORQUESTADOR
            ),
            "es_declarante": bool(raw.get("es_declarante")),
        }
        return
    _fusionar_linea_impuesto(
        agregados[clave],
        base=base,
        valor=valor,
        porcentaje=pct,
    )


def reemplazar_impuestos_documento(
    documento: Documento | int,
    lineas: Iterable[dict[str, Any]],
) -> list[DocumentoImpuesto]:
    """
    Borra el detalle previo del documento y crea las filas indicadas.

    Cada dict acepta: tipo, base, porcentaje, valor, grupo_id|grupo,
    gasto_id|gasto, concepto_retencion_id|concepto_retencion,
    origen, es_declarante.
    """
    documento_id = documento if isinstance(documento, int) else documento.id
    creados: list[DocumentoImpuesto] = []
    agregados: dict[tuple, dict[str, Any]] = {}
    for raw in lineas:
        _agregar_lineas_impuesto_agregadas(agregados, raw)
    with transaction.atomic():
        DocumentoImpuesto.objects.filter(documento_id=documento_id).delete()
        for raw in agregados.values():
            tipo = str(raw.get("tipo") or "").strip().lower()
            valor = _q6(raw.get("valor"))
            if valor <= 0:
                continue
            creados.append(
                DocumentoImpuesto(
                    documento_id=documento_id,
                    tipo=tipo,
                    grupo_id=raw.get("grupo_id") or raw.get("grupo"),
                    gasto_id=raw.get("gasto_id") or raw.get("gasto"),
                    concepto_retencion_id=raw.get("concepto_retencion_id")
                    or raw.get("concepto_retencion"),
                    base=_q6(raw.get("base")),
                    porcentaje=_q6(raw.get("porcentaje")),
                    valor=valor,
                    origen=str(
                        raw.get("origen") or OrigenDocumentoImpuestoChoices.ORQUESTADOR
                    ),
                    es_declarante=bool(raw.get("es_declarante")),
                )
            )
        if creados:
            DocumentoImpuesto.objects.bulk_create(creados)
    return list(
        DocumentoImpuesto.objects.filter(documento_id=documento_id).order_by("id")
    )


def sincronizar_desde_detalle_orquestador(
    documento: Documento,
    *,
    detalle_rf: Optional[dict[str, Any]] = None,
    valor_ri: Decimal = Decimal("0"),
    base_ri: Decimal = Decimal("0"),
    porcentaje_ri: Decimal = Decimal("0"),
    es_declarante: bool = False,
) -> list[DocumentoImpuesto]:
    """
    Arma filas desde el ``detalle.lineas`` del calculador RF (agregadas por
    grupo/gasto) + una fila RI global.
    """
    agregados: dict[tuple, dict[str, Any]] = {}
    lineas_rf = (detalle_rf or {}).get("lineas") or []
    for linea in lineas_rf:
        valor = _q6(linea.get("valor"))
        if valor <= 0:
            continue
        origen_item = str(linea.get("origen") or "").lower()
        grupo_id = linea.get("grupo_id")
        gasto_id = linea.get("gasto_id")
        if origen_item == "gasto":
            gasto_id = gasto_id or linea.get("referencia_id")
            origen_fila = OrigenDocumentoImpuestoChoices.GASTO
            clave = ("gasto", gasto_id)
        else:
            grupo_id = grupo_id or (
                linea.get("referencia_id") if origen_item == "grupo" else None
            )
            origen_fila = OrigenDocumentoImpuestoChoices.GRUPO
            clave = ("grupo", grupo_id)
        pct = linea.get("pct")
        if pct is None:
            pct = linea.get("porcentaje") or 0
        if clave not in agregados:
            agregados[clave] = {
                "tipo": TipoDocumentoImpuestoChoices.RETEFUENTE,
                "grupo_id": grupo_id,
                "gasto_id": gasto_id,
                "concepto_retencion_id": linea.get("concepto_id")
                or linea.get("concepto_retencion_id"),
                "base": Decimal("0"),
                "porcentaje": _q6(pct),
                "valor": Decimal("0"),
                "origen": origen_fila,
                "es_declarante": es_declarante,
            }
        agregados[clave]["base"] = _q6(agregados[clave]["base"]) + _q6(
            linea.get("base")
        )
        agregados[clave]["valor"] = _q6(agregados[clave]["valor"]) + valor

    filas: list[dict[str, Any]] = list(agregados.values())

    if _q6(valor_ri) > 0:
        filas.append(
            {
                "tipo": TipoDocumentoImpuestoChoices.RETEICA,
                "base": base_ri,
                "porcentaje": porcentaje_ri,
                "valor": valor_ri,
                "origen": OrigenDocumentoImpuestoChoices.EMPRESA,
                "es_declarante": es_declarante,
            }
        )

    return reemplazar_impuestos_documento(documento, filas)


def sincronizar_desde_totales_cabecera(
    documento: Documento,
    *,
    origen: str = OrigenDocumentoImpuestoChoices.MANUAL,
) -> list[DocumentoImpuesto]:
    """
    Fallback: una fila RF y/o RI con base aproximada de cabecera (sin desglose).
    """
    base = _q6(documento.tot_gran_total) - _q6(documento.tot_valor_iva)
    if base < 0:
        base = Decimal("0")
    rf = _q6(documento.tot_valor_retefuente)
    ri = _q6(documento.tot_valor_reteica)
    filas: list[dict[str, Any]] = []
    if rf > 0:
        pct = (
            (rf * Decimal("100") / base).quantize(Decimal("0.000001"))
            if base
            else Decimal("0")
        )
        filas.append(
            {
                "tipo": TipoDocumentoImpuestoChoices.RETEFUENTE,
                "base": base,
                "porcentaje": pct,
                "valor": rf,
                "origen": origen,
                "es_declarante": bool(
                    getattr(getattr(documento, "tercero", None), "es_declarante", False)
                ),
            }
        )
    if ri > 0:
        pct = (
            (ri * Decimal("100") / base).quantize(Decimal("0.000001"))
            if base
            else Decimal("0")
        )
        filas.append(
            {
                "tipo": TipoDocumentoImpuestoChoices.RETEICA,
                "base": base,
                "porcentaje": pct,
                "valor": ri,
                "origen": origen,
                "es_declarante": bool(
                    getattr(getattr(documento, "tercero", None), "es_declarante", False)
                ),
            }
        )
    return reemplazar_impuestos_documento(documento, filas)


def listar_serializado(documento_id: int) -> list[dict[str, Any]]:
    qs = (
        DocumentoImpuesto.objects.filter(documento_id=documento_id)
        .select_related("grupo", "gasto", "concepto_retencion")
        .order_by("tipo", "id")
    )
    return [row.serializar_api() for row in qs]


def totales_desde_detalle(documento_id: int) -> tuple[Decimal, Decimal]:
    from django.db.models import Sum

    qs = DocumentoImpuesto.objects.filter(documento_id=documento_id)
    rf = qs.filter(tipo=TipoDocumentoImpuestoChoices.RETEFUENTE).aggregate(
        t=Sum("valor")
    )["t"]
    ri = qs.filter(tipo=TipoDocumentoImpuestoChoices.RETEICA).aggregate(t=Sum("valor"))[
        "t"
    ]
    return _q6(rf), _q6(ri)
