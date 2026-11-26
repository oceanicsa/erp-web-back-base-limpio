"""Integridad catálogo ↔ slugs ↔ nombres de ruta Vue."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ewoa.soporte_ia.services import rutas_catalogo as mod
from ewoa.soporte_ia.services.rutas_catalogo import (
    _MODULO_SLUG_A_ROUTE_KEY,
    _SLUG_UNICO_A_ROUTE_KEY,
    cargar_catalogo,
    pares_articulos_help_init,
    route_key_desde_modulo_slug,
    route_key_desde_slug,
)

_FRONT_ROUTER = (
    Path(__file__).resolve().parents[4] / "erp-web-front" / "src" / "router"
    / "index.js"
)


def _vue_route_names_front() -> set[str]:
    raw = _FRONT_ROUTER.read_text(encoding="utf-8")
    sin_comentarios = re.sub(r"/\*[\s\S]*?\*/", "", raw)
    sin_comentarios = re.sub(r"//.*", "", sin_comentarios)
    nombres = set(re.findall(r"name:\s*['\"]([^'\"]+)['\"]", sin_comentarios))
    nombres.add("MovimientoGenericDisenoB")
    return nombres


def test_todos_los_mapeos_modulo_slug_en_catalogo():
    catalogo = cargar_catalogo()
    faltantes: list[str] = []
    for (_, _), rk in _MODULO_SLUG_A_ROUTE_KEY.items():
        if rk not in catalogo:
            faltantes.append(rk)
    for _, rk in _SLUG_UNICO_A_ROUTE_KEY.items():
        if rk not in catalogo:
            faltantes.append(rk)
    assert not faltantes, f"route_keys sin entrada en rutas_erp.json: {sorted(set(faltantes))}"


def test_articulos_help_init_tienen_mapeo():
    catalogo = cargar_catalogo()
    huecos: list[str] = []
    for mod, slug in pares_articulos_help_init():
        rk = route_key_desde_modulo_slug(mod, slug)
        if not rk or rk not in catalogo:
            huecos.append(f"({mod}, {slug}) → {rk}")
    assert not huecos, "\n".join(huecos[:25])


def test_route_key_desde_slug_coincide_con_benchmark():
    path = Path(__file__).resolve().parent.parent / "data" / "benchmark_preguntas.json"
    casos = json.loads(path.read_text(encoding="utf-8"))
    errores: list[str] = []
    for caso in casos:
        esperado = caso.get("expected_route_key")
        slugs = caso.get("expected_slugs") or []
        modulo = str(caso.get("modulo") or caso.get("expected_module") or "")
        if not esperado or not slugs:
            continue
        for slug in slugs:
            if modulo:
                rk = route_key_desde_modulo_slug(modulo, slug)
            else:
                rk = route_key_desde_slug(slug)
            if rk != esperado:
                errores.append(
                    f"{caso.get('id')}: ({modulo!r}, {slug!r}) → {rk}, "
                    f"benchmark espera {esperado}"
                )
    assert not errores, "\n".join(errores[:20])


def test_vue_route_name_del_catalogo_existe_en_front_o_usa_menu_key():
    catalogo = cargar_catalogo()
    vue_names = _vue_route_names_front()
    mod.cargar_catalogo.cache_clear()
    catalogo = cargar_catalogo()
    rotas: list[str] = []
    for key, meta in catalogo.items():
        if meta.get("menu_key"):
            continue
        vn = str(meta.get("vue_route_name") or key)
        if vn not in vue_names:
            rotas.append(f"{key} → {vn}")
    assert not rotas, "vue_route_name inexistente en router:\n" + "\n".join(rotas)