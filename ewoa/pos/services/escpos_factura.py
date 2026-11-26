"""
Ticket ESC/POS para factura tirilla POS (misma estructura que factura_tirilla.html).
"""

from __future__ import annotations

import textwrap
from decimal import Decimal
from typing import Any

from ewoa.inventory.constants.documento_constants import (
    PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA,
    PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA,
)
from ewoa.inventory.utils.resolucion_dian_texto import format_texto_resolucion_dian
from ewoa.pos.services.escpos_image import escpos_qr_max_px, escpos_raster_from_base64
from ewoa.pos.services.escpos_precuenta import (
    BOTTOM_FEED_LINES,
    FOOTER_OCEANIC,
    SECTION_GAP_LINES,
    EscposPrecuentaLayout,
    _ancho_linea_escpos_tirilla,
    _encabezado_impuestos,
    _escpos_iniciar_estilo_tirilla,
    _escpos_restaurar_estilo,
    _feed,
    _fila_impuesto,
    _fmt_numero_escpos,
    _linea_centro,
    _linea_contenido,
    _linea_doble,
    _linea_kv,
    _linea_separador,
    _linea_tabla_items,
    _lineas_envueltas,
    _parrafo_escpos,
    _trunc,
)

FOOTER_FACTURA_VENTA_ELECTRONICA_LINEAS = (
    PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA,
    PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA,
)


def _lineas_pie_tirilla_escpos(context: dict[str, Any]) -> list[str]:
    """
    Una sola pasada de pie (evita duplicar representación impresa + software).
    """
    if not context.get("es_documento_electronico"):
        return list(FOOTER_OCEANIC)

    vistas: set[str] = set()
    lineas: list[str] = []
    for clave in ("pie_representacion_impresa", "pie_software_oceanic"):
        texto = context.get(clave)
        if not texto:
            continue
        t = str(texto).strip()
        if t and t not in vistas:
            vistas.add(t)
            lineas.append(t)
    if lineas:
        return lineas
    return list(FOOTER_FACTURA_VENTA_ELECTRONICA_LINEAS)


def _bloque_nota_configuracion(
    layout: EscposPrecuentaLayout, texto: str | None
) -> bytes:
    contenido = (texto or "").strip()
    if not contenido:
        return b""

    buf = bytearray()
    buf.extend(_feed(1))
    buf.extend(_lineas_envueltas(layout, contenido))
    return bytes(buf)


def _bloque_pie_pagina(layout: EscposPrecuentaLayout, context: dict[str, Any]) -> bytes:
    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(1))
    for linea in _lineas_pie_tirilla_escpos(context):
        buf.extend(_linea_centro(layout, linea))
    return bytes(buf)


FACTURA_COL_IVA = 5
FACTURA_COL_CANTUNI = 8
FACTURA_COL_PUNIT_MIN = 12


def _col_prod_factura(layout: EscposPrecuentaLayout) -> int:
    gap = max(1, layout.col_gap)
    gaps = 4 * gap
    col_punit = max(layout.col_punit, FACTURA_COL_PUNIT_MIN)
    fixed = FACTURA_COL_CANTUNI + col_punit + FACTURA_COL_IVA + gaps
    return max(8, layout.sep_width - fixed - 1)


def _fmt_fila_items_factura(  # pylint: disable=too-many-arguments,too-many-locals
    layout: EscposPrecuentaLayout,
    *,
    producto: str = "",
    cantuni: str = "",
    punit: str = "",
    iva: str = "",
) -> str:
    col_prod = _col_prod_factura(layout)
    col_punit = max(layout.col_punit, FACTURA_COL_PUNIT_MIN)
    gap = " " * max(layout.col_gap, 1)
    p = _trunc(producto, col_prod) if producto else ""
    cu = _trunc(cantuni, FACTURA_COL_CANTUNI) if cantuni else ""
    pu = _trunc(punit, col_punit) if punit else ""
    i = _trunc(iva, FACTURA_COL_IVA) if iva else ""
    return (
        f"{p:<{col_prod}}"
        f"{gap}{cu:<{FACTURA_COL_CANTUNI}}"
        f"{gap}{pu:>{col_punit}}"
        f"{gap}{i:>{FACTURA_COL_IVA}}"
    )


