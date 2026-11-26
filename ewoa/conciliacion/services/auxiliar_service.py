"""
Servicio de Auxiliar Contable para el Portal de Conciliación.

Endpoint: GET /api/conciliacion/auxiliar/
Parámetros: empresaId, fechaInicial, fechaFinal

Retorna movimientos contabilizados (no anulados) del rango, más el
saldo_inicial por cuenta al inicio del rango (movimientos anteriores
a fechaInicial), necesario para «Saldo contabilidad» en el portal.

Estructura de cada fila de movimiento:
    fecha, documento, tercero, cuenta, detalle, debito, credito, saldo
    (saldo por fila llega en 0; el acumulado lo calcula el portal partiendo
    de saldo_inicial de la cuenta).
"""

from __future__ import annotations

import base64
import json
import logging
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Case, DecimalField, F, QuerySet, Sum, Value, When
from django.db.models.functions import Coalesce

from ewoa.conciliacion.utils.validacion import validar_rango_fechas_conciliacion
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.saldo_contable import SaldoContable

logger = logging.getLogger(__name__)

_DECIMAL_FIELD = DecimalField(max_digits=20, decimal_places=6)
_ZERO = Value(Decimal("0"), output_field=_DECIMAL_FIELD)
_CENTAVO = Decimal("0.01")


def _decimal_to_float(value: Any) -> float:
    try:
        dec = Decimal(str(value if value is not None else 0)).quantize(_CENTAVO)
    except (InvalidOperation, ValueError, TypeError):
        return 0.0
    return float(dec)


def _q_rango_fechas(fecha_inicial: date, fecha_final: date):
    """Rango por fecha_texto (incluye mes 13 / cierre)."""
    from django.db.models import Q

    return Q(
        documento__fecha_texto__gte=fecha_inicial.isoformat(),
        documento__fecha_texto__lte=fecha_final.isoformat(),
    )


def _queryset_items(fecha_inicial: date, fecha_final: date) -> QuerySet:
    """Retorna DocumentoCtItem contabilizados, no anulados, dentro del rango."""
    q_rango = _q_rango_fechas(fecha_inicial, fecha_final)
    return (
        DocumentoCtItem.objects.filter(q_rango, documento__anulado=False)
        .select_related(
            "documento",
            "documento__tipo_comprobante",
            "documento__tercero",
            "cuenta_contable",
            "tercero",
        )
        .order_by(
            "documento__fecha_texto",
            "documento__id",
            "numero_item",
        )
    )


def _serializar_item(item: DocumentoCtItem) -> dict[str, Any]:
    """Convierte un DocumentoCtItem en el dict de respuesta."""
    doc = item.documento

    tipo_comp = getattr(doc, "tipo_comprobante", None)
    codigo_tipo = (
        getattr(tipo_comp, "codigo", None) or getattr(tipo_comp, "nombre", None) or ""
    )
    prefijo = (getattr(doc, "prefijo", None) or "").strip()
    numero = str(getattr(doc, "numero_documento", None) or "").strip()
    if prefijo and numero:
        documento_label = f"{prefijo}-{numero}"
    elif codigo_tipo and numero:
        documento_label = f"{codigo_tipo}-{numero}"
    elif numero:
        documento_label = numero
    else:
        documento_label = str(doc.pk)

    tercero_obj = getattr(item, "tercero", None) or getattr(doc, "tercero", None)
    if tercero_obj:
        tercero_label = (
            getattr(tercero_obj, "nombre_persona_o_empresa", None)
            or getattr(tercero_obj, "descripcion", None)
            or str(tercero_obj)
        )
    else:
        tercero_label = ""

    cuenta_obj = getattr(item, "cuenta_contable", None)
    cuenta_codigo = getattr(cuenta_obj, "cuenta_contable", None) or ""

    try:
        from datetime import date as dt_date

        if doc.mes and 1 <= int(doc.mes) <= 12:
            fecha_str = dt_date(doc.anio, doc.mes, doc.dia).isoformat()
        else:
            fecha_str = doc.fecha_texto or ""
    except (TypeError, ValueError):
        fecha_str = doc.fecha_texto or ""

    detalle = (getattr(doc, "observaciones", None) or "").strip()

    valor = _decimal_to_float(getattr(item, "valor_movimiento", 0))
    es_debito = item.debito_credito == DebitoCreditoChoices.DEBITO
    debito = valor if es_debito else 0.0
    credito = 0.0 if es_debito else valor

    return {
        "fecha": fecha_str,
        "documento": documento_label,
        "tercero": str(tercero_label).strip(),
        "cuenta": str(cuenta_codigo).strip(),
        "detalle": detalle,
        "debito": debito,
        "credito": credito,
        "saldo": 0.0,
    }


