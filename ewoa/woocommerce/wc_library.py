"""
Cliente REST de WooCommerce (PyPI).

manage.py añade ``ewoa/`` a sys.path, por lo que ``import woocommerce`` resuelve
``ewoa/woocommerce`` en lugar del paquete instalado ``WooCommerce``.
"""

from __future__ import annotations

import importlib
import sys
from types import ModuleType
from typing import Any, Type


def _ewoa_path_entries() -> list[str]:
    return [p for p in sys.path if p and (p.endswith("/ewoa") or p.endswith("\\ewoa"))]


def _purge_shadow_woocommerce_module() -> None:
    existing = sys.modules.get("woocommerce")
    if existing is None:
        return
    module_file = getattr(existing, "__file__", "") or ""
    if "ewoa" in module_file.replace("\\", "/"):
        for key in list(sys.modules):
            if key == "woocommerce" or key.startswith("woocommerce."):
                del sys.modules[key]


def get_wc_api_class() -> Type[Any]:
    """Clase ``API`` del paquete PyPI WooCommerce (wc-api-python)."""
    _purge_shadow_woocommerce_module()
    removed = _ewoa_path_entries()
    for path in removed:
        try:
            sys.path.remove(path)
        except ValueError:
            pass
    try:
        wc_mod: ModuleType = importlib.import_module("woocommerce")
    except ImportError as exc:
        raise ImportError(
            "Instala el cliente WooCommerce: pip install WooCommerce==3.0.0 "
            "(requirements/base.txt)."
        ) from exc
    finally:
        for path in reversed(removed):
            if path not in sys.path:
                sys.path.insert(0, path)

    api_cls = getattr(wc_mod, "API", None)
    if api_cls is None:
        module_file = getattr(wc_mod, "__file__", "")
        raise ImportError(
            "No se encontró woocommerce.API. "
            f"Módulo cargado desde: {module_file!r}. "
            "Revise que WooCommerce esté en site-packages y no choque con ewoa/woocommerce."
        )
    return api_cls