def _descripcion_item(item: dict[str, Any]) -> str:
    producto_obj = item.get("producto")
    if producto_obj is not None:
        desc = getattr(producto_obj, "descripcion", None)
        if desc:
            return str(desc).strip()
    return "-"


def _codigo_producto_item(item: dict[str, Any]) -> str:
    producto_obj = item.get("producto")
    if producto_obj is not None:
        codigo = getattr(producto_obj, "codigo", None)
        if codigo:
            return str(codigo).strip()
    return ""


def _unidad_medida_item(item: dict[str, Any]) -> str:
    desc = str(item.get("unidad_medida_dian_descripcion") or "").strip()
    if desc:
        return desc[:6] if len(desc) > 6 else desc
    codigo = str(item.get("unidad_medida_dian_codigo") or "").strip()
    return codigo


def _iva_item_fmt(item: dict[str, Any]) -> str:
    iva = item.get("impuesto_iva_porcentaje")
    inc = item.get("impuesto_inc_porcentaje")
    try:
        if iva is not None and Decimal(str(iva)) > 0:
            return f"{int(Decimal(str(iva)))}%"
    except Exception:  # pylint: disable=broad-exception-caught
        pass
    try:
        if inc is not None and Decimal(str(inc)) > 0:
            return f"{int(Decimal(str(inc)))}%"
    except Exception:  # pylint: disable=broad-exception-caught
        pass
    return "0%"


def _encabezado_items_factura(
    layout: EscposPrecuentaLayout, *, es_detalle_gasto: bool
) -> bytes:
    titulo_prod = "Gasto·Cod" if es_detalle_gasto else "Prod·Cod"
    return _linea_tabla_items(
        layout,
        _fmt_fila_items_factura(
            layout,
            producto=titulo_prod,
            cantuni="Cant·Uni",
            punit="V.Unit",
            iva="IVA",
        ),
    )


def _item_factura(layout: EscposPrecuentaLayout, item: dict[str, Any]) -> bytes:
    nombre = _descripcion_item(item)
    codigo = _codigo_producto_item(item)
    cant = str(item.get("cantidad_fmt") or item.get("cantidad") or "0")
    unidad = _unidad_medida_item(item)
    punit = _fmt_numero_escpos(
        item.get("precio_unitario_fmt") or item.get("precio_unitario") or "0"
    )
    iva = _iva_item_fmt(item)
    col_prod = _col_prod_factura(layout)

    buf = bytearray()
    if len(nombre) <= col_prod:
        buf.extend(
            _linea_tabla_items(
                layout,
                _fmt_fila_items_factura(
                    layout,
                    producto=nombre,
                    cantuni=cant,
                    punit=punit,
                    iva=iva,
                ),
            )
        )
    else:
        partes = textwrap.wrap(nombre, width=col_prod) or [nombre]
        for parte in partes[:-1]:
            buf.extend(
                _linea_tabla_items(
                    layout,
                    _fmt_fila_items_factura(layout, producto=parte),
                )
            )
        buf.extend(
            _linea_tabla_items(
                layout,
                _fmt_fila_items_factura(
                    layout,
                    producto=partes[-1],
                    cantuni=cant,
                    punit=punit,
                    iva=iva,
                ),
            )
        )
    det_cod = codigo or "—"
    det_uni = unidad or "—"
    buf.extend(
        _linea_tabla_items(
            layout,
            _fmt_fila_items_factura(
                layout,
                producto=det_cod,
                cantuni=det_uni,
            ),
        )
    )
    buf.extend(_feed(1))
    return bytes(buf)


