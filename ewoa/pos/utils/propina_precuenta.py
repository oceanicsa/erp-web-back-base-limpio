"""Propina sugerida de precuenta POS — base única JSON / PDF."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.utils.formatters import formato_colombiano


def texto_ley_propina_voluntaria(porcentaje: int) -> str:
    """Aviso legal Ley 1935 de 2018 (precuenta POS)."""
    pct_fmt = formato_colombiano(porcentaje, decimales=0)
    return (
        f"Conforme a la Ley 1935 de 2018, la propina sugerida ({pct_fmt}%) "
        "es voluntaria: puede aceptarla, rechazarla o modificarla."
    )


def total_item_precuenta(item, *, impuestos_incluidos_en_precio: bool) -> Decimal:
    """Misma regla que PosDocumentoService._build_precuenta_payload."""
    tot_gran = getattr(item, "tot_gran_total", None)
    if tot_gran is not None and Decimal(str(tot_gran)) > 0:
        return Decimal(str(tot_gran))

    if not impuestos_incluidos_en_precio:
        return Decimal("0")

    cantidad = getattr(item, "cantidad", Decimal("0")) or Decimal("0")
    precio_unitario = getattr(item, "precio_unitario", Decimal("0")) or Decimal("0")
    descuento_porcentaje = Decimal(str(getattr(item, "descuento_porcentaje", 0) or 0))
    descuento_valor = Decimal(str(getattr(item, "descuento_valor", 0) or 0))
    bruto = Decimal(str(cantidad)) * Decimal(str(precio_unitario))

    # Con % de descuento el backend también persiste descuento_valor (monto fiscal).
    # Restar ambos duplica el descuento (p. ej. cupón marketing 5%).
    if descuento_porcentaje > 0:
        descuento = (bruto * descuento_porcentaje) / Decimal("100")
        total = bruto - descuento
    elif descuento_valor > 0:
        total = bruto - descuento_valor
    else:
        total = bruto

    return total if total > 0 else Decimal("0")


def base_propina_precuenta(documento, items=None) -> Decimal:
    """
    Base sobre la que se calcula el % de propina en precuenta.

    Si el impuesto va incluido en el precio, suma líneas (precio×cant − desc);
    si no, usa tot_gran_total.
    """
    impuestos_incluidos = ConfiguracionGeneral.empresa_impuesto_incluido_en_precio()
    if not impuestos_incluidos:
        return getattr(documento, "tot_gran_total", None) or Decimal("0")

    if items is None:
        items = list(
            documento.documentos_items.select_related("producto").order_by(
                "numero_item"
            )
        )
    total = Decimal("0")
    for item in items:
        total += total_item_precuenta(item, impuestos_incluidos_en_precio=True)
    return total


def total_documento_precuenta(documento, items=None) -> Decimal:
    """Total del pedido para precuenta (ítems; con IVA incluido sin flete en base)."""
    impuestos_incluidos = ConfiguracionGeneral.empresa_impuesto_incluido_en_precio()
    total_documento = Decimal(str(getattr(documento, "tot_gran_total", None) or 0))
    if not impuestos_incluidos:
        return total_documento

    if items is None:
        items = list(
            documento.documentos_items.select_related("producto").order_by(
                "numero_item"
            )
        )
    total_items = Decimal("0")
    for item in items:
        total_items += total_item_precuenta(item, impuestos_incluidos_en_precio=True)
    if total_items > 0:
        return total_items
    return total_documento


def total_a_pagar_con_propina(
    documento, *, total_documento: Decimal, propina_val: Decimal
) -> Decimal:
    """Total a pagar: cabecera (flete/bolsas) + propina sugerida o cobrada."""
    tot_gran = Decimal(str(getattr(documento, "tot_gran_total", None) or 0))
    base_total = max(tot_gran, total_documento)
    return base_total + propina_val


def tipo_documento_requiere_propina(documento) -> bool:
    """False si el tipo de documento tiene ``cab_req_propina`` en No."""
    from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices

    tipo = getattr(documento, "tipo_de_documento", None)
    if tipo is None:
        return True
    cab_req = getattr(tipo, "cab_req_propina", None)
    return int(cab_req or 0) != CabReqTipoDocumentoChoices.NO


def calcular_propina_precuenta(
    documento, *, items=None, base: Decimal | None = None
) -> dict[str, Any]:
    """
    Porcentaje y valor de propina sugerida (config pos_propina_porcentaje).

    Si ``cab_req_propina`` del tipo de documento es No, no hay propina.
    Con 0% en config el valor es 0 (no se fuerza 10).
    """
    base_doc = base if base is not None else base_propina_precuenta(documento, items)
    if not tipo_documento_requiere_propina(documento):
        return {"porcentaje": 0, "valor": Decimal("0"), "base": base_doc}

    propina_pct = ConfiguracionGeneral.get_int("pos_propina_porcentaje", default=10)
    if propina_pct is None:
        propina_pct = 10
    propina_pct = int(propina_pct)
    propina_val = Decimal("0")
    if propina_pct > 0 and base_doc > 0:
        propina_val = (base_doc * Decimal(propina_pct)) / Decimal("100")
    return {
        "porcentaje": propina_pct,
        "valor": propina_val,
        "base": base_doc,
    }


def propina_registrada_en_pagos(documento) -> Decimal:
    """Suma propinas ya cobradas en líneas de pago del documento."""
    total = Decimal("0")
    try:
        pagos = documento.documentos_pagos.all()
    except Exception:
        return Decimal("0")
    for dp in pagos:
        try:
            total += Decimal(str(getattr(dp, "valor_propina", None) or 0))
        except Exception:
            continue
    return total


def documento_ya_cobrado(documento) -> bool:
    """True si el documento tiene pagos registrados (POS, QR, etc.)."""
    from ewoa.inventory.models.documentos import EstadoPagoChoices

    if int(getattr(documento, "estado_pago", 0) or 0) == EstadoPagoChoices.PAGADO:
        return True
    try:
        return documento.documentos_pagos.exists()
    except Exception:
        return False


def resolver_propina_precuenta(
    documento, *, items=None, base: Decimal | None = None
) -> dict[str, Any]:
    """
    Sin cobrar: propina sugerida según config POS.
    Ya cobrado: solo la propina registrada en pagos (puede ser 0).
    """
    base_doc = base if base is not None else base_propina_precuenta(documento, items)
    if documento_ya_cobrado(documento):
        propina_val = propina_registrada_en_pagos(documento)
        propina_pct = 0
        if propina_val > 0 and base_doc > 0:
            propina_pct = int(
                (propina_val * Decimal("100") / base_doc).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            )
        return {
            "porcentaje": propina_pct,
            "valor": propina_val,
            "base": base_doc,
            "es_sugerida": False,
        }

    info = calcular_propina_precuenta(documento, items=items, base=base)
    info["es_sugerida"] = True
    return info


def construir_precuenta_propina_context(documento, items=None) -> dict[str, Any]:
    """
    Contexto ``precuenta_propina`` para PDF precuenta POS.

    Misma regla que JSON y ESC/POS.
    """
    inactivo: dict[str, Any] = {"activo": False}
    if items is None:
        items = list(
            documento.documentos_items.select_related("producto").order_by(
                "numero_item"
            )
        )
    total_documento = total_documento_precuenta(documento, items)
    propina_info = resolver_propina_precuenta(
        documento, items=items, base=total_documento
    )
    propina_val = propina_info["valor"]
    if propina_val <= 0:
        return inactivo

    propina_pct = int(propina_info["porcentaje"])
    es_sugerida = bool(propina_info.get("es_sugerida", True))
    tot_con = total_a_pagar_con_propina(
        documento, total_documento=total_documento, propina_val=propina_val
    )
    etiqueta_propina = (
        f"Propina sugerida ({formato_colombiano(propina_pct, decimales=0)}%)"
        if es_sugerida and propina_pct > 0
        else "Propina"
    )
    return {
        "activo": True,
        "porcentaje": propina_pct,
        "porcentaje_fmt": formato_colombiano(propina_pct, decimales=0),
        "valor_fmt": formato_colombiano(propina_val),
        "total_con_propina_fmt": formato_colombiano(tot_con),
        "total_documento_fmt": formato_colombiano(total_documento),
        "subtotal_documento_fmt": formato_colombiano(total_documento),
        "es_sugerida": es_sugerida,
        "etiqueta_propina": etiqueta_propina,
        "texto_ley_propina": (
            texto_ley_propina_voluntaria(propina_pct)
            if es_sugerida and propina_pct > 0
            else ""
        ),
    }
