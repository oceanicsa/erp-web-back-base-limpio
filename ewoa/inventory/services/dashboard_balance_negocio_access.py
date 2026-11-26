"""Acceso al widget «¿Cómo va mi negocio?» del dashboard."""

from __future__ import annotations

from django.contrib.auth.models import AbstractBaseUser

from ewoa.users.services.user_role_service import UserRoleType, infer_user_role_type

PERMISO_VIEW_DASHBOARD_BALANCE_NEGOCIO = (
    "inventory.view_dashboard_balance_negocio"
)


def user_puede_ver_dashboard_balance_negocio(user: AbstractBaseUser) -> bool:
    """Solo administradores (no estándar ni personalizado) con permiso explícito."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    role = infer_user_role_type(user)
    if role in (UserRoleType.ESTANDAR, UserRoleType.PERSONALIZADO):
        return False
    if role != UserRoleType.ADMINISTRADOR:
        return False
    return user.has_perm(PERMISO_VIEW_DASHBOARD_BALANCE_NEGOCIO)