def _bloque_impuestos_factura(
    layout: EscposPrecuentaLayout, impuestos: list[dict[str, Any]]
) -> bytes:
    filas = [
        (
            str(imp.get("nombre") or "—").upper(),
            str(imp.get("base_fmt") or "0"),
            str(imp.get("porcentaje_fmt") or "0"),
            str(imp.get("total_fmt") or "0"),
        )
        for imp in impuestos or []
        if float(imp.get("total") or 0) > 0
    ]
    if not filas:
        return b""

    buf = bytearray()
    buf.extend(_feed(1))
    buf.extend(_linea_centro(layout, "Impuestos: total por tarifa"))
    buf.extend(_encabezado_impuestos(layout))
    buf.extend(_linea_separador(layout))
    for fila in filas:
        buf.extend(_fila_impuesto(layout, *fila))
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(1))
    return bytes(buf)


def _bloque_impuestos_gasto(
    layout: EscposPrecuentaLayout, totales_fmt: dict[str, Any], documento: Any
) -> bytes:
    iva = float(getattr(documento, "tot_valor_iva", 0) or 0)
    inc = float(getattr(documento, "tot_valor_inc", 0) or 0)
    if iva <= 0 and inc <= 0:
        return b""

    buf = bytearray()
    buf.extend(_feed(1))
    buf.extend(_linea_centro(layout, "Impuestos"))
    if iva > 0:
        buf.extend(
            _linea_kv(
                layout,
                "IVA",
                f"$ {_fmt_numero_escpos(totales_fmt.get('tot_valor_iva') or '0')}",
            )
        )
    if inc > 0:
        buf.extend(
            _linea_kv(
                layout,
                "INC (impuesto al consumo)",
                f"$ {_fmt_numero_escpos(totales_fmt.get('tot_valor_inc') or '0')}",
            )
        )
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(1))
    return bytes(buf)


def _bloque_resolucion_texto(layout: EscposPrecuentaLayout, texto: str | None) -> bytes:
    if not (texto or "").strip():
        return b""

    buf = bytearray()
    buf.extend(_feed(1))
    buf.extend(_parrafo_escpos(layout, texto.strip()))
    return bytes(buf)


def _bloque_resolucion(
    layout: EscposPrecuentaLayout, resolucion: dict[str, Any] | None, prefijo: str
) -> bytes:
    texto = format_texto_resolucion_dian(resolucion, prefijo)
    return _bloque_resolucion_texto(layout, texto)


def _bloque_adquiriente(
    layout: EscposPrecuentaLayout,
    adquiriente: dict[str, Any],
    *,
    titulo: str = "Adquiriente",
) -> bytes:
    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_centro(layout, titulo, bold=True))
    buf.extend(
        _linea_kv(
            layout,
            "Razon social/nombre",
            str(adquiriente.get("razon_social") or "N/A"),
        )
    )
    buf.extend(
        _linea_kv(layout, "NIT/CC", str(adquiriente.get("identificacion") or "N/A"))
    )
    direccion = str(adquiriente.get("direccion") or "").strip()
    if direccion and direccion.upper() != "N/A":
        buf.extend(_lineas_envueltas(layout, f"Direccion: {direccion}"))
    telefono = str(adquiriente.get("telefono") or "").strip()
    if telefono and telefono.upper() != "N/A":
        buf.extend(_linea_kv(layout, "Tel", telefono))
    email = str(adquiriente.get("email") or "").strip()
    if email and email.upper() != "N/A":
        buf.extend(_linea_kv(layout, "Email", email))
    return bytes(buf)


