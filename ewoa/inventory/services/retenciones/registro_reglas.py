# -*- coding: utf-8 -*-
"""Registro de estrategias de retención (Chain of Responsibility configurable).

Ciclo de vida de ``_REGISTRO`` (proceso Django):
- Memoria por worker; se llena lazy en la primera llamada a
  ``asegurar_registro_default()`` (orquestador) o en ``AppConfig.ready``.
- Hot-reload / fork: cada proceso debe re-cargar; no hay reglas por tenant.
- Tests: ``limpiar_registro`` / ``reemplazar_registro``.
"""

from __future__ import annotations
from django.utils.translation import gettext as _

from typing import Iterable, List

from ewoa.inventory.services.retenciones.contratos import IReglaRetencion

_REGISTRO: List[IReglaRetencion] = []


def limpiar_registro() -> None:
    """Solo para tests."""
    _REGISTRO.clear()


def registrar_regla(regla: IReglaRetencion) -> IReglaRetencion:
    """Registra una estrategia activa. Idempotente por ``codigo``."""
    codigo = getattr(regla, "codigo", None)
    if not codigo:
        raise ValueError(_("La regla debe definir codigo"))
    _REGISTRO[:] = [r for r in _REGISTRO if r.codigo != codigo]
    _REGISTRO.append(regla)
    return regla


def listar_reglas_activas() -> list[IReglaRetencion]:
    return list(_REGISTRO)


def asegurar_registro_default() -> None:
    """Carga el set inicial de reglas si el registro está vacío."""
    if _REGISTRO:
        return
    from ewoa.inventory.services.retenciones.reglas import cargar_reglas_default

    cargar_reglas_default()


def reemplazar_registro(reglas: Iterable[IReglaRetencion]) -> None:
    """Útil en tests: fija exactamente el conjunto activo."""
    limpiar_registro()
    for regla in reglas:
        registrar_regla(regla)
