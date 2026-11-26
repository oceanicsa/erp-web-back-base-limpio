"""
Corpus de ayuda desde smartpath-assist (API pública).
"""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from typing import Any

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

_CACHE: dict[str, Any] = {"ts": 0.0, "articulos": []}

_STOPWORDS = frozenset(
    {
        "como",
        "cómo",
        "donde",
        "dónde",
        "que",
        "qué",
        "para",
        "por",
        "con",
        "del",
        "los",
        "las",
        "una",
        "uno",
        "hay",
        "puedo",
        "creo",
        "crear",
        "configuro",
        "configurar",
        "hago",
        "hacer",
        "ir",
        "esta",
        "está",
        "este",
        "esta",
        "son",
        "mis",
        "tus",
        "sus",
        "the",
        "and",
    }
)

_SINONIMOS: dict[str, str] = {
    "tercero": "terceros",
    "terceras": "terceros",
    "cliente": "terceros",
    "clientes": "terceros",
    "proveedor": "terceros",
    "proveedores": "terceros",
    "producto": "productos",
    "factura": "factura-venta",
    "facturas": "factura-venta",
    "venta": "factura-venta",
    "compra": "factura-compra",
    "compras": "factura-compra",
    "contabilidad": "parametros-contabilidad",
    "cartera": "cartera-edades",
    "separado": "separados",
    "separados": "separados",
    "layaway": "separados",
    "pos": "touch",
    "caja": "cuadre-caja",
    "nomina": "nomina-empleados",
    "nómina": "nomina-empleados",
    "empleado": "nomina-empleados",
    "empleados": "nomina-empleados",
    "bodega": "bodegas",
    "grupo": "grupos",
    "vendedor": "vendedores",
    "empresa": "configuracion-empresa",
    "configuracion": "configuracion-empresa",
    "dian": "habilitacion-dian",
    "iva": "tarifas-iva",
    "gasto": "gastos-catalogo",
    "gastos": "gastos-catalogo",
}

_SCORE_MINIMO_UTIL = 2

_PHRASE_A_SLUG: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("cuenta contable", "cuentas contables", "crear una cuenta contable"),
        "plan-de-cuentas",
    ),
    (
        (
            "nota credito",
            "nota crédito",
            "nota-credito",
            "notas credito",
            "notacredito",
            "unanotacredito",
        ),
        "nota-credito-venta",
    ),
    (("plan de cuentas", "plan de cuenta"), "plan-de-cuentas"),
)


def _extra_tokens_por_frases(texto: str) -> set[str]:
    limpio = _sin_acentos(texto.lower())
    extras: set[str] = set()
    for frases, slug in _PHRASE_A_SLUG:
        if any(frase in limpio for frase in frases):
            extras.add(slug)
            extras.update(_tokenizar(slug.replace("-", " ")))
    return extras


def _base_url(config_url: str) -> str:
    raw = (config_url or "").strip() or getattr(
        settings,
        "HELP_API_BASE_URL",
        "",
    )
    return raw.rstrip("/")


def _sin_acentos(texto: str) -> str:
    norm = unicodedata.normalize("NFD", texto)
    return "".join(c for c in norm if unicodedata.category(c) != "Mn")


def _tokenizar(texto: str) -> set[str]:
    limpio = _sin_acentos(texto.lower())
    return {t for t in re.findall(r"[a-z0-9ñ]+", limpio) if len(t) > 2}


def _expandir_tokens(tokens: set[str]) -> set[str]:
    ampliados = set(tokens)
    for token in list(tokens):
        canon = _SINONIMOS.get(token)
        if canon:
            ampliados.add(canon)
            ampliados.update(_tokenizar(canon))
    return ampliados


def _tokens_pregunta(pregunta: str) -> set[str]:
    base = _tokenizar(pregunta) - _STOPWORDS
    base |= _extra_tokens_por_frases(pregunta)
    return _expandir_tokens(base)


def _terminos_busqueda_api(pregunta: str) -> list[str]:
    tokens = sorted(_tokens_pregunta(pregunta), key=len, reverse=True)
    vistos: set[str] = set()
    salida: list[str] = []
    for tok in tokens:
        if tok in vistos:
            continue
        vistos.add(tok)
        salida.append(tok)
        if len(salida) >= 3:
            break
    if not salida:
        crudo = _tokenizar(pregunta)
        salida = sorted(crudo, key=len, reverse=True)[:2]
    return salida


def _texto_faqs(art: dict[str, Any]) -> str:
    faqs = art.get("faqs")
    if not isinstance(faqs, list):
        return ""
    partes: list[str] = []
    for item in faqs:
        if not isinstance(item, dict):
            continue
        q = item.get("q")
        a = item.get("a")
        if q:
            partes.append(str(q))
        if a:
            partes.append(str(a))
    return " ".join(partes)


def _texto_articulo(art: dict[str, Any]) -> str:
    partes = [
        art.get("title"),
        art.get("slug"),
        art.get("summary"),
        art.get("what_it_does"),
        art.get("how_to_use"),
        art.get("how_to_get_there"),
        _texto_faqs(art),
    ]
    return " ".join(str(p) for p in partes if p)