def _bloque_totales_post_impuestos(
    layout: EscposPrecuentaLayout,
    context: dict[str, Any],
    totales_fmt: dict[str, Any],
    *,
    preceder_separador: bool = False,
) -> bytes:
    documento = context.get("documento")
    buf = bytearray()
    if preceder_separador:
        buf.extend(_linea_separador(layout))
        buf.extend(_feed(1))
    tot_desc = getattr(documento, "tot_descuento", None)
    if tot_desc is not None and float(tot_desc) > 0:
        base_desc = totales_fmt.get("base_descuento") or totales_fmt.get(
            "subtotal_bruto"
        )
        buf.extend(
            _linea_kv(
                layout,
                "Base Descuento",
                f"$ {_fmt_numero_escpos(base_desc or '0')}",
            )
        )
        buf.extend(
            _linea_kv(
                layout,
                "Descuento",
                f"$ {_fmt_numero_escpos(totales_fmt.get('tot_descuento') or '0')}",
            )
        )
    base = context.get("base_imponible_valor")
    if base is not None and float(base) > 0:
        iva_doc = getattr(documento, "tot_valor_iva", None)
        hay_desc = tot_desc is not None and float(tot_desc) > 0
        hay_iva = iva_doc is not None and float(iva_doc) > 0
        if hay_desc and hay_iva:
            etiqueta_base = "Base IVA"
        else:
            etiqueta_base = "Valor Base"
        buf.extend(
            _linea_kv(
                layout,
                etiqueta_base,
                f"$ {_fmt_numero_escpos(totales_fmt.get('base_imponible') or '0')}",
            )
        )
    iva_doc = getattr(documento, "tot_valor_iva", None)
    if iva_doc is not None and float(iva_doc) > 0:
        buf.extend(
            _linea_kv(
                layout,
                "Valor IVA",
                f"$ {_fmt_numero_escpos(totales_fmt.get('tot_valor_iva') or '0')}",
            )
        )
    inc_doc = getattr(documento, "tot_valor_inc", None)
    if inc_doc is not None and float(inc_doc) > 0:
        buf.extend(
            _linea_kv(
                layout,
                "INC",
                f"$ {_fmt_numero_escpos(totales_fmt.get('tot_valor_inc') or '0')}",
            )
        )
    return bytes(buf)


def _bloque_caja_totales_tirilla(  # pylint: disable=too-many-arguments
    layout: EscposPrecuentaLayout,
    context: dict[str, Any],
    *,
    impuestos: list[dict[str, Any]],
    totales_fmt: dict[str, Any],
    propina_tirilla: dict[str, Any],
    bolsas_tirilla: dict[str, Any] | None,
    es_detalle_gasto: bool,
    etiqueta_total_sin_propina: str = "Total",
    etiqueta_total_con_propina: str = "Total",
) -> bytes:
    """
    Caja de totales tirilla POS (como totals-box + tax-divider del PDF).
    """
    documento = context.get("documento")
    buf = bytearray()
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(1))

    hubo_tabla_impuestos = False
    if impuestos:
        buf.extend(_bloque_impuestos_factura(layout, impuestos))
        hubo_tabla_impuestos = True
    elif es_detalle_gasto:
        bloque_gasto = _bloque_impuestos_gasto(layout, totales_fmt, documento)
        if bloque_gasto:
            buf.extend(bloque_gasto)
            hubo_tabla_impuestos = True

    buf.extend(
        _bloque_totales_post_impuestos(
            layout,
            context,
            totales_fmt,
            preceder_separador=not hubo_tabla_impuestos,
        )
    )
    buf.extend(_bloque_retenciones(layout, context.get("retenciones") or []))
    buf.extend(
        _bloque_totales_factura(
            layout,
            totales_fmt,
            propina_tirilla,
            bolsas_tirilla,
            context.get("domicilio_tirilla"),
            context.get("flete_tirilla"),
            etiqueta_total_sin_propina=etiqueta_total_sin_propina,
            etiqueta_total_con_propina=etiqueta_total_con_propina,
        )
    )
    buf.extend(_linea_separador(layout))
    return bytes(buf)


def _bloque_retenciones(
    layout: EscposPrecuentaLayout, retenciones: list[dict[str, Any]]
) -> bytes:
    filas = [r for r in retenciones or [] if float(r.get("total") or 0) > 0]
    if not filas:
        return b""

    buf = bytearray()
    buf.extend(_feed(1))
    buf.extend(_linea_centro(layout, "Retenciones"))
    buf.extend(_encabezado_impuestos(layout))
    buf.extend(_linea_separador(layout))
    for ret in filas:
        buf.extend(
            _fila_impuesto(
                layout,
                str(ret.get("nombre") or "—"),
                str(ret.get("base_fmt") or "0"),
                str(ret.get("porcentaje_fmt") or "0"),
                str(ret.get("total_fmt") or "0"),
            )
        )
    return bytes(buf)


