#!/usr/bin/env python
"""Audita cobertura (módulo, slug) → route_key → vue_route_name."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ewoa.soporte_ia.services.rutas_catalogo import (  # noqa: E402
    cargar_catalogo,
    pares_articulos_help_init,
    route_key_desde_modulo_slug,
)

_FRONT_ROUTER = ROOT.parent / "erp-web-front" / "src" / "router" / "index.js"


def _vue_route_names_front() -> set[str]:
    raw = _FRONT_ROUTER.read_text(encoding="utf-8")
    sin_comentarios = re.sub(r"/\*[\s\S]*?\*/", "", raw)
    sin_comentarios = re.sub(r"//.*", "", sin_comentarios)
    nombres = set(re.findall(r"name:\s*['\"]([^'\"]+)['\"]", sin_comentarios))
    nombres.add("MovimientoGenericDisenoB")
    return nombres


def main() -> int:
    catalogo = cargar_catalogo()
    vue_names = _vue_route_names_front()
    errores: list[str] = []

    for mod, slug in pares_articulos_help_init():
        rk = route_key_desde_modulo_slug(mod, slug)
        if not rk:
            errores.append(f"Sin mapeo: ({mod}, {slug})")
            continue
        if rk not in catalogo:
            errores.append(f"route_key {rk!r} ausente en rutas_erp.json")
            continue
        meta = catalogo[rk]
        if meta.get("menu_key"):
            continue
        vn = str(meta.get("vue_route_name") or rk)
        if vn not in vue_names:
            errores.append(f"{rk}: vue_route_name {vn!r} no está en router")

    if errores:
        print(json.dumps({"ok": False, "errores": errores}, indent=2, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "pares": len(pares_articulos_help_init())}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())