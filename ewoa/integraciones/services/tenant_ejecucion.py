"""
Contexto de BD empresa para workers y API pública sin sesión.
"""

from __future__ import annotations

from typing import Callable, TypeVar

from django.db.utils import DatabaseError
from django.utils.connection import ConnectionDoesNotExist

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa

T = TypeVar("T")


def resolver_empresa_activa(empresa_id: int) -> SuscriptorEmpresa:
    empresa = (
        SuscriptorEmpresa.objects.using("default")
        .filter(pk=empresa_id, activo=True)
        .first()
    )
    if empresa is None:
        raise IntegracionNegocioError(
            f"Empresa {empresa_id} no encontrada o inactiva",
            code="INTEGRACION_EMPRESA",
        )
    return empresa


def bind_tenant_integracion(empresa: SuscriptorEmpresa) -> str:
    """
    Fija tenant para API pública / workers; error de negocio si no hay BD.
    """
    try:
        return bind_tenant_context_for_empresa(empresa)
    except (ValueError, DatabaseError, ConnectionDoesNotExist, OSError) as exc:
        raise IntegracionNegocioError(
            "No se pudo conectar con la base de datos de la empresa",
            code="INTEGRACION_TENANT_BD",
        ) from exc


def alias_bd_empresa(empresa_id: int) -> str:
    """Alias tenant.

    En pytest la BD de cada empresa es ``default``.
    """
    empresa = resolver_empresa_activa(empresa_id)
    return bind_tenant_integracion(empresa)


def ejecutar_en_tenant(empresa_id: int, operacion: Callable[[str], T]) -> T:
    """
    Abre alias tenant, fija thread locals y ejecuta ``operacion(db_alias)``.
    """
    db_alias = alias_bd_empresa(empresa_id)
    return operacion(db_alias)
