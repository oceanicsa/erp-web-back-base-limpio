"""Utilidades — formato información exógena."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from django.db import connections

from ewoa.contabilidad.models.uvt import Uvt


def resolve_db_alias(obj: Any = None, *, default: str = "default") -> str:
    """
    Alias de BD tenant para lecturas en ERP.

    El maestro UVT vive en admin (``erp-web-admin-back``) y se replica a cada
    BD empresa vía ``uvt_catalog_tenant_sync``. En generación exógena se lee la
    réplica local (``ttp_uvt`` del tenant), no la BD admin.
    """
    if obj is not None:
        using = getattr(getattr(obj, "_state", None), "db", None)
        if using:
            return using
    try:
        from ewoa.core.middleware import get_current_db_name

        return get_current_db_name() or default
    except Exception:
        return default


def obtener_valor_uvt_vigente(
    *,
    using: str = "default",
    anio: Optional[int] = None,
) -> Optional[Decimal]:
    """
    Valor UVT desde la réplica tenant (``ttp_uvt``).

    Si se indica ``anio`` (año gravable / año del documento), exige el registro
    exacto de ese año. **Sin fallback** a otro año: si no existe, retorna None
    (el llamador debe bloquear el cálculo y alertar).

    Sin ``anio``, devuelve el valor del año más reciente registrado.
    """
    if using not in connections:
        return None

    qs = Uvt.objects.using(using)
    if anio is None:
        registro = qs.order_by("-anio").first()
        return registro.valor if registro else None

    registro = qs.filter(anio=anio).first()
    return registro.valor if registro else None


def calcular_cuantia_minima_pesos(
    cuantia_minima_uvts: Decimal,
    *,
    using: str = "default",
    anio: Optional[int] = None,
) -> Decimal:
    """Convierte UVTs configuradas en pesos usando la réplica UVT del tenant."""
    if cuantia_minima_uvts <= 0:
        return Decimal("0")

    valor_uvt = obtener_valor_uvt_vigente(using=using, anio=anio)
    if valor_uvt is None:
        return Decimal("0")

    return (cuantia_minima_uvts * valor_uvt).quantize(Decimal("0.000001"))
