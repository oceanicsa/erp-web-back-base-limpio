"""Permisos gestión usuarios en instalación on-prem (misma BD)."""

from django.conf import settings


def es_administrador_local(user) -> bool:
    if not getattr(settings, "ERP_SINGLE_TENANT", False):
        return False
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(user.is_superuser or user.is_staff)


def tiene_permiso_usuario(user, codename: str) -> bool:
    """Ej.: users.add_user, users.change_user, users.delete_user."""
    if es_administrador_local(user):
        return True
    if "." in codename:
        return user.has_perm(codename)
    return user.has_perm(f"users.{codename}")