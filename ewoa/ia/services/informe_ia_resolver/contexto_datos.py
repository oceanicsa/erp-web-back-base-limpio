"""Convierte contexto de informe (servicio/PDF) a payload datos IA."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Sequence


def _celda(valor: Any) -> Any:
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, dict):
        return {str(k): _celda(v) for k, v in list(valor.items())[:30]}
    if isinstance(valor, (list, tuple)):
        return [_celda(v) for v in valor[:20]]
    return valor


def _filas_desde_dicts(registros: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not registros:
        return {"columnas": [], "filas": [], "total_filas": 0}
    columnas = [str(k) for k in list(registros[0].keys())[:40]]
    filas = [[_celda(row.get(c)) for c in columnas] for row in registros]
    return {
        "columnas": columnas,
        "filas": filas,
        "total_filas": len(registros),
    }


def _totales_desde_prefijos(
    ctx: Dict[str, Any], prefijo: str = "total_general_"
) -> Dict[str, Any]:
    totales = ctx.get("totales")
    if isinstance(totales, dict) and totales:
        return {str(k): _celda(v) for k, v in totales.items()}
    out: Dict[str, Any] = {}
    for clave, valor in ctx.items():
        if clave.startswith(prefijo):
            out[clave.replace(prefijo, "", 1)] = _celda(valor)
    return out


def _aplanar_terceros_cartera(ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    filas: List[Dict[str, Any]] = []
    for ter in ctx.get("terceros") or []:
        if not isinstance(ter, dict):
            continue
        base = {
            "tercero": ter.get("descripcion") or ter.get("nit"),
            "nit": ter.get("nit"),
            "total_saldo": ter.get("total_saldo"),
        }
        obligaciones = ter.get("obligaciones") or ter.get("facturas") or []
        if not obligaciones:
            filas.append(base)
            continue
        for ob in obligaciones:
            if not isinstance(ob, dict):
                continue
            fila = {**base, **{k: _celda(v) for k, v in ob.items()}}
            filas.append(fila)
    return filas


def _filas_desde_bodegas_saldos(ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    filas: List[Dict[str, Any]] = []
    for bodega in ctx.get("bodegas") or []:
        if not isinstance(bodega, dict):
            continue
        nombre_b = bodega.get("nombre") or bodega.get("descripcion")
        for prod in bodega.get("productos") or []:
            if not isinstance(prod, dict):
                continue
            filas.append(
                {
                    "bodega": nombre_b,
                    **{k: _celda(v) for k, v in prod.items()},
                }
            )
    return filas


def _desenvolver_contexto(ctx: Dict[str, Any]) -> Dict[str, Any]:
    claves = (
        "filas",
        "terceros",
        "clientes",
        "registros",
        "tirillas",
        "por_grupo",
        "filas_planas",
    )
    interno = ctx.get("ctx")
    if isinstance(interno, dict) and not any(ctx.get(clave) for clave in claves):
        return interno
    data = ctx.get("data")
    if isinstance(data, dict) and any(clave in data for clave in claves):
        return data
    return ctx


def _filas_desde_grupos(grupos: Sequence[Any]) -> List[Dict[str, Any]]:
    filas: List[Dict[str, Any]] = []
    for grupo in grupos:
        if not isinstance(grupo, dict):
            continue
        nombre = grupo.get("grupo_descripcion") or grupo.get("grupo_id")
        productos = grupo.get("productos") or []
        if not productos:
            filas.append({"grupo": nombre})
            continue
        for producto in productos:
            if isinstance(producto, dict):
                filas.append({"grupo": nombre, **producto})
    return filas


_CLAVES_TOTAL_KARDEX = (
    "saldo_inicial",
    "saldo_final",
    "saldo_final_periodo",
    "total_entradas",
    "total_salidas",
    "total_transacciones",
    "variacion",
)


def _filas_desde_periodos_kardex(periodos: Sequence[Any]) -> List[Dict[str, Any]]:
    filas: List[Dict[str, Any]] = []
    for periodo in periodos:
        if not isinstance(periodo, dict):
            continue
        anio = periodo.get("anio")
        mes = periodo.get("mes")
        movimientos = periodo.get("movimientos") or []
        if not movimientos:
            filas.append(
                {
                    "anio": anio,
                    "mes": mes,
                    "total_entradas": periodo.get("total_entradas"),
                    "total_salidas": periodo.get("total_salidas"),
                }
            )
            continue
        for movimiento in movimientos:
            if isinstance(movimiento, dict):
                filas.append({"anio": anio, "mes": mes, **movimiento})
    return filas


def _totales_kardex(ctx: Dict[str, Any]) -> Dict[str, Any]:
    return {
        clave: _celda(ctx.get(clave))
        for clave in _CLAVES_TOTAL_KARDEX
        if ctx.get(clave) is not None
    }


def _resumen_producto_kardex(producto: Any) -> str:
    if isinstance(producto, dict):
        codigo = producto.get("codigo") or ""
        descripcion = producto.get("descripcion") or ""
        return f"{codigo} {descripcion}".strip()
    codigo = getattr(producto, "codigo", None)
    descripcion = getattr(producto, "descripcion", None)
    if codigo or descripcion:
        return f"{codigo or ''} {descripcion or ''}".strip()
    return ""


def contexto_a_datos_ia(ctx: Any) -> Dict[str, Any]:
    if ctx is None:
        return {}
    if isinstance(ctx, list):
        if ctx and isinstance(ctx[0], dict):
            pack = _filas_desde_dicts(ctx)
            pack["totales"] = {"registros": len(ctx)}
            return pack
        return {"filas": [[_celda(x)] for x in ctx], "total_filas": len(ctx)}

    if not isinstance(ctx, dict):
        return {"texto_resumen": str(ctx)[:8000]}

    ctx = _desenvolver_contexto(ctx)

    if isinstance(ctx.get("periodos"), list) and (
        "saldo_inicial" in ctx or "total_entradas" in ctx or ctx["periodos"]
    ):
        filas = _filas_desde_periodos_kardex(ctx["periodos"])
        pack = _filas_desde_dicts(filas) if filas else {"filas": [], "total_filas": 0}
        pack["totales"] = _totales_kardex(ctx)
        resumen = _resumen_producto_kardex(ctx.get("producto"))
        if resumen:
            pack["texto_resumen"] = resumen
        return pack

    if ctx.get("productos") and isinstance(ctx["productos"], list):
        pack = _filas_desde_dicts(ctx["productos"])
        pack["totales"] = _totales_desde_prefijos(ctx) or ctx.get("totales") or {}
        return pack

    if ctx.get("ventas") and isinstance(ctx["ventas"], list):
        pack = _filas_desde_dicts(ctx["ventas"])
        pack["totales"] = _totales_desde_prefijos(ctx) or ctx.get("totales") or {}
        return pack

    if ctx.get("formas_cuadre") and isinstance(ctx["formas_cuadre"], list):
        pack = _filas_desde_dicts(ctx["formas_cuadre"])
        tc = ctx.get("totales_cuadre")
        pack["totales"] = (
            {str(k): _celda(v) for k, v in tc.items()} if isinstance(tc, dict) else {}
        )
        pack["resumen_cuadre"] = _celda(ctx.get("resumen") or {})
        pack["metadata_cuadre"] = {
            "fecha": _celda(ctx.get("fecha")),
            "jornada_fiscal_txt": ctx.get("jornada_fiscal_txt"),
            "bodega_descripcion": ctx.get("bodega_descripcion"),
            "estado_dia": ctx.get("estado_dia"),
            "num_transacciones": ctx.get("num_transacciones"),
            "rango_facturas_txt": ctx.get("rango_facturas_txt"),
        }
        cierre = (tc or {}).get("total_cierre_neto_fmt") or (tc or {}).get(
            "total_cierre_neto"
        )
        pack["texto_resumen"] = (
            f"Cuadre POS {ctx.get('jornada_fiscal_txt') or ''} "
            f"{ctx.get('bodega_descripcion') or ''} — cierre neto {cierre or '—'}"
        ).strip()
        return pack

    if ctx.get("terceros"):
        filas = _aplanar_terceros_cartera(ctx)
        pack = _filas_desde_dicts(filas) if filas else {}
        pack["totales"] = _totales_desde_prefijos(ctx)
        if ctx.get("sin_datos") and not filas:
            pack["total_filas"] = 0
        return pack

    if ctx.get("clientes") and isinstance(ctx["clientes"], list):
        filas = _aplanar_terceros_cartera({"terceros": ctx["clientes"]})
        pack = _filas_desde_dicts(filas) if filas else {}
        pack["totales"] = ctx.get("totales") or _totales_desde_prefijos(ctx)
        return pack

    if isinstance(ctx.get("por_grupo"), list) and ctx["por_grupo"]:
        filas = _filas_desde_grupos(ctx["por_grupo"])
        pack = _filas_desde_dicts(filas) if filas else {}
        pack["totales"] = (
            ctx.get("totales_generales") or ctx.get("resumen_ordenes") or {}
        )
        return pack

    if ctx.get("bodegas"):
        filas = _filas_desde_bodegas_saldos(ctx)
        pack = _filas_desde_dicts(filas) if filas else {}
        pack["totales"] = {
            "total_productos": ctx.get("total_productos"),
            "total_general_cantidad": ctx.get("total_general_cantidad"),
            "total_general_costo": ctx.get("total_general_costo"),
        }
        return pack

    if ctx.get("grafica") or ctx.get("resumen"):
        return {
            "columnas": ["serie", "valor"],
            "filas": _celda(ctx.get("grafica") or ctx.get("resumen")),
            "totales": _totales_desde_prefijos(ctx),
            "texto_resumen": str(ctx.get("resumen") or "")[:4000],
        }

    for clave in (
        "filas",
        "filas_planas",
        "registros",
        "items",
        "rows",
        "lineas",
        "tirillas",
        "movimientos",
    ):
        raw = ctx.get(clave)
        if isinstance(raw, list) and raw:
            if isinstance(raw[0], dict):
                pack = _filas_desde_dicts(raw)
            else:
                pack = {"filas": raw, "total_filas": len(raw)}
            pack["totales"] = _totales_desde_prefijos(ctx) or ctx.get("totales") or {}
            return pack

    texto = ctx.get("texto_resumen") or ctx.get("mensaje")
    if texto:
        return {
            "texto_resumen": str(texto)[:8000],
            "totales": _totales_desde_prefijos(ctx),
        }

    return {"totales": _totales_desde_prefijos(ctx), "texto_resumen": ""}
