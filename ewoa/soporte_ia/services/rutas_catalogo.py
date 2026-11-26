"""
Catálogo de rutas ERP para acciones del agente.
"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "rutas_erp.json"
_INIT_SQL_HELP = (
    Path(__file__).resolve().parents[4] / "smartpath-assist" / "db" / "init.sql"
)

# (módulo help_modules.slug, slug artículo) → route_key en rutas_erp.json
_MODULO_SLUG_A_ROUTE_KEY: dict[tuple[str, str], str] = {
    ("cxc", "banco-cajas"): "CxcBancos",
    ("cxc", "recibos"): "CxcRecibos",
    ("cxc", "nota"): "CxcNotas",
    ("cxc", "cartera-edades"): "CxcInformes",
    ("cxp", "banco-cajas"): "CxpBancos",
    ("cxp", "recibos"): "CxpRecibos",
    ("cxp", "nota"): "CxpNotas",
    ("cxp", "cartera-edades"): "CxpInformes",
    ("contabilidad", "plan-de-cuentas"): "ContabilidadPlanDeCuentas",
    ("contabilidad", "notas-contables"): "ContabilidadNotaContable",
    ("contabilidad", "informes-contables"): "ContabilidadInformes",
    ("contabilidad", "dashboard-contable"): "ContabilidadDashboard",
    ("contabilidad", "centros-costo"): "ContabilidadCentroCostos",
    ("contabilidad", "uvts"): "ContabilidadUvt",
    ("contabilidad", "conceptos-retencion"): "ContabilidadConceptoRetencion",
    ("contabilidad", "certificados-tributarios"): "ContabilidadCertificados",
    ("contabilidad", "informacion-exogena"): "ContabilidadExogenaFormato",
    ("contabilidad", "borrador-impuestos"): "ContabilidadBorradorImpuestos",
    ("contabilidad", "contabilizacion-automatica"): "ContabilidadEventosCola",
    ("contabilidad", "parametros-contabilidad"): "ContabilidadParametros",
    ("contabilidad", "consultas-dian"): "ContabilidadConsultasDian",
    ("contabilidad", "activos-fijos"): "ContabilidadActivosFijos",
    ("contabilidad", "depreciaciones"): "ContabilidadDepreciaciones",
    ("contabilidad", "utilidades-contabilidad"): "ContabilidadUtilidades",
    ("facturacion", "productos"): "Productos",
    ("facturacion", "terceros"): "Terceros",
    ("facturacion", "factura-venta"): "FacturaVenta",
    ("facturacion", "factura-compra"): "FacturaCompra",
    ("facturacion", "informe-ventas"): "FacturacionInformes",
    ("facturacion", "separados"): "SeparadoVenta",
    ("pos", "abrir-dia"): "PosAbrirDia",
    ("pos", "cuadre-caja"): "PosCuadreCaja",
    ("pos", "touch"): "PosTouchScreen",
    ("pos", "resumen-ventas"): "PosInformes",
    ("pos", "cerrar-dia"): "PosCerrarDia",
}

# Slugs únicos globales (sin ambigüedad de módulo)
_SLUG_UNICO_A_ROUTE_KEY: dict[str, str] = {
    "gastos-catalogo": "Gastos",
    "gastos-categorias": "CategoriasGasto",
    "configuracion-empresa": "ConfiguracionEmpresa",
    "habilitacion-dian": "HabilitacionDian",
    "facturacion-informes": "FacturacionInformes",
    "facturacion-utilidades": "FacturacionUtilidades",
    "bodegas": "Bodegas",
    "grupos": "Grupos",
    "subgrupos": "SubGrupos",
    "unidades-medida": "UnidadMedida",
    "vendedores": "Vendedores",
    "formas-pago": "FormasDePago",
    "tipos-terceros": "TiposDeTerceros",
    "tipos-identificacion": "TiposIdentificacionTrinutaria",
    "regimenes": "Regimenes",
    "actividades-economicas": "ActividadesEconomicas",
    "tarifas-iva": "TarifasImpuestosIva",
    "tarifas-inc": "TarifasImpuestosInc",
    "tipos-inventario": "TiposDeInventarios",
    "tipos-documentos-inventario": "TiposDocumentosInv",
    "domiciliarios": "Domiciliarios",
    "nota-credito-venta": "NotaCreditoVenta",
    "nota-credito": "NotaCreditoVenta",
}

_slug_modulos: dict[str, set[str]] = {}
for mod, slug in _MODULO_SLUG_A_ROUTE_KEY:
    _slug_modulos.setdefault(slug, set()).add(mod)

# Compatibilidad tests legados que importan _SLUG_A_ROUTE_KEY
_SLUG_A_ROUTE_KEY: dict[str, str] = dict(_SLUG_UNICO_A_ROUTE_KEY)
for (mod, slug), rk in _MODULO_SLUG_A_ROUTE_KEY.items():
    if len(_slug_modulos.get(slug, set())) == 1:
        _SLUG_A_ROUTE_KEY[slug] = rk


@lru_cache(maxsize=1)
def cargar_catalogo() -> dict[str, dict[str, Any]]:
    try:
        with _CATALOG_PATH.open(encoding="utf-8") as fh:
            data = json.load(fh) or {}
        if not isinstance(data, dict):
            return {}
        return {str(k): v for k, v in data.items() if isinstance(v, dict)}
    except OSError as exc:
        logger.warning("No se pudo cargar rutas_erp.json: %s", exc)
        return {}


def _normalizar_modulo(valor: str) -> str:
    return (valor or "").strip().lower()


def _normalizar_slug(valor: str) -> str:
    return (valor or "").strip().lower()


def _modulo_de_articulo(art: dict[str, Any]) -> str:
    mod = art.get("help_modules") or {}
    if isinstance(mod, dict):
        return _normalizar_modulo(str(mod.get("slug") or ""))
    return ""


def route_key_desde_modulo_slug(modulo: str, slug: str) -> str | None:
    mod = _normalizar_modulo(modulo)
    slug_n = _normalizar_slug(slug)
    if not slug_n:
        return None
    if mod:
        rk = _MODULO_SLUG_A_ROUTE_KEY.get((mod, slug_n))
        if rk:
            return rk
    if len(_slug_modulos.get(slug_n, set())) == 1:
        mod_unico = next(iter(_slug_modulos[slug_n]))
        return _MODULO_SLUG_A_ROUTE_KEY.get((mod_unico, slug_n))
    return _SLUG_UNICO_A_ROUTE_KEY.get(slug_n)


def route_key_desde_articulo(art: dict[str, Any]) -> str | None:
    if not isinstance(art, dict):
        return None
    return route_key_desde_modulo_slug(
        _modulo_de_articulo(art),
        str(art.get("slug") or ""),
    )


def route_key_desde_source(src: dict[str, Any]) -> str | None:
    if not isinstance(src, dict):
        return None
    modulo = str(src.get("module") or src.get("modulo") or "")
    return route_key_desde_modulo_slug(modulo, str(src.get("slug") or ""))


def route_key_desde_slug(slug: str) -> str | None:
    """
    Solo slugs sin ambigüedad entre módulos.
    """
    clave = _normalizar_slug(slug)
    if not clave:
        return None
    if clave in _SLUG_UNICO_A_ROUTE_KEY:
        return _SLUG_UNICO_A_ROUTE_KEY[clave]
    if len(_slug_modulos.get(clave, set())) == 1:
        mod = next(iter(_slug_modulos[clave]))
        return _MODULO_SLUG_A_ROUTE_KEY.get((mod, clave))
    return _SLUG_A_ROUTE_KEY.get(clave)


def _puntuar_articulos_ordenados(
    articulos: list[dict[str, Any]],
    pregunta: str,
) -> list[dict[str, Any]]:
    from ewoa.soporte_ia.services.help_corpus_service import (
        _puntuar_articulo,
        _tokens_pregunta,
    )

    tokens = _tokens_pregunta(pregunta)
    puntuados: list[tuple[int, dict[str, Any]]] = []
    for art in articulos:
        if not isinstance(art, dict):
            continue
        score = _puntuar_articulo(art, tokens)
        if score > 0:
            puntuados.append((score, art))
    puntuados.sort(
        key=lambda x: (-x[0], str(x[1].get("title") or "")),
    )
    return [a for _, a in puntuados] or [a for a in articulos if isinstance(a, dict)]


def _route_key_desde_sources(sources: list[Any]) -> str | None:
    for src in sources:
        if not isinstance(src, dict):
            continue
        rk = route_key_desde_source(src)
        if rk:
            return rk
    return None


def _route_key_desde_articulos(
    articulos: list[dict[str, Any]],
    pregunta: str,
) -> str | None:
    for art in _puntuar_articulos_ordenados(articulos, pregunta):
        rk = route_key_desde_articulo(art)
        if rk:
            return rk
    return None


def _rag_supera_fuentes_llm(
    articulos: list[dict[str, Any]],
    pregunta: str,
    rk_fuentes: str | None,
    rk_rag: str | None,
) -> bool:
    if not rk_rag or not rk_fuentes or rk_rag == rk_fuentes:
        return False
    from ewoa.soporte_ia.services.help_corpus_service import (
        _SCORE_MINIMO_UTIL,
        _puntuar_articulo,
        _tokens_pregunta,
    )

    ordenados = _puntuar_articulos_ordenados(articulos, pregunta)
    if not ordenados:
        return False
    mejor = ordenados[0]
    if route_key_desde_articulo(mejor) != rk_rag:
        return False
    score = _puntuar_articulo(mejor, _tokens_pregunta(pregunta))
    return score >= _SCORE_MINIMO_UTIL


def resolver_route_key_desde_fuentes(
    articulos: list[dict[str, Any]],
    sources: list[Any],
    *,
    pregunta: str = "",
) -> str | None:
    rk_fuentes = _route_key_desde_sources(sources)
    rk_rag = _route_key_desde_articulos(articulos, pregunta)
    if _rag_supera_fuentes_llm(articulos, pregunta, rk_fuentes, rk_rag):
        return rk_rag
    if rk_fuentes:
        return rk_fuentes
    return rk_rag


def asegurar_accion_navegacion(
    acciones: list[dict[str, Any]],
    route_key: str | None,
) -> list[dict[str, Any]]:
    if not route_key:
        return list(acciones)
    catalogo = cargar_catalogo()
    if route_key not in catalogo:
        return list(acciones)
    if filtrar_acciones_validas(acciones):
        return list(acciones)
    for item in acciones:
        if isinstance(item, dict) and str(item.get("route_key") or "") == route_key:
            return list(acciones)
    meta = catalogo[route_key]
    etiqueta = str(meta.get("label") or f"Ir a {route_key}")
    return [
        {"label": etiqueta, "route_key": route_key},
        *acciones,
    ]


def filtrar_acciones_validas(
    acciones: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    catalogo = cargar_catalogo()
    salida: list[dict[str, Any]] = []
    if not acciones:
        return salida
    for item in acciones:
        if not isinstance(item, dict):
            continue
        key = str(item.get("route_key") or "").strip()
        if not key or key not in catalogo:
            continue
        meta = catalogo[key]
        accion: dict[str, Any] = {
            "label": str(item.get("label") or meta.get("label") or key),
            "route_key": key,
            "vue_route_name": str(meta.get("vue_route_name") or key),
            "permission": meta.get("permission"),
        }
        menu_key = meta.get("menu_key")
        if menu_key:
            accion["menu_key"] = str(menu_key)
        salida.append(accion)
    return salida[:3]


@lru_cache(maxsize=1)
def pares_articulos_help_init() -> tuple[tuple[str, str], ...]:
    """
    Pares (módulo, slug) declarados en smartpath-assist/db/init.sql.
    """
    if not _INIT_SQL_HELP.is_file():
        return ()
    raw = _INIT_SQL_HELP.read_text(encoding="utf-8")
    encontrados = re.findall(
        r"\(\s*'([a-z0-9_-]+)'\s*,\s*'([a-z0-9_-]+)'\s*,",
        raw,
    )
    pares: list[tuple[str, str]] = []
    modulos_help = frozenset(
        {
            "facturacion",
            "pos",
            "cxc",
            "cxp",
            "contabilidad",
            "configuracion",
            "general",
        }
    )
    for a, b in encontrados:
        if a in modulos_help:
            pares.append((a, b))
    return tuple(sorted(set(pares)))