def _calcular_saldos_iniciales(fecha_inicial: date) -> list[dict[str, Any]]:
    """
    Saldo contable por cuenta al inicio del rango (antes de fechaInicial).

    Parte del saldo inicial mensual (saldo_anterior) en SaldoContable (anio, mes).
    Si fecha_inicial es posterior al día 1, solo calcula débitos y créditos del mes
    hasta la fecha solicitada.
    Para cuentas sin registro en SaldoContable, acumula movimientos previos como fallback.
    """
    anio = fecha_inicial.year
    mes = fecha_inicial.month
    fecha_inicial_iso = fecha_inicial.isoformat()

    # 1. Saldo inicial mensual desde la entidad SaldoContable (cte_saldo_contable)
    saldos_sc = (
        SaldoContable.objects.filter(anio=anio, mes=mes)
        .values(cuenta=F("cuenta_contable__cuenta_contable"))
        .annotate(
            saldo_apertura=Coalesce(
                Sum("saldo_anterior"),
                _ZERO,
                output_field=_DECIMAL_FIELD,
            )
        )
    )
    mapa_apertura: dict[str, Decimal] = {
        str(fila["cuenta"]).strip(): (fila["saldo_apertura"] or Decimal("0"))
        for fila in saldos_sc
        if fila.get("cuenta")
    }

    # 2. Si fecha_inicial > día 1, solo calcular débitos/créditos del mes a la fecha solicitada
    mapa_intra: dict[str, Decimal] = {}
    if fecha_inicial.day > 1:
        primer_dia_iso = date(anio, mes, 1).isoformat()
        filas_intra = (
            DocumentoCtItem.objects.filter(
                documento__anulado=False,
                documento__fecha_texto__gte=primer_dia_iso,
                documento__fecha_texto__lt=fecha_inicial_iso,
            )
            .values(cuenta=F("cuenta_contable__cuenta_contable"))
            .annotate(
                debitos=Coalesce(
                    Sum(
                        Case(
                            When(
                                debito_credito=DebitoCreditoChoices.DEBITO,
                                then=F("valor_movimiento"),
                            ),
                            default=_ZERO,
                            output_field=_DECIMAL_FIELD,
                        )
                    ),
                    _ZERO,
                ),
                creditos=Coalesce(
                    Sum(
                        Case(
                            When(
                                debito_credito=DebitoCreditoChoices.CREDITO,
                                then=F("valor_movimiento"),
                            ),
                            default=_ZERO,
                            output_field=_DECIMAL_FIELD,
                        )
                    ),
                    _ZERO,
                ),
            )
        )
        for fila in filas_intra:
            cuenta = str(fila.get("cuenta") or "").strip()
            if cuenta:
                mapa_intra[cuenta] = (fila["debitos"] or Decimal("0")) - (
                    fila["creditos"] or Decimal("0")
                )

    # 3. Fallback para cuentas con movimientos previos no registradas en SaldoContable
    mapa_fallback: dict[str, Decimal] = {}
    filas_fallback = (
        DocumentoCtItem.objects.filter(
            documento__anulado=False,
            documento__fecha_texto__lt=fecha_inicial_iso,
        )
        .exclude(cuenta_contable__cuenta_contable__in=mapa_apertura.keys())
        .values(cuenta=F("cuenta_contable__cuenta_contable"))
        .annotate(
            debitos=Coalesce(
                Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.DEBITO,
                            then=F("valor_movimiento"),
                        ),
                        default=_ZERO,
                        output_field=_DECIMAL_FIELD,
                    )
                ),
                _ZERO,
            ),
            creditos=Coalesce(
                Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.CREDITO,
                            then=F("valor_movimiento"),
                        ),
                        default=_ZERO,
                        output_field=_DECIMAL_FIELD,
                    )
                ),
                _ZERO,
            ),
        )
    )
    for fila in filas_fallback:
        cuenta = str(fila.get("cuenta") or "").strip()
        if cuenta:
            mapa_fallback[cuenta] = (fila["debitos"] or Decimal("0")) - (
                fila["creditos"] or Decimal("0")
            )

    todas_cuentas = sorted(
        set(mapa_apertura.keys()) | set(mapa_intra.keys()) | set(mapa_fallback.keys())
    )
    resultado: list[dict[str, Any]] = []
    for cuenta in todas_cuentas:
        if cuenta in mapa_apertura:
            saldo = mapa_apertura[cuenta] + mapa_intra.get(cuenta, Decimal("0"))
        elif cuenta in mapa_intra:
            saldo = mapa_intra[cuenta]
        else:
            saldo = mapa_fallback[cuenta]
        if saldo != Decimal("0"):
            resultado.append({"cuenta": cuenta, "saldo": _decimal_to_float(saldo)})
    return resultado


