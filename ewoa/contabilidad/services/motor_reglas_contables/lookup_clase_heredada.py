"""Lookup de parametrización con herencia de clase documento (fallback legacy)."""

from __future__ import annotations

from typing import Any, TypeVar

from django.db.models import Model, QuerySet

from ewoa.contabilidad.constants.herencia_clase_documento_contable import (
    clase_documento_cuenta_base,
)

T = TypeVar("T", bound=Model)


def first_por_clase_heredada(
    qs: QuerySet[T],
    *,
    clase_documento: int,
    **filtros: Any,
) -> T | None:
    """
    Busca primero por clase exacta (legacy DS/NC/ND) y, si no hay, por clase base.

    Orden intencional: prioriza filas legacy para no romper tenants que aún no
    migraron a FV/FC. Tras ``0057_consolidar_clases_heredadas_param_contable``
    las filas deben estar en FV/FC; conviene limpiar residuales DS/NC/ND para
    que siempre gane la parametrización canónica.
    """
    clase = int(clase_documento)
    clase_base = clase_documento_cuenta_base(clase)
    encontrado = qs.filter(clase_documento=clase, **filtros).first()
    if encontrado is not None:
        return encontrado
    if clase_base != clase:
        return qs.filter(clase_documento=clase_base, **filtros).first()
    return None
