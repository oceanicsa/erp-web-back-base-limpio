"""
Lectura del catálogo de tipos de activo / reglas de depreciación (réplica tenant).

Las reglas se sincronizan desde ``erp-web-admin-back`` hacia
``ctm_tipo_activo_fijo``. El front las consume para el combo
de tipo de activo al crear un ``ActivoFijoDepreciacion``.

Cache: clave ``depreciacion:reglas_activo_fijo:v3``, TTL 24 h.
Invalidar con ``invalidar_cache_reglas_depreciacion()`` tras sync manual o señales ORM tenant.
"""

from __future__ import annotations

from typing import Any

from django.core.cache import cache

from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.services.depreciacion_constants import (
    CACHE_REGLAS_DEPRECIACION_KEY,
    CACHE_REGLAS_DEPRECIACION_TTL,
)


def _serializar_regla(regla: ReglaDepreciacionActivoFijo) -> dict[str, Any]:
    """Dict listo para API (GET /depreciaciones/reglas/)."""
    return {
        "id": regla.id,
        "uuid": str(regla.uuid),
        "codigo": regla.codigo,
        "descripcion": regla.descripcion,
        "activo": regla.activo,
        "vida_util_meses": regla.vida_util_meses,
        "coeficiente_anual": str(regla.coeficiente_anual),
        "permite_lineal": regla.permite_lineal,
        "permite_saldos_decrecientes": regla.permite_saldos_decrecientes,
    }


def listar_reglas_depreciacion(*, solo_activas: bool = True) -> list[dict[str, Any]]:
    """
    Devuelve reglas de depreciación con cache de 24 h.

    Args:
        solo_activas: Si True, filtra reglas con ``activo=False`` (uso en combos).
    """
    cached = cache.get(CACHE_REGLAS_DEPRECIACION_KEY)
    if cached is not None:
        if not cached and ReglaDepreciacionActivoFijo.objects.exists():
            cache.delete(CACHE_REGLAS_DEPRECIACION_KEY)
            cached = None
        elif solo_activas:
            return [r for r in cached if r.get("activo")]
        else:
            return cached

    qs = ReglaDepreciacionActivoFijo.objects.order_by("descripcion", "id")
    data = [_serializar_regla(r) for r in qs]
    if data:
        cache.set(CACHE_REGLAS_DEPRECIACION_KEY, data, CACHE_REGLAS_DEPRECIACION_TTL)
    if solo_activas:
        return [r for r in data if r.get("activo")]
    return data


def invalidar_cache_reglas_depreciacion() -> None:
    """Borra el cache de reglas (llamar tras sync de catálogo si se requiere frescura inmediata)."""
    cache.delete(CACHE_REGLAS_DEPRECIACION_KEY)