def _puntuar_articulo(art: dict[str, Any], tokens: set[str]) -> int:
    if not tokens:
        return 0
    slug = _sin_acentos(str(art.get("slug") or "").lower())
    partes_slug = set(slug.split("-"))
    title = _sin_acentos(str(art.get("title") or "").lower())
    summary = _sin_acentos(str(art.get("summary") or "").lower())
    cuerpo = _sin_acentos(_texto_articulo(art).lower())
    puntos = 0
    hits_slug = sum(1 for t in tokens if t in partes_slug)
    if hits_slug >= 2:
        puntos += hits_slug * 6
    for tok in tokens:
        if tok == slug.replace("-", "") or tok in partes_slug:
            puntos += 8
        elif tok in title:
            puntos += 5
        elif tok in summary:
            puntos += 3
        elif tok in cuerpo:
            puntos += 1
    return puntos


def _fusionar_articulos(
    destino: list[dict[str, Any]],
    nuevos: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    vistos = {str(a.get("id") or a.get("slug")) for a in destino}
    for art in nuevos:
        clave = str(art.get("id") or art.get("slug"))
        if clave in vistos:
            continue
        vistos.add(clave)
        destino.append(art)
    return destino


def _fetch_articulos(url: str) -> list[dict[str, Any]]:
    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()
        body = response.json()
        data = body.get("data") if isinstance(body, dict) else body
        if not isinstance(data, list):
            return []
        return data
    except requests.RequestException as exc:
        logger.warning("help corpus: %s", exc)
        return []


def listar_articulos(
    help_api_base_url: str,
    cache_segundos: int,
) -> list[dict[str, Any]]:
    ahora = time.time()
    if _CACHE["articulos"] and (ahora - _CACHE["ts"]) < max(60, cache_segundos):
        return list(_CACHE["articulos"])

    base = _base_url(help_api_base_url)
    if not base:
        return []

    url = f"{base}/api/public/articulos"
    data = _fetch_articulos(url)
    if data:
        _CACHE["articulos"] = data
        _CACHE["ts"] = ahora
    return data or list(_CACHE["articulos"])


def buscar_articulos_api(
    help_api_base_url: str,
    termino: str,
) -> list[dict[str, Any]]:
    termino = (termino or "").strip()
    if len(termino) < 2:
        return []
    base = _base_url(help_api_base_url)
    if not base:
        return []
    url = f"{base}/api/public/articulos?q={requests.utils.quote(termino)}"
    return _fetch_articulos(url)


def buscar_articulo_por_slug(
    help_api_base_url: str,
    slug: str,
) -> list[dict[str, Any]]:
    slug = (slug or "").strip().lower()
    if not slug:
        return []
    base = _base_url(help_api_base_url)
    if not base:
        return []
    url = f"{base}/api/public/articulos?slug={requests.utils.quote(slug)}"
    return _fetch_articulos(url)


def _ordenar_por_score(
    articulos: list[dict[str, Any]],
    tokens: set[str],
    top_k: int,
) -> list[dict[str, Any]]:
    puntuados: list[tuple[int, dict[str, Any]]] = []
    for art in articulos:
        score = _puntuar_articulo(art, tokens)
        if score > 0:
            puntuados.append((score, art))
    puntuados.sort(
        key=lambda x: (-x[0], str(x[1].get("title") or "")),
    )
    return [a for _, a in puntuados[:top_k]]


def recuperar_top_k(
    pregunta: str,
    articulos: list[dict[str, Any]],
    top_k: int,
    *,
    help_api_base_url: str = "",
) -> list[dict[str, Any]]:
    if not articulos:
        for termino in _terminos_busqueda_api(pregunta):
            hits = buscar_articulos_api(help_api_base_url, termino)
            if hits:
                return hits[:top_k]
        return []

    tokens = _tokens_pregunta(pregunta)
    elegidos = _ordenar_por_score(articulos, tokens, top_k)
    max_score = _puntuar_articulo(elegidos[0], tokens) if elegidos else 0

    necesita_api = not elegidos or max_score < _SCORE_MINIMO_UTIL
    if necesita_api and help_api_base_url:
        pool = list(elegidos)
        for termino in _terminos_busqueda_api(pregunta):
            api_hits = buscar_articulos_api(help_api_base_url, termino)
            _fusionar_articulos(pool, api_hits)
            slug_canon = _SINONIMOS.get(termino, termino)
            for slug_candidato in (slug_canon, termino):
                if not slug_candidato:
                    continue
                por_slug = buscar_articulo_por_slug(
                    help_api_base_url,
                    slug_candidato,
                )
                _fusionar_articulos(pool, por_slug)
        if pool:
            elegidos = _ordenar_por_score(pool, tokens, top_k) or pool[:top_k]

    if not elegidos and tokens:
        parciales: list[tuple[int, dict[str, Any]]] = []
        for art in articulos:
            titulo = str(art.get("title") or "").lower()
            slug = str(art.get("slug") or "").lower()
            for tok in tokens:
                if tok in titulo or tok in slug:
                    parciales.append((1, art))
                    break
        parciales.sort(key=lambda x: str(x[1].get("title") or ""))
        elegidos = [a for _, a in parciales[:top_k]]

    if not elegidos and articulos:
        crudos = _tokenizar(pregunta)
        elegidos = _ordenar_por_score(articulos, crudos, top_k)

    return elegidos[:top_k]
