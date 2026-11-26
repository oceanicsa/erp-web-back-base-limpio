"""
Resolución de credencial para handlers.
"""

from __future__ import annotations

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.models.mensaje import IntegracionMensaje


def cliente_activo_para_mensaje(
    mensaje: IntegracionMensaje,
    *,
    empresa_id: int,
) -> IntegracionCliente:
    cliente = (
        IntegracionCliente.objects.using("default")
        .filter(client_id=mensaje.cliente_id, activo=True)
        .first()
    )
    if cliente is None:
        raise IntegracionNegocioError("Credencial de integración inactiva")
    if cliente.empresa_id != empresa_id:
        raise IntegracionNegocioError("Credencial no pertenece a la empresa")
    return cliente
