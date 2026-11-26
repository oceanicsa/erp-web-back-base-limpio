"""
Ticket ESC/POS para precuenta POS (misma estructura visual que precuenta_pos_80mm.html).
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass
from typing import Any

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.pos.services.escpos_comanda import _escpos_text_line
from ewoa.pos.services.escpos_image import escpos_raster_from_base64
from ewoa.pos.utils.propina_precuenta import texto_ley_propina_voluntaria
from ewoa.utils.formatters import formato_colombiano

MAX_MONEDA_CHARS = 11  # 10.000.000

BOTTOM_FEED_LINES = 8
SECTION_GAP_LINES = 1
ITEM_GAP_LINES = 1
FONT_A_MM_POR_CHAR = 1.88
FONT_B_MM_POR_CHAR = 1.55
SEP_MM_POR_CHAR = 1.72
SEP_EXTRA_CHARS = 2

FOOTER_OCEANIC = (
    "Software desarrollado por: OCEANICSA",
    "Nit: 901.057.473",
    "https://oceanicsa.com/",
)


def _ancho_linea_escpos() -> int:
    """
    Caracteres por línea (Font A normal, ancho conservador para no desbordar).
    """
    ancho_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
    chars = int(ancho_util_mm / FONT_A_MM_POR_CHAR)
    return max(28, min(chars, 40))


def _ancho_separador_escpos() -> int:
    """
    Caracteres para líneas ``-----`` / ``=====`` (ancho casi completo del rollo).
    """
    ancho_rollo_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
    chars = int(ancho_rollo_mm / SEP_MM_POR_CHAR) + SEP_EXTRA_CHARS
    return max(32, min(chars, 46))


def _escpos_iniciar_estilo() -> bytes:
    """
    Font A tamaño normal: intermedio entre Font B condensada y altura doble.
    """
    esc = b"\x1b"
    gs = b"\x1d"
    return esc + b"@" + esc + b"M\x00" + gs + b"!\x00"


def _escpos_iniciar_estilo_tirilla() -> bytes:
    """
    Font B (más compacta) para factura/comprobante tirilla en térmica.
    """
    esc = b"\x1b"
    gs = b"\x1d"
    return esc + b"@" + esc + b"M\x01" + gs + b"!\x00"


def _ancho_linea_escpos_tirilla() -> int:
    """
    Caracteres por línea con Font B en tirilla.
    """
    ancho_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
    chars = int(ancho_util_mm / FONT_B_MM_POR_CHAR)
    return max(32, min(chars, 48))


def _escpos_restaurar_estilo() -> bytes:
    gs = b"\x1d"
    return gs + b"!\x00"


@dataclass(frozen=True)
class EscposPrecuentaLayout:
    width: int
    sep_width: int
    col_cant: int
    col_punit: int
    col_total: int
    col_imp_name: int
    col_imp_base: int
    col_imp_pct: int
    col_imp_total: int
    col_gap: int = 1
    col_imp_gap: int = 1

    @property
    def col_prod(self) -> int:
        usable = (
            self.sep_width
            - 3 * self.col_gap
            - self.col_cant
            - self.col_punit
            - self.col_total
        )
        return max(usable, 10)

    @classmethod
    def resolve(cls, width: int | None = None) -> EscposPrecuentaLayout:
        w = width if width is not None else _ancho_linea_escpos()
        sep = _ancho_separador_escpos()
        if width is not None:
            sep = max(sep, w)

        col_gap = 1
        usable = sep - 3 * col_gap
        col_cant = max(5, int(usable * 0.10))
        col_punit = max(MAX_MONEDA_CHARS, int(usable * 0.17))
        col_total = max(MAX_MONEDA_CHARS, int(usable * 0.17))
        col_prod = usable - col_cant - col_punit - col_total
        if col_prod < 10:
            deficit = 10 - col_prod
            col_cant = max(4, col_cant - deficit // 2)
            col_prod = usable - col_cant - col_punit - col_total

        col_imp_gap = 1
        col_imp_name = 4
        col_imp_pct = 5
        col_imp_total = max(MAX_MONEDA_CHARS, int(sep * 0.22))
        col_imp_base = (
            sep - 3 * col_imp_gap - col_imp_name - col_imp_pct - col_imp_total
        )
        if col_imp_base < 8:
            col_imp_total = max(9, col_imp_total - 1)
            col_imp_base = (
                sep - 3 * col_imp_gap - col_imp_name - col_imp_pct - col_imp_total
            )

        return cls(
            width=w,
            sep_width=sep,
            col_cant=col_cant,
            col_punit=col_punit,
            col_total=col_total,
            col_imp_name=col_imp_name,
            col_imp_base=col_imp_base,
            col_imp_pct=col_imp_pct,
            col_imp_total=col_imp_total,
            col_gap=col_gap,
            col_imp_gap=col_imp_gap,
        )


def _fmt_numero_escpos(value: Any) -> str:
    """
    Formato colombiano sin decimales ,00; cabe hasta 10.000.000.
    """
    if value is None or value == "":
        return "0"
    s = str(value).strip()
    if s.endswith(",00"):
        return s[:-3]
    if "," in s:
        return s
    return formato_colombiano(value, decimales=0)


def _trunc(text: str, max_len: int) -> str:
    text = (text or "").strip()
    if len(text) <= max_len:
        return text
    if max_len <= 1:
        return text[:max_len]
    return text[: max_len - 1] + "."


def _feed(lineas: int = 1) -> bytes:
    buf = bytearray()
    for _ in range(max(lineas, 0)):
        buf.extend(_escpos_text_line(""))
    return bytes(buf)


def _linea_separador(layout: EscposPrecuentaLayout, char: str = "-") -> bytes:
    return _escpos_text_line(char * layout.sep_width)


def _linea_doble(layout: EscposPrecuentaLayout) -> bytes:
    return _linea_separador(layout, "=")


def _linea_centro(
    layout: EscposPrecuentaLayout, texto: str, *, bold: bool = False
) -> bytes:
    esc = b"\x1b"
    buf = bytearray()
    buf.extend(esc + b"a\x01")
    if bold:
        buf.extend(esc + b"E\x01")
    partes = textwrap.wrap((texto or "").strip() or "-", width=layout.width) or ["-"]
    for parte in partes:
        buf.extend(_escpos_text_line(parte))
    if bold:
        buf.extend(esc + b"E\x00")
    buf.extend(esc + b"a\x00")
    return bytes(buf)


def _linea_contenido(layout: EscposPrecuentaLayout, texto: str) -> bytes:
    buf = bytearray()
    partes = textwrap.wrap((texto or "").strip() or "-", width=layout.width) or ["-"]
    for parte in partes:
        buf.extend(_escpos_text_line(parte))
    return bytes(buf)


def _parrafo_escpos(layout: EscposPrecuentaLayout, texto: str) -> bytes:
    """
    Párrafo continuo con saltos solo entre palabras (no corta a mitad de frase).
    """
    buf = bytearray()
    partes = textwrap.wrap(
        (texto or "").strip() or "-",
        width=layout.width,
        break_long_words=False,
        break_on_hyphens=False,
    ) or ["-"]
    for parte in partes:
        buf.extend(_escpos_text_line(parte))
    return bytes(buf)


def _linea_caja_titulo(layout: EscposPrecuentaLayout, titulo: str) -> bytes:
    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    buf.extend(_linea_centro(layout, titulo, bold=True))
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(SECTION_GAP_LINES))
    return bytes(buf)


def _linea_kv(
    layout: EscposPrecuentaLayout,
    etiqueta: str,
    valor: str,
    *,
    line_width: int | None = None,
) -> bytes:
    """
    Etiqueta a la izquierda, valor alineado al final de la línea (ancho del separador).
    """
    line_w = line_width or layout.sep_width
    etq = f"{(etiqueta or '').strip()}:"
    val = (valor or "").strip() or "-"
    buf = bytearray()

    if len(etq) + len(val) + 1 <= line_w:
        espacio = line_w - len(etq) - len(val)
        buf.extend(_escpos_text_line(f"{etq}{' ' * max(1, espacio)}{val}"))
        return bytes(buf)

    espacio_valor = line_w - len(etq)
    if espacio_valor >= 8 and len(val) <= espacio_valor:
        espacio = line_w - len(etq) - len(val)
        buf.extend(_escpos_text_line(f"{etq}{' ' * max(1, espacio)}{val}"))
        return bytes(buf)

    buf.extend(_escpos_text_line(etq))
    for parte in textwrap.wrap(val, width=line_w) or [val]:
        buf.extend(_escpos_text_line(f"{parte:>{line_w}}"))
    return bytes(buf)


def _lineas_envueltas(
    layout: EscposPrecuentaLayout, texto: str, *, center: bool = False
) -> bytes:
    buf = bytearray()
    partes = textwrap.wrap((texto or "").strip() or "-", width=layout.width) or ["-"]
    for parte in partes:
        if center:
            buf.extend(_linea_centro(layout, parte))
        else:
            buf.extend(_linea_contenido(layout, parte))
    return bytes(buf)


def _bloque_cliente(layout: EscposPrecuentaLayout, cliente: dict[str, Any]) -> bytes:
    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(1))
    buf.extend(_linea_kv(layout, "Cliente", str(cliente.get("nombre") or "-")))
    buf.extend(_linea_kv(layout, "Nit o CC", str(cliente.get("nit") or "-")))
    buf.extend(_feed(1))
    return bytes(buf)


def _fmt_fila_impuesto(
    layout: EscposPrecuentaLayout,
    *,
    nombre: str = "",
    base: str = "",
    pct: str = "",
    total: str = "",
    valores_numericos: bool = True,
) -> str:
    n = _trunc(nombre, layout.col_imp_name) if nombre else ""
    if valores_numericos:
        b = _trunc(_fmt_numero_escpos(base), layout.col_imp_base) if base else ""
        p = _trunc(pct, layout.col_imp_pct) if pct else ""
        t = _trunc(_fmt_numero_escpos(total), layout.col_imp_total) if total else ""
    else:
        b = _trunc(base, layout.col_imp_base) if base else ""
        p = _trunc(pct, layout.col_imp_pct) if pct else ""
        t = _trunc(total, layout.col_imp_total) if total else ""
    gap = " " * layout.col_imp_gap
    return (
        f"{n:<{layout.col_imp_name}}"
        f"{gap}{b:>{layout.col_imp_base}}"
        f"{gap}{p:>{layout.col_imp_pct}}"
        f"{gap}{t:>{layout.col_imp_total}}"
    )


def _encabezado_impuestos(layout: EscposPrecuentaLayout) -> bytes:
    return _linea_tabla_items(
        layout,
        _fmt_fila_impuesto(
            layout,
            nombre="Imp.",
            base="Base",
            pct="%",
            total="Total",
            valores_numericos=False,
        ),
    )


def _fila_impuesto(
    layout: EscposPrecuentaLayout,
    nombre: str,
    base: str,
    pct: str,
    total: str,
) -> bytes:
    return _linea_tabla_items(
        layout,
        _fmt_fila_impuesto(
            layout,
            nombre=nombre,
            base=base,
            pct=pct,
            total=total,
        ),
    )


def _bloque_impuestos(
    layout: EscposPrecuentaLayout, impuestos: dict[str, Any]
) -> bytes:
    filas: list[tuple[str, str, str, str]] = []

    for fila in impuestos.get("iva_por_tarifa") or []:
        filas.append(
            (
                "iva",
                str(fila.get("base_fmt") or "0"),
                str(fila.get("porcentaje_fmt") or "0"),
                str(fila.get("valor_fmt") or "0"),
            )
        )
    iva = impuestos.get("iva") or {}
    if not impuestos.get("iva_por_tarifa") and float(iva.get("valor") or 0) > 0:
        filas.append(
            (
                "iva",
                str(iva.get("base_fmt") or "0"),
                str(iva.get("porcentaje_fmt") or "0"),
                str(iva.get("valor_fmt") or "0"),
            )
        )

    for fila in impuestos.get("inc_por_tarifa") or []:
        filas.append(
            (
                "inc",
                str(fila.get("base_fmt") or "0"),
                str(fila.get("porcentaje_fmt") or "0"),
                str(fila.get("valor_fmt") or "0"),
            )
        )
    inc = impuestos.get("inc") or {}
    if not impuestos.get("inc_por_tarifa") and float(inc.get("valor") or 0) > 0:
        filas.append(
            (
                "inc",
                str(inc.get("base_fmt") or "0"),
                str(inc.get("porcentaje_fmt") or "0"),
                str(inc.get("valor_fmt") or "0"),
            )
        )

    if float((impuestos.get("ibua") or {}).get("valor") or 0) > 0:
        ibua = impuestos.get("ibua") or {}
        filas.append(
            (
                "ibua",
                "-",
                str(ibua.get("tarifa") or "0"),
                str(ibua.get("valor") or "0"),
            )
        )
    if float((impuestos.get("icui") or {}).get("valor") or 0) > 0:
        icui = impuestos.get("icui") or {}
        filas.append(
            (
                "icui",
                "-",
                str(icui.get("tarifa") or "0"),
                str(icui.get("valor") or "0"),
            )
        )

    if not filas:
        return b""

    buf = bytearray()
    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    buf.extend(_linea_centro(layout, "Impuestos: total por tarifa"))
    buf.extend(_encabezado_impuestos(layout))
    buf.extend(_linea_separador(layout))
    for fila in filas:
        buf.extend(_fila_impuesto(layout, *fila))
    return bytes(buf)


def _linea_tabla_items(layout: EscposPrecuentaLayout, linea: str) -> bytes:
    return _escpos_text_line(linea[: layout.sep_width])


def _fmt_fila_items(
    layout: EscposPrecuentaLayout,
    *,
    producto: str = "",
    cant: str = "",
    punit: str = "",
    total: str = "",
) -> str:
    p = producto if producto else ""
    if len(p) > layout.col_prod:
        p = _trunc(p, layout.col_prod)
    c = _trunc(cant, layout.col_cant) if cant else ""
    u = _trunc(punit, layout.col_punit) if punit else ""
    t = _trunc(total, layout.col_total) if total else ""
    gap = " " * layout.col_gap
    return (
        f"{p:<{layout.col_prod}}"
        f"{gap}{c:>{layout.col_cant}}"
        f"{gap}{u:>{layout.col_punit}}"
        f"{gap}{t:>{layout.col_total}}"
    )


def _encabezado_items(layout: EscposPrecuentaLayout) -> bytes:
    return _linea_tabla_items(
        layout,
        _fmt_fila_items(
            layout,
            producto="Descripcion",
            cant="Cant.",
            punit="P.unit",
            total="Total",
        ),
    )


def _item_producto(layout: EscposPrecuentaLayout, item: dict[str, Any]) -> bytes:
    producto = str(item.get("descripcion") or "-").strip() or "-"
    cant = _fmt_numero_escpos(item.get("cantidad_fmt") or item.get("cantidad") or "0")
    punit = _fmt_numero_escpos(
        item.get("precio_unitario_fmt") or item.get("precio_unitario") or "0"
    )
    total = _fmt_numero_escpos(item.get("total_fmt") or item.get("total") or "0")

    buf = bytearray()
    if len(producto) <= layout.col_prod:
        buf.extend(
            _linea_tabla_items(
                layout,
                _fmt_fila_items(
                    layout,
                    producto=producto,
                    cant=cant,
                    punit=punit,
                    total=total,
                ),
            )
        )
    else:
        partes = textwrap.wrap(producto, width=layout.sep_width) or [producto]
        if len(partes) == 1:
            partes = textwrap.wrap(producto, width=layout.col_prod) or [producto]
        for parte in partes[:-1]:
            buf.extend(_linea_tabla_items(layout, parte[: layout.sep_width]))
        buf.extend(
            _linea_tabla_items(
                layout,
                _fmt_fila_items(
                    layout,
                    producto=partes[-1],
                    cant=cant,
                    punit=punit,
                    total=total,
                ),
            )
        )
    desc_pct = float(item.get("descuento_porcentaje") or 0)
    desc_val = float(item.get("descuento_valor") or 0)
    if desc_pct > 0 or desc_val > 0:
        desc_fmt = _fmt_numero_escpos(item.get("descuento_valor_fmt") or desc_val)
        buf.extend(_linea_centro(layout, f"Desc {desc_pct}% -{desc_fmt}"))
    obs = str(item.get("observaciones") or "").strip()
    if obs:
        buf.extend(_linea_centro(layout, f"Obs: {obs}"))
    buf.extend(_feed(ITEM_GAP_LINES))
    return bytes(buf)


def _bloque_totales(layout: EscposPrecuentaLayout, totales: dict[str, Any]) -> bytes:
    buf = bytearray()
    descuento = float(totales.get("descuento") or 0)
    propina_pct = float(totales.get("propina_porcentaje") or 0)

    buf.extend(_feed(SECTION_GAP_LINES))

    if descuento > 0:
        buf.extend(
            _linea_kv(
                layout,
                "Subtotal",
                f"$ {_fmt_numero_escpos(totales.get('total_documento_fmt') or '0')}",
            )
        )
        buf.extend(
            _linea_kv(
                layout,
                "Descuento",
                f"$ {_fmt_numero_escpos(totales.get('descuento_fmt') or '0')}",
            )
        )

    if propina_pct > 0 or float(totales.get("propina_valor") or 0) > 0:
        buf.extend(
            _linea_kv(
                layout,
                "Total documento",
                f"$ {_fmt_numero_escpos(totales.get('total_documento_fmt') or '0')}",
            )
        )
        if totales.get("propina_sugerida", True) and propina_pct > 0:
            etiqueta_propina = f"Propina {totales.get('propina_porcentaje')}%"
        else:
            etiqueta_propina = "Propina"
        buf.extend(
            _linea_kv(
                layout,
                etiqueta_propina,
                f"$ {_fmt_numero_escpos(totales.get('propina_valor_fmt') or '0')}",
            )
        )
        total_pagar = _fmt_numero_escpos(totales.get("total_inc_propina_fmt") or "0")
    else:
        total_pagar = _fmt_numero_escpos(totales.get("total_documento_fmt") or "0")

    buf.extend(_feed(1))
    buf.extend(_linea_doble(layout))
    buf.extend(_linea_centro(layout, "Total a pagar", bold=True))
    buf.extend(_linea_centro(layout, f"$ {total_pagar}", bold=True))
    buf.extend(_linea_doble(layout))
    if (
        totales.get("propina_sugerida", True)
        and propina_pct > 0
        and float(totales.get("propina_valor") or 0) > 0
    ):
        buf.extend(_feed(1))
        buf.extend(
            _parrafo_escpos(layout, texto_ley_propina_voluntaria(int(propina_pct)))
        )
    return bytes(buf)


def _resolver_cliente(payload: dict[str, Any]) -> dict[str, str]:
    cliente = payload.get("cliente") or {}
    if cliente:
        return {
            "nombre": str(cliente.get("nombre") or "-"),
            "nit": str(cliente.get("nit") or "-"),
        }
    footer = str(payload.get("footer") or "").strip()
    if footer:
        return {"nombre": footer, "nit": "-"}
    return {"nombre": "-", "nit": "-"}


def build_escpos_precuenta_bytes(
    payload: dict[str, Any],
    *,
    width: int | None = None,
) -> bytes:
    layout = EscposPrecuentaLayout.resolve(width)
    cab = payload.get("cabecera") or {}
    items = payload.get("items") or []
    impuestos = payload.get("impuestos") or {}
    totales = payload.get("totales") or {}
    resumen = payload.get("resumen_items") or {}
    cliente = _resolver_cliente(payload)

    gs = b"\x1d"
    buf = bytearray()
    buf.extend(_escpos_iniciar_estilo())
    buf.extend(_feed(1))

    logo_raster = escpos_raster_from_base64(
        str(payload.get("logo_base64") or ""),
        mime_type=str(payload.get("logo_mime_type") or "image/png"),
    )
    if logo_raster:
        buf.extend(logo_raster)
        buf.extend(_feed(1))

    buf.extend(_linea_centro(layout, str(cab.get("empresa") or "Oceanic"), bold=True))
    nit_lbl = cab.get("nit_etiqueta") or "NIT"
    buf.extend(_linea_centro(layout, f"{nit_lbl}: {cab.get('nit') or '-'}", bold=True))
    buf.extend(_linea_caja_titulo(layout, "Precuenta"))

    buf.extend(_linea_kv(layout, "Almacen", str(cab.get("almacen") or "-")))
    buf.extend(_linea_kv(layout, "Vendedor", str(cab.get("vendedor") or "-")))
    buf.extend(_linea_kv(layout, "Mesa", str(cab.get("mesa") or "-")))
    doc_ref = (
        f"{cab.get('tipo_documento') or ''} "
        f"{cab.get('prefijo') or ''}-{cab.get('numero') or ''}"
    ).strip()
    buf.extend(_linea_kv(layout, "Documento", doc_ref))
    buf.extend(
        _linea_kv(
            layout,
            "Fecha",
            f"{cab.get('fecha') or ''} {cab.get('hora') or ''}".strip(),
        )
    )

    if cab.get("anulado"):
        buf.extend(_feed(1))
        buf.extend(_linea_centro(layout, "*****  Anulado  *****", bold=True))

    buf.extend(_bloque_cliente(layout, cliente))
    buf.extend(_linea_separador(layout))

    if items:
        buf.extend(_feed(1))
        buf.extend(_encabezado_items(layout))
        buf.extend(_linea_separador(layout))
        for item in items:
            buf.extend(_item_producto(layout, item))
        buf.extend(_linea_separador(layout))
        buf.extend(_feed(1))
        buf.extend(
            _linea_contenido(
                layout,
                f"Cantidad de items: {resumen.get('cantidad_items') or len(items)}",
            )
        )
        buf.extend(
            _linea_contenido(layout, "Total unidades: ver detalle de cantidades")
        )
        buf.extend(_bloque_impuestos(layout, impuestos))
        buf.extend(_bloque_totales(layout, totales))
    else:
        buf.extend(_linea_centro(layout, "No hay productos"))
        buf.extend(_linea_kv(layout, "Total gravado", "$ 0"))
        buf.extend(_feed(1))
        buf.extend(_linea_doble(layout))
        buf.extend(_linea_centro(layout, "Total a pagar", bold=True))
        buf.extend(_linea_centro(layout, "$ 0", bold=True))
        buf.extend(_linea_doble(layout))

    buf.extend(_feed(SECTION_GAP_LINES))
    buf.extend(_linea_separador(layout))
    buf.extend(_feed(1))
    for linea in FOOTER_OCEANIC:
        buf.extend(_linea_centro(layout, linea))
    buf.extend(_feed(BOTTOM_FEED_LINES))
    buf.extend(_escpos_restaurar_estilo())
    buf.extend(gs + b"V\x00")
    return bytes(buf)