def _bloque_totales_factura(  # pylint: disable=too-many-arguments,too-many-locals
    layout: EscposPrecuentaLayout,
    totales_fmt: dict[str, Any],
    propina_tirilla: dict[str, Any],
    bolsas_tirilla: dict[str, Any] | None = None,
    domicilio_tirilla: dict[str, Any] | None = None,
    flete_tirilla: dict[str, Any] | None = None,
    *,
    etiqueta_total_sin_propina: str = "Total",
    etiqueta_total_con_propina: str = "Total",
) -> bytes:
    buf = bytearray()
    bolsas = bolsas_tirilla or {}
    domicilio = domicilio_tirilla or {}
    flete = flete_tirilla or {}

    if propina_tirilla.get("activo"):
        total_doc = (
            propina_tirilla.get("subtotal_documento_fmt")
            or totales_fmt.get("tot_gran_total")
            or "0"
        )
        buf.extend(
            _linea_kv(
                layout,
                "Total documento",
                f"$ {_fmt_numero_escpos(total_doc)}",
            )
        )
        buf.extend(
            _linea_kv(
                layout,
                "Propina",
                f"$ {_fmt_numero_escpos(propina_tirilla.get('valor_fmt') or '0')}",
            )
        )
        total_pagar = _fmt_numero_escpos(
            propina_tirilla.get("total_con_propina_fmt") or "0"
        )
        etiqueta_total_final = etiqueta_total_con_propina
    else:
        total_pagar = _fmt_numero_escpos(totales_fmt.get("tot_gran_total") or "0")
        etiqueta_total_final = etiqueta_total_sin_propina

    if bolsas.get("activo"):
        etiqueta = str(bolsas.get("etiqueta") or "Bolsas und").rstrip(":")
        buf.extend(
            _linea_kv(
                layout,
                etiqueta,
                f"$ {_fmt_numero_escpos(bolsas.get('valor_fmt') or '0')}",
            )
        )

    if domicilio.get("activo") and domicilio.get("monto_fmt"):
        etiqueta_dom = str(domicilio.get("etiqueta") or "Domicilio").rstrip(":")
        buf.extend(
            _linea_kv(
                layout,
                etiqueta_dom,
                f"$ {_fmt_numero_escpos(domicilio.get('monto_fmt') or '0')}",
            )
        )

    if flete.get("activo"):
        etiqueta_flete = str(flete.get("etiqueta") or "Flete").rstrip(":")
        buf.extend(
            _linea_kv(
                layout,
                etiqueta_flete,
                f"$ {_fmt_numero_escpos(flete.get('valor_fmt') or '0')}",
            )
        )

    buf.extend(_feed(1))
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(1))
    buf.extend(_linea_centro(layout, etiqueta_total_final, bold=True))
    buf.extend(_linea_centro(layout, f"$ {total_pagar}", bold=True))
    buf.extend(_linea_doble(layout))
    return bytes(buf)


def _bloque_domicilio_datos(
    layout: EscposPrecuentaLayout, domicilio_tirilla: dict[str, Any] | None
) -> bytes:
    dom = domicilio_tirilla or {}
    if not dom.get("activo") or not dom.get("tiene_datos"):
        return b""

    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    buf.extend(_linea_centro(layout, "Domicilio", bold=True))
    if dom.get("nombre"):
        buf.extend(_linea_kv(layout, "Nombre", str(dom["nombre"])))
    if dom.get("telefono"):
        buf.extend(_linea_kv(layout, "Tel", str(dom["telefono"])))
    if dom.get("direccion"):
        buf.extend(_lineas_envueltas(layout, f"Direccion: {dom['direccion']}"))
    if dom.get("domiciliario"):
        buf.extend(_linea_kv(layout, "Domiciliario", str(dom["domiciliario"])))
    if dom.get("observacion"):
        buf.extend(_lineas_envueltas(layout, f"Obs: {dom['observacion']}"))
    return bytes(buf)


