"""
Permisos compartidos — módulo borrador de impuestos.

Fase 1 (parametrización) y Fase 2 (preview) admiten:
    - ``is_staff`` / ``is_superuser``
    - Permiso Django específico por operación
"""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoPermissionError,
)


def validar_permiso_configurar(user: AbstractUser | None) -> None:
    """Permiso para parametrizar fórmulas (Fase 1). Lanza ``BIMP_001``."""
    if user is None:
        raise BorradorImpuestoPermissionError()
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return
    if user.has_perm("contabilidad.borradorimpuestoparametrizacion_configure"):
        return
    raise BorradorImpuestoPermissionError()


def validar_permiso_preview(user: AbstractUser | None) -> None:
    """Permiso para calcular, ver y editar previsualización (Fase 2)."""
    if user is None:
        raise BorradorImpuestoPermissionError()
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return
    if user.has_perm("contabilidad.borradorimpuestodeclaracion_generate"):
        return
    if user.has_perm("contabilidad.borradorimpuestoparametrizacion_configure"):
        return
    raise BorradorImpuestoPermissionError()


def validar_permiso_definitivo(user: AbstractUser | None) -> None:
    """Permiso para marcar/reabrir estado definitivo."""
    if user is None:
        raise BorradorImpuestoPermissionError()
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return
    if user.has_perm("contabilidad.borradorimpuestodeclaracion_definitivo"):
        return
    if user.has_perm("contabilidad.borradorimpuestoparametrizacion_configure"):
        return
    raise BorradorImpuestoPermissionError()
