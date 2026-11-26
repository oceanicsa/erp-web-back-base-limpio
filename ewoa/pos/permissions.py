"""Plan activo en escritura POS (lectura sin bloquear por plan vencido)."""

from rest_framework.permissions import IsAuthenticated

from ewoa.core.permissions.plan_permissions import (
    PlanActivoPermission,
    RequireModuloFacturacionPermission,
)

_SAFE_METHODS = frozenset(("GET", "HEAD", "OPTIONS"))


class PosFacturacionWritePlanMixin:
    """
    ViewSets POS: consultas con plan vencido; mutaciones exigen plan activo y módulo
    Facturación (pagar, cabecera, ítems, etc.).
    """

    def get_permissions(self):
        base = [IsAuthenticated()]
        if self.request.method in _SAFE_METHODS:
            return base
        return [
            *base,
            PlanActivoPermission(),
            RequireModuloFacturacionPermission(),
        ]