def _bloque_formas_y_medios_pago(layout: EscposPrecuentaLayout, context: dict) -> bytes:
    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))

    formas = context.get("formas_de_pago_impresion") or []
    if formas:
        for forma in formas:
            buf.extend(_linea_kv(layout, "Forma de pago", str(forma)))
    else:
        texto = str(context.get("forma_de_pago_texto") or "Contado")
        buf.extend(_linea_kv(layout, "Forma de pago", texto))

    medios = context.get("medios_pago") or []
    if medios:
        for medio in medios:
            etiqueta = str(
                medio.get("medio_pago_impresion")
                or medio.get("etiqueta_resumen")
                or medio.get("medio")
                or medio.get("metodo")
                or "—"
            ).strip()
            buf.extend(_linea_kv(layout, "Medio de pago", etiqueta))
    else:
        buf.extend(_linea_kv(layout, "Medio de pago", "—"))
    return bytes(buf)


def _bloque_documento_referenciado(
    layout: EscposPrecuentaLayout, documento_referenciado: dict[str, Any] | None
) -> bytes:
    ref = documento_referenciado or {}
    if not ref.get("activo"):
        return b""

    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    buf.extend(_linea_centro(layout, "Documento referenciado", bold=True))
    if ref.get("sin_referencia"):
        buf.extend(_linea_contenido(layout, "Sin Documento Referenciado"))
    else:
        buf.extend(_linea_kv(layout, "Numero", str(ref.get("numero") or "")))
        codigo = ref.get("codigo")
        if codigo:
            etiqueta = str(ref.get("codigo_etiqueta") or "Codigo")
            buf.extend(_lineas_envueltas(layout, f"{etiqueta}: {codigo}"))
        fecha = ref.get("fecha")
        if fecha:
            buf.extend(_linea_kv(layout, "Fecha", str(fecha)))
    return bytes(buf)


def _bloque_cufe_qr(
    layout: EscposPrecuentaLayout,
    *,
    cufe: str,
    qr_base64: str | None,
    es_electronico: bool,
    etiqueta_codigo: str,
) -> bytes:
    if not es_electronico:
        return b""

    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    etiqueta = (etiqueta_codigo or "CUFE").strip()
    for parte in textwrap.wrap(f"{etiqueta}: {(cufe or '-').strip()}", layout.width):
        buf.extend(_linea_contenido(layout, parte))

    if qr_base64:
        qr_side = escpos_qr_max_px()
        qr_raster = escpos_raster_from_base64(
            qr_base64,
            mime_type="image/png",
            max_width_px=qr_side,
            max_height_px=qr_side,
            allow_upscale=True,
        )
        if qr_raster:
            buf.extend(_feed(1))
            buf.extend(qr_raster)
    return bytes(buf)


def _bloque_empresa_encabezado(
    layout: EscposPrecuentaLayout,
    empresa: dict[str, Any],
    es_factura_venta: bool,
    *,
    es_documento_electronico: bool,
) -> bytes:
    buf = bytearray()
    buf.extend(
        _linea_centro(layout, str(empresa.get("razon_social") or "Oceanic"), bold=True)
    )
    nit_lbl = empresa.get("nit_etiqueta") or "NIT"
    buf.extend(
        _linea_centro(layout, f"{nit_lbl}: {empresa.get('nit') or 'N/A'}", bold=True)
    )
    if es_factura_venta:
        if empresa.get("telefono"):
            buf.extend(_linea_kv(layout, "Telefono", str(empresa["telefono"])))
        if empresa.get("email"):
            buf.extend(_linea_kv(layout, "Email", str(empresa["email"])))
        if empresa.get("direccion"):
            buf.extend(_lineas_envueltas(layout, f"Direccion: {empresa['direccion']}"))
    if es_documento_electronico and empresa.get("responsabilidad"):
        buf.extend(
            _linea_kv(layout, "Responsabilidad", str(empresa["responsabilidad"]))
        )
    return bytes(buf)


