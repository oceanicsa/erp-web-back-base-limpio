"""Filtros de informes MCP (nombres de bodega, fechas locales)."""

from __future__ import annotations

from typing import Any

from ewoa.inventory.models.bodega import Bodega
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp

_CLAVES_NOMBRE_BODEGA = (
    "bodega_nombre",
    "nombre_bodega",
    "sucursal",
    "punto_venta",
    "punto_de_venta",
    "almacen",
)

_CLAVES_FILTRO_INFORME = frozenset(
    {
        "fecha",
        "fecha_desde",
        "fecha_hasta",
        "desde",
        "hasta",
        "bodega_id",
        "bodega",
        "tipos_doc",
        "tipo_documento",
        "imprimir",
        *_CLAVES_NOMBRE_BODEGA,
    }
)


def extraer_filtros_desde_argumentos(argumentos: dict[str, Any]) -> dict[str, Any]:
    """Une filtros/params/filters y claves sueltas que envían los clientes MCP."""
    out: dict[str, Any] = {}
    for contenedor in ("filtros", "params", "filters", "parametros"):
        raw = argumentos.get(contenedor)
        if isinstance(raw, dict):
            out.update(raw)
    for clave in _CLAVES_FILTRO_INFORME:
        if clave in argumentos and argumentos[clave] not in (None, "", {}):
            out.setdefault(clave, argumentos[clave])
    for clave, valor in list(out.items()):
        if isinstance(valor, dict):
            if "value" in valor:
                out[clave] = valor["value"]
            elif clave in ("periodo", "rango") and "desde" in valor:
                out.setdefault("fecha_desde", valor.get("desde"))
                out.setdefault("fecha_hasta", valor.get("hasta"))
                out.pop(clave, None)
    return out


def _fecha_dd_mm_yyyy_a_iso(valor: str) -> str | None:
    parte = valor.strip()[:10]
    if len(parte) != 10 or parte[2] != "/" or parte[5] != "/":
        return None
    dd, mm, yyyy = parte.split("/")
    if len(yyyy) != 4:
        return None
    return f"{yyyy}-{mm}-{dd}"


def _normalizar_fecha_cadena(valor: Any) -> str | None:
    if valor in (None, ""):
        return None
    texto = str(valor).strip()
    if "T" in texto:
        texto = texto.split("T", 1)[0]
    iso = _fecha_dd_mm_yyyy_a_iso(texto)
    if iso:
        return iso
    if len(texto) >= 10 and texto[4] == "-" and texto[7] == "-":
        return texto[:10]
    return None


def _resolver_fecha_unica(out: dict[str, Any]) -> None:
    actual = _normalizar_fecha_cadena(out.get("fecha"))
    if actual:
        out["fecha"] = actual
        return
    desde = _normalizar_fecha_cadena(
        out.get("fecha_desde") or out.get("desde")
    )
    hasta = _normalizar_fecha_cadena(
        out.get("fecha_hasta") or out.get("hasta")
    )
    if desde and (not hasta or desde == hasta):
        out["fecha"] = desde
    for clave in (
        "fecha_desde",
        "fecha_hasta",
        "desde",
        "hasta",
        "tipo_documento",
    ):
        out.pop(clave, None)


def _resolver_bodega_texto(out: dict[str, Any]) -> None:
    raw = out.get("bodega")
    if raw in (None, ""):
        return
    texto = str(raw).strip()
    if texto.isdigit():
        out["bodega_id"] = int(texto)
        out.pop("bodega", None)
        return
    if not out.get("bodega_id"):
        out["bodega_nombre"] = texto
        out.pop("bodega", None)


def enriquecer_filtros_informe(filtros: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(filtros or {})
    _resolver_fecha_unica(out)
    _resolver_bodega_texto(out)

    if out.get("bodega_id"):
        return out

    nombre = ""
    for clave in _CLAVES_NOMBRE_BODEGA:
        if out.get(clave) not in (None, ""):
            nombre = str(out.pop(clave)).strip()
            break
    if not nombre:
        return out

    qs = Bodega.objects.filter(activo=True, descripcion__icontains=nombre)
    total = qs.count()
    if total == 0:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            f"No hay bodega activa que coincida con «{nombre}».",
        )
    if total > 1:
        ejemplos = ", ".join(
            f"{b.id}:{b.descripcion}" for b in qs[:5]
        )
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            f"Varias bodegas coinciden con «{nombre}»: {ejemplos}. "
            "Indique bodega_id.",
        )
    out["bodega_id"] = qs.first().id
    return out


def exigir_fecha_cuadre(filtros: dict[str, Any]) -> None:
    if filtros.get("fecha"):
        return
    raise ErrorMcp(
        CodigoError.PARAMETROS_INVALIDOS,
        "Falta filtros.fecha (AAAA-MM-DD). Ejemplo: "
        '{"informe_codigo":"pos_cuadre_caja","formato":"pdf",'
        '"filtros":{"fecha":"2026-10-26","bodega_nombre":"Sucursal Norte"}}',
    )
