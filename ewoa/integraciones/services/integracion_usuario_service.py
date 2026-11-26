"""
Usuario ERP (BD tenant) que ejecuta comandos de integración.
"""

from __future__ import annotations

from django.contrib.auth import get_user_model

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.cliente import IntegracionCliente

CONFIG_INTEGRACION_USUARIO_SERVICIO = "integracion_usuario_servicio"


def _usuario_listo(user, operacion: str | None):
    if operacion:
        from ewoa.integraciones.services.integracion_permisos_service import (
            asegurar_permisos_usuario_integracion,
        )

        asegurar_permisos_usuario_integracion(user, operacion)
    return user


def obtener_usuario_para_integracion(
    cliente: IntegracionCliente,
    *,
    db_alias: str | None = None,
    operacion: str | None = None,
):
    """Usuario con permisos de inventario en la BD de la empresa del cliente.

    Debe llamarse con el tenant ya enlazado (``bind_tenant_context_for_empresa`` o
    request autenticado del ERP).
    """
    User = get_user_model()
    using = db_alias or resolve_tenant_db_alias()

    if cliente.usuario_integracion_id:
        user = (
            User.objects.using(using)
            .filter(pk=cliente.usuario_integracion_id, is_active=True)
            .first()
        )
        if user:
            return _usuario_listo(user, operacion)

    user_id = ConfiguracionGeneral.get_int(
        CONFIG_INTEGRACION_USUARIO_SERVICIO,
        default=None,
        using_db=using,
    )
    if user_id:
        user = User.objects.using(using).filter(pk=user_id, is_active=True).first()
        if user:
            return _usuario_listo(user, operacion)

    user = (
        User.objects.using(using)
        .filter(
            is_active=True,
            empresa_id=cliente.empresa_id,
            is_staff=True,
        )
        .order_by("id")
        .first()
    )
    if user:
        return _usuario_listo(user, operacion)

    raise IntegracionNegocioError(
        "No hay usuario de servicio para aplicar documentos de integración. "
        f"Configure {CONFIG_INTEGRACION_USUARIO_SERVICIO} en configuración general "
        "del tenant o usuario_integracion_id en la credencial.",
        code="INTEGRACION_USUARIO_SERVICIO",
    )