def build_escpos_factura_bytes(  # pylint: disable=too-many-locals,too-many-statements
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
    bolsas_tirilla = context.get("bolsas_tirilla") or {}
    resolucion = context.get("resolucion")
    es_detalle_gasto = bool(context.get("es_detalle_gasto"))

    titulo_doc = (
        context.get("titulo_documento_impresion") or "Factura de Venta"
    ).strip()
    numero_documento_impresion = (
        context.get("numero_documento_impresion") or ""
    ).strip()
    prefijo = getattr(documento, "prefijo", "") or ""
    numero = getattr(documento, "numero_documento", "") or ""
    fecha_doc = getattr(documento, "fecha", None)
    fecha_emision = fecha_doc.strftime("%d/%m/%Y") if fecha_doc else "-"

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
        _bloque_empresa_encabezado(
            layout,
            empresa,
            bool(context.get("es_factura_venta_impresion")),
            es_documento_electronico=bool(context.get("es_documento_electronico")),
        )
    )
    buf.extend(_linea_centro(layout, titulo_doc, bold=True))
    buf.extend(_linea_separador(layout))

    documento_label = numero_documento_impresion or f"{prefijo}-{numero}"
    buf.extend(_linea_kv(layout, "Documento", documento_label))
    buf.extend(_linea_kv(layout, "Fecha emision", fecha_emision))
    if context.get("es_documento_electronico") and context.get(
        "fecha_validacion_impresion"
    ):
        buf.extend(
            _linea_kv(
                layout,
                "Fecha validacion",
                str(context.get("fecha_validacion_impresion")),
            )
        )
    almacen = (context.get("almacen_descripcion") or "").strip() or "-"
    buf.extend(_linea_kv(layout, "Almacen", almacen))

    if context.get("es_documento_electronico") and context.get(
        "mostrar_resolucion_dian"
    ):
        texto_res = context.get("resolucion_dian_texto")
        if texto_res:
            buf.extend(_bloque_resolucion_texto(layout, str(texto_res)))
        else:
            prefijo_res = (
                (resolucion or {}).get("prefijo")
                if isinstance(resolucion, dict)
                else ""
            ) or prefijo
            buf.extend(_bloque_resolucion(layout, resolucion, prefijo_res))

    buf.extend(
        _bloque_nota_configuracion(layout, context.get("nota_usuario_encabezado"))
    )

    titulo_adq = (
        "Vendedor"
        if (
            context.get("es_documento_soporte")
            or context.get("es_nota_ajuste_doc_soporte")
        )
        else "Adquiriente"
    )
    buf.extend(_bloque_adquiriente(layout, adquiriente, titulo=titulo_adq))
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
                bolsas_tirilla=bolsas_tirilla,
                es_detalle_gasto=es_detalle_gasto,
            )
        )
    else:
        buf.extend(_linea_centro(layout, "No hay productos"))

    buf.extend(_bloque_domicilio_datos(layout, context.get("domicilio_tirilla")))
    buf.extend(_bloque_formas_y_medios_pago(layout, context))
    buf.extend(_bloque_nota_configuracion(layout, context.get("nota_usuario_pie")))
    buf.extend(
        _bloque_documento_referenciado(layout, context.get("documento_referenciado"))
    )
    buf.extend(
        _bloque_cufe_qr(
            layout,
            cufe=str(context.get("cufe") or "-"),
            qr_base64=context.get("qr_base64"),
            es_electronico=bool(context.get("es_documento_electronico")),
            etiqueta_codigo=str(context.get("etiqueta_codigo_unico") or "CUFE"),
        )
    )

    buf.extend(_bloque_pie_pagina(layout, context))
    buf.extend(_feed(BOTTOM_FEED_LINES))
    buf.extend(_escpos_restaurar_estilo())
    buf.extend(gs + b"V\x00")
    return bytes(buf)
