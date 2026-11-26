# -*- coding: utf-8 -*-
"""
Auto-asignación de ``codigo`` en importación Excel.

Regla de producto: la plantilla Excel **nunca** pide el campo catálogo ``codigo``.
Si el modelo destino lo requiere, se genera aquí según el dominio.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional, Type

from django.core.exceptions import FieldDoesNotExist
from django.db import models, transaction

# Prefijos conocidos (alineados con servicios CRUD).
_PREFIJOS: Dict[str, tuple[str, int]] = {
    "Gasto": ("G", 6),
    "CategoriaGasto": ("C", 6),
    "ActivoFijo": ("AF", 6),
}

# Modelos cuya serie es numérica pura (1, 2, 3…) — Producto.
_SERIE_NUMERICA = frozenset({"Producto"})

# Modelos con código zero-padded de 3 dígitos (001, 002…).
_SERIE_PAD3 = frozenset({"TipoDocumento", "TipoComprobante"})


def excluir_codigo_catalogo_de_campos(campos: List[Any]) -> List[Any]:
    """
    Quita de la plantilla Excel el campo interno ``codigo``.

    Conserva variantes externas/DIAN/FK: ``codigo_dian``, ``codigo_dane``,
    ``tipo_documento_codigo``, etc.
    """
    return [c for c in campos if getattr(c, "llave", None) != "codigo"]


def modelo_tiene_campo_codigo(model_class: Type[models.Model]) -> bool:
    try:
        model_class._meta.get_field("codigo")
        return True
    except FieldDoesNotExist:
        return False


def _codigo_vacio(valor: Any) -> bool:
    return valor is None or (isinstance(valor, str) and not str(valor).strip())


def _es_placeholder_tmp(valor: Any) -> bool:
    texto = str(valor or "").strip()
    return texto.startswith("tmp") and len(texto) > 3


def placeholder_codigo_staging() -> str:
    """Código temporal único para filas del importer (staging) sin código en Excel."""
    return f"tmp{uuid.uuid4().hex}"[:100]


def _siguiente_con_prefijo(
    model_class: Type[models.Model],
    prefijo: str,
    padding: int,
) -> str:
    patron = re.compile(rf"^{re.escape(prefijo)}(\d+)$", re.IGNORECASE)
    max_n = 0
    qs = model_class.objects.select_for_update().filter(codigo__istartswith=prefijo)
    for codigo in qs.values_list("codigo", flat=True).iterator():
        m = patron.match(codigo or "")
        if m:
            max_n = max(max_n, int(m.group(1)))
    return f"{prefijo}{max_n + 1:0{padding}d}"


def _siguiente_numerico_puro(model_class: Type[models.Model]) -> str:
    """Serie 1, 2, 3… rellenando el primer hueco libre (como Producto)."""
    usados: set[int] = set()
    for codigo in (
        model_class.objects.exclude(codigo__isnull=True)
        .exclude(codigo="")
        .values_list("codigo", flat=True)
        .iterator()
    ):
        texto = str(codigo or "").strip()
        if texto.isdigit():
            usados.add(int(texto))
    esperado = 1
    while esperado in usados:
        esperado += 1
    candidato = str(esperado)
    # Evitar colisión con códigos no numéricos que coincidan textual.
    while model_class.objects.filter(codigo__iexact=candidato).exists():
        esperado += 1
        candidato = str(esperado)
    return candidato


def _siguiente_pad3(model_class: Type[models.Model]) -> str:
    max_n = 0
    for codigo in model_class.objects.values_list("codigo", flat=True).iterator():
        texto = str(codigo or "").strip()
        if texto.isdigit():
            max_n = max(max_n, int(texto))
    return str(max_n + 1).zfill(3)


def _siguiente_generico(model_class: Type[models.Model]) -> str:
    """
    Fallback: intenta serie numérica; si hay códigos no numéricos, usa
    ``AUTO000001`` incremental.
    """
    try:
        return _siguiente_numerico_puro(model_class)
    except Exception:
        pass
    return _siguiente_con_prefijo(model_class, "AUTO", 6)


@transaction.atomic
def generar_siguiente_codigo(model_class: Type[models.Model]) -> str:
    """
    Genera el siguiente ``codigo`` libre para ``model_class``.

    Debe llamarse dentro de transacción (usa ``select_for_update`` cuando aplica).
    """
    if not modelo_tiene_campo_codigo(model_class):
        raise ValueError(f"{model_class.__name__} no tiene campo codigo")

    nombre = model_class.__name__

    # Preferir helpers de servicio ya existentes cuando están disponibles.
    if nombre == "Producto":
        from ewoa.inventory.services.producto_services import ProductoService

        return ProductoService.obtener_siguiente_codigo_sugerido()
    if nombre == "Gasto":
        from ewoa.inventory.services.gasto_services import _siguiente_codigo_gasto

        return _siguiente_codigo_gasto()
    if nombre == "CategoriaGasto":
        from ewoa.inventory.services.categoria_gasto_services import (
            _siguiente_codigo_categoria,
        )

        return _siguiente_codigo_categoria()
    if nombre == "TipoDocumento":
        from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService

        return TipoDocumentoService._generar_codigo_automatico()
    if nombre == "TipoComprobante":
        from ewoa.contabilidad.services.tipo_comprobante_service import (
            _generar_codigo_automatico,
        )

        return _generar_codigo_automatico()
    if nombre == "ActivoFijo":
        from ewoa.contabilidad.services.activo_fijo_service import ActivoFijoService

        return ActivoFijoService._generar_codigo()

    if nombre in _SERIE_NUMERICA:
        return _siguiente_numerico_puro(model_class)
    if nombre in _SERIE_PAD3:
        return _siguiente_pad3(model_class)
    if nombre in _PREFIJOS:
        prefijo, padding = _PREFIJOS[nombre]
        return _siguiente_con_prefijo(model_class, prefijo, padding)

    return _siguiente_generico(model_class)


def asegurar_codigo_en_campos(
    model_class: Type[models.Model],
    campos: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Si el destino tiene ``codigo`` y viene vacío/placeholder, asigna uno nuevo.
    Mutates and returns ``campos``.
    """
    if not modelo_tiene_campo_codigo(model_class):
        return campos
    actual = campos.get("codigo")
    if not _codigo_vacio(actual) and not _es_placeholder_tmp(actual):
        return campos
    campos["codigo"] = generar_siguiente_codigo(model_class)
    return campos


def codigo_efectivo_desde_staging(valor: Any) -> str:
    """Código real para destino; vacío si falta o es placeholder de staging."""
    if _codigo_vacio(valor) or _es_placeholder_tmp(valor):
        return ""
    return str(valor).strip()


def preparar_codigo_en_instancia_import(import_instance: Any) -> None:
    """
    En el staging del importer: si hay campo ``codigo`` vacío, pone placeholder
    único para no romper UNIQUE al persistir la fila de importación.
    """
    if not hasattr(import_instance, "codigo"):
        return
    actual = getattr(import_instance, "codigo", None)
    if _codigo_vacio(actual):
        setattr(import_instance, "codigo", placeholder_codigo_staging())
        setattr(import_instance, "_codigo_auto_import", True)
