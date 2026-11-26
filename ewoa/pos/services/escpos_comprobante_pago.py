"""
Ticket ESC/POS para comprobante de pago POS (comprobante_pago_tirilla.html).
"""

# pylint: disable=duplicate-code

from __future__ import annotations

from typing import Any

from ewoa.inventory.constants.documento_constants import (
    PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA,
)
from ewoa.pos.services.escpos_factura import (
    _bloque_adquiriente,
    _bloque_caja_totales_tirilla,
    _bloque_domicilio_datos,
    _bloque_formas_y_medios_pago,
    _bloque_resolucion,
    _encabezado_items_factura,
    _item_factura,
)
from ewoa.pos.services.escpos_image import escpos_raster_from_base64
from ewoa.pos.services.escpos_precuenta import (
    BOTTOM_FEED_LINES,
    SECTION_GAP_LINES,
    EscposPrecuentaLayout,
    _ancho_linea_escpos_tirilla,
    _escpos_iniciar_estilo_tirilla,
    _escpos_restaurar_estilo,
    _feed,
    _linea_centro,
    _linea_contenido,
    _linea_kv,
    _linea_separador,
)

TITULO_COMPROBANTE = "Comprobante de pago"


def _pie_comprobante_escpos(context: dict[str, Any]) -> str:
    pie = context.get("pie_software_oceanic")
    if pie:
        return str(pie).strip()
    return PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA


# pylint: disable=too-many-locals,too-many-statements
def build_escpos_comprobante_pago_bytes(
    context: dict[str, Any],
    *,
    width: int | None = None,
) -> bytes:
    effective_width = width if width is not None else _ancho_linea_escpos_tirilla()
    layout = EscposPrecuentaLayout.resolve(effective_width)
    documento = context.get("documento")
    empresa = context.get("empresa") or {}
    adquiriente = context.get("adquiriente") or {}
    items = context.get("items") or []
    impuestos = context.get("impuestos") or []
    totales_fmt = context.get("documento_totales_fmt") or {}
    propina_tirilla = context.get("propina_tirilla") or {}
    resolucion = context.get("resolucion")
    es_detalle_gasto = bool(context.get("es_detalle_gasto"))

    prefijo = getattr(documento, "prefijo", "") or ""
    numero = getattr(documento, "numero_documento", "") or ""
    numero_documento_impresion = (
        context.get("numero_documento_impresion") or ""
    ).strip() or f"{prefijo}-{numero}"
    created_at = getattr(documento, "created_at", None)
    fecha_emision = created_at.strftime("%d/%m/%Y %H:%M:%S") if created_at else "-"

    gs = b"\x1d"
    buf = bytearray()
    buf.extend(_escpos_iniciar_estilo_tirilla())
    buf.extend(_feed(1))

    logo_raster = escpos_raster_from_base64(
        str(context.get("logo_base64") or ""),
        mime_type=str(context.get("logo_mime_type") or "image/png"),
    )
    if logo_raster:
        buf.extend(logo_raster)
        buf.extend(_feed(1))

    buf.extend(
        _linea_centro(layout, str(empresa.get("razon_social") or "Oceanic"), bold=True)
    )
    nit_lbl = empresa.get("nit_etiqueta") or "NIT"
    buf.extend(
        _linea_centro(layout, f"{nit_lbl}: {empresa.get('nit') or 'N/A'}", bold=True)
    )
    buf.extend(_linea_centro(layout, TITULO_COMPROBANTE, bold=True))
    buf.extend(_linea_separador(layout))

    buf.extend(_linea_kv(layout, "Documento", numero_documento_impresion))
    buf.extend(_linea_kv(layout, "Fecha emision", fecha_emision))
    almacen = (context.get("almacen_descripcion") or "").strip() or "-"
    buf.extend(_linea_kv(layout, "Almacen", almacen))
    buf.extend(_bloque_resolucion(layout, resolucion, prefijo))
    buf.extend(_bloque_adquiriente(layout, adquiriente))
    buf.extend(_bloque_domicilio_datos(layout, context.get("domicilio_tirilla")))
    buf.extend(_linea_separador(layout))

    if items:
        buf.extend(_feed(1))
        buf.extend(_encabezado_items_factura(layout, es_detalle_gasto=es_detalle_gasto))
        buf.extend(_linea_separador(layout))
        for item in items:
            buf.extend(_item_factura(layout, item))
        buf.extend(_linea_separador(layout))
        lineas = context.get("total_lineas_items", len(items))
        cant_fmt = context.get("total_cantidad_items_fmt") or ""
        buf.extend(
            _linea_contenido(
                layout,
                f"Lineas: {lineas} - Cantidad total: {cant_fmt}",
            )
        )
        buf.extend(_feed(SECTION_GAP_LINES))
        buf.extend(
            _bloque_caja_totales_tirilla(
                layout,
                context,
                impuestos=impuestos,
                totales_fmt=totales_fmt,
                propina_tirilla=propina_tirilla,
                bolsas_tirilla=context.get("bolsas_tirilla"),
                es_detalle_gasto=es_detalle_gasto,
            )
        )
    else:
        buf.extend(_linea_centro(layout, "No hay productos"))

    buf.extend(_bloque_formas_y_medios_pago(layout, context))

    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(1))
    buf.extend(_linea_centro(layout, _pie_comprobante_escpos(context)))
    buf.extend(_feed(BOTTOM_FEED_LINES))
    buf.extend(_escpos_restaurar_estilo())
    buf.extend(gs + b"V\x00")
    return bytes(buf)
