"""
Verificación de módulos del plan de suscripción (BD admin / default).

Equivalente a consultar empresa_renovacion_plan + módulos del plan en admin.
"""

from __future__ import annotations

from typing import Any, Optional

from ewoa.core.middleware import get_current_db_name
from ewoa.core.services.plan_admin_service import (
    ESTADO_RENOVACION_ACTIVO,
    get_plan_suscripcion_from_admin,
)

# Debe coincidir con ModuloPlanChoices.CONTABILIDAD del admin (valor 5)
MODULO_CONTABILIDAD = 5


def _resolver_empresa_id(user: Any | None = None) -> Optional[int]:
    if user is not None:
        empresa_id = getattr(user, "empresa_id", None)
        if empresa_id is not None:
            return int(empresa_id)
    db_name = get_current_db_name()
    if db_name and db_name.startswith("empresa_"):
        try:
            return int(db_name.split("_", 1)[1])
        except (ValueError, IndexError):
            return None
    return None


def empresa_tiene_modulo_contabilidad(empresa_id: int) -> bool:
    """True si el plan activo de la empresa incluye el módulo Contabilidad."""
    data = get_plan_suscripcion_from_admin(empresa_id)
    if not data:
        return False
    plan = data.get("plan_suscripcion")
    if not plan:
        return False
    if plan.get("estado") not in (None, ESTADO_RENOVACION_ACTIVO):
        return False
    modulos = plan.get("modulos") or []
    return any(m.get("modulo") == MODULO_CONTABILIDAD for m in modulos)


def empresa_tiene_modulo_contabilidad_para_usuario(user: Any | None = None) -> bool:
    """
    Para automatismos contables (crear/sincronizar desde inventario).
    False si no se resuelve empresa o el plan no incluye Contabilidad.
    """
    empresa_id = _resolver_empresa_id(user)
    if empresa_id is None:
        return False
    return empresa_tiene_modulo_contabilidad(empresa_id)