def _completar_saldos_con_cuentas_del_rango(
    saldos: list[dict[str, Any]],
    movimientos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Incluye cuentas del rango sin movimiento previo (saldo_inicial = 0)."""
    por_cuenta = {s["cuenta"]: s["saldo"] for s in saldos}
    for mov in movimientos:
        cuenta = str(mov.get("cuenta") or "").strip()
        if cuenta and cuenta not in por_cuenta:
            por_cuenta[cuenta] = 0.0
    return [
        {"cuenta": cuenta, "saldo": float(saldo)}
        for cuenta, saldo in sorted(por_cuenta.items())
    ]


def consultar_auxiliar_portal(
    fecha_inicial_str: str | None,
    fecha_final_str: str | None,
) -> dict[str, Any]:
    """
    Consulta el auxiliar y retorna el sobre para el portal.

    Returns:
        {
          "data": "<base64 JSON array de movimientos>",
          "saldo_inicial": [{"cuenta": "111005", "saldo": 1500000.0, "saldo_inicial": 1500000.0, "saldo_final": 1750000.0}, ...],
          "saldo_final": [{"cuenta": "111005", "saldo": 1750000.0, "saldo_final": 1750000.0}, ...]
        }
    """
    fecha_inicial, fecha_final = validar_rango_fechas_conciliacion(
        fecha_inicial_str, fecha_final_str
    )
    items_qs = _queryset_items(fecha_inicial, fecha_final)
    movimientos = [_serializar_item(item) for item in items_qs]

    saldos_ini = _completar_saldos_con_cuentas_del_rango(
        _calcular_saldos_iniciales(fecha_inicial),
        movimientos,
    )

    delta_rango: dict[str, Decimal] = defaultdict(Decimal)
    for mov in movimientos:
        cuenta = str(mov.get("cuenta") or "").strip()
        if not cuenta:
            continue
        debito = Decimal(str(mov.get("debito") or 0))
        credito = Decimal(str(mov.get("credito") or 0))
        delta_rango[cuenta] += debito - credito

    saldos_iniciales: list[dict[str, Any]] = []
    saldos_finales: list[dict[str, Any]] = []
    for item in saldos_ini:
        cuenta = item["cuenta"]
        s_ini = float(item["saldo"])
        s_fin = _decimal_to_float(
            Decimal(str(s_ini)) + delta_rango.get(cuenta, Decimal("0"))
        )
        saldos_iniciales.append(
            {
                "cuenta": cuenta,
                "saldo": s_ini,
                "saldo_inicial": s_ini,
                "saldo_final": s_fin,
            }
        )
        saldos_finales.append(
            {
                "cuenta": cuenta,
                "saldo": s_fin,
                "saldo_final": s_fin,
            }
        )

    json_bytes = json.dumps(movimientos, ensure_ascii=False).encode("utf-8")
    b64 = base64.b64encode(json_bytes).decode("ascii")

    logger.info(
        "Auxiliar conciliación: %d movimientos, %d saldos entre %s y %s",
        len(movimientos),
        len(saldos_iniciales),
        fecha_inicial,
        fecha_final,
    )
    return {
        "data": b64,
        "saldo_inicial": saldos_iniciales,
        "saldo_final": saldos_finales,
    }


def consultar_auxiliar_base64(
    fecha_inicial_str: str | None,
    fecha_final_str: str | None,
) -> str:
    """Compat: solo el base64 de movimientos (sin saldo_inicial)."""
    return consultar_auxiliar_portal(fecha_inicial_str, fecha_final_str)["data"]
