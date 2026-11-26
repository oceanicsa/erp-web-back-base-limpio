"""
Operaciones admin: detalle mensaje, reintento, reenvío webhook, PATCH cliente.
"""

from __future__ import annotations

import uuid
from typing import Any

from django.utils import timezone

from ewoa.integraciones.constants import SCOPE_DEFECTO_CREDENCIAL
from ewoa.integraciones.errors.errores_integracion import IntegracionValidacionError
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.models.evento import EstadoEntregaIntegracion, IntegracionEvento
from ewoa.integraciones.models.mensaje import (
    EstadoIntegracionMensaje,
    IntegracionMensaje,
)
from ewoa.integraciones.services.cola_integracion import (
    publicar_entregar_webhook,
    publicar_procesar_mensaje_reintento,
)
from ewoa.integraciones.services.mensaje_ingesta_service import (
    IntegracionMensajeIngestaService,
)
from ewoa.integraciones.services.scope_validacion_service import validar_scopes_string
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa


class IntegracionAdminOperacionesService:
    @classmethod
    def obtener_mensaje_detalle(
        cls,
        *,
        empresa_id: int,
        mensaje_id: uuid.UUID,
    ) -> dict[str, Any]:
        bind_tenant_context_for_empresa_id(empresa_id)
        mensaje = IntegracionMensaje.objects.filter(id=mensaje_id).first()
        if mensaje is None:
            raise IntegracionValidacionError("Mensaje no encontrado")
        data = IntegracionMensajeIngestaService.serializar_mensaje(mensaje)
        data["payload"] = mensaje.payload
        return data

    @classmethod
    def reintentar_mensaje(
        cls,
        *,
        empresa_id: int,
        mensaje_id: uuid.UUID,
    ) -> dict[str, Any]:
        bind_tenant_context_for_empresa_id(empresa_id)
        mensaje = IntegracionMensaje.objects.filter(id=mensaje_id).first()
        if mensaje is None:
            raise IntegracionValidacionError("Mensaje no encontrado")
        reencolar_solo = mensaje.estado in (
            EstadoIntegracionMensaje.PENDIENTE,
            EstadoIntegracionMensaje.EN_PROCESO,
        )
        if mensaje.estado not in (
            EstadoIntegracionMensaje.RECHAZADO,
            EstadoIntegracionMensaje.CANCELADO,
            EstadoIntegracionMensaje.PENDIENTE,
            EstadoIntegracionMensaje.EN_PROCESO,
        ):
            raise IntegracionValidacionError(
                "No se puede reintentar un mensaje ya aplicado"
            )
        ahora = timezone.now()
        update_fields: list[str] = []
        if not reencolar_solo:
            mensaje.estado = EstadoIntegracionMensaje.PENDIENTE
            mensaje.proximo_intento = ahora
            mensaje.error_codigo = ""
            mensaje.error_detalle = ""
            mensaje.bloqueado_por = ""
            mensaje.bloqueado_hasta = None
            mensaje.finalizado_en = None
            update_fields = [
                "estado",
                "proximo_intento",
                "error_codigo",
                "error_detalle",
                "bloqueado_por",
                "bloqueado_hasta",
                "finalizado_en",
            ]
        elif mensaje.estado == EstadoIntegracionMensaje.EN_PROCESO:
            mensaje.estado = EstadoIntegracionMensaje.PENDIENTE
            mensaje.proximo_intento = ahora
            mensaje.bloqueado_por = ""
            mensaje.bloqueado_hasta = None
            update_fields = [
                "estado",
                "proximo_intento",
                "bloqueado_por",
                "bloqueado_hasta",
            ]
        else:
            mensaje.proximo_intento = ahora
            update_fields = ["proximo_intento"]
        if update_fields:
            mensaje.save(update_fields=update_fields)
        publicar_procesar_mensaje_reintento(
            tenant_id=empresa_id,
            mensaje_id=str(mensaje.id),
        )
        return IntegracionMensajeIngestaService.serializar_mensaje(mensaje)

    @classmethod
    def reenviar_webhook(
        cls,
        *,
        empresa_id: int,
        mensaje_id: uuid.UUID,
    ) -> dict[str, str]:
        bind_tenant_context_for_empresa_id(empresa_id)
        mensaje = IntegracionMensaje.objects.filter(id=mensaje_id).first()
        if mensaje is None:
            raise IntegracionValidacionError("Mensaje no encontrado")
        cliente = (
            IntegracionCliente.objects.using("default")
            .filter(client_id=mensaje.cliente_id, activo=True)
            .first()
        )
        if cliente is None or not cliente.webhook_url:
            raise IntegracionValidacionError(
                "La credencial no tiene webhook configurado"
            )

        if mensaje.estado == EstadoIntegracionMensaje.APLICADO:
            tipo = "mensaje.aplicado"
            cuerpo = {
                "tipo": tipo,
                "mensaje_id": str(mensaje.id),
                "llave_idempotencia": mensaje.llave_idempotencia,
                "operacion": mensaje.operacion,
                "resultado": {
                    "tipo": mensaje.resultado_tipo,
                    "recurso_id": mensaje.resultado_id,
                    **(mensaje.resultado_extra or {}),
                },
            }
        elif mensaje.estado == EstadoIntegracionMensaje.RECHAZADO:
            tipo = "mensaje.rechazado"
            cuerpo = {
                "tipo": tipo,
                "mensaje_id": str(mensaje.id),
                "llave_idempotencia": mensaje.llave_idempotencia,
                "operacion": mensaje.operacion,
                "error_codigo": mensaje.error_codigo,
                "error_detalle": mensaje.error_detalle,
            }
        else:
            raise IntegracionValidacionError(
                "Solo se reenvía webhook para mensajes aplicados o rechazados"
            )

        evento = IntegracionEvento.objects.create(
            mensaje=mensaje,
            tipo=tipo,
            cuerpo=cuerpo,
            proximo_intento=timezone.now(),
            estado_entrega=EstadoEntregaIntegracion.PENDIENTE,
        )
        publicar_entregar_webhook(tenant_id=empresa_id, evento_id=str(evento.id))
        return {"evento_id": str(evento.id), "estado": "pendiente"}

    @classmethod
    def actualizar_cliente(
        cls,
        *,
        empresa_id: int,
        cliente_pk: uuid.UUID,
        datos: dict[str, Any],
    ) -> dict[str, Any]:
        cliente = (
            IntegracionCliente.objects.using("default")
            .filter(id=cliente_pk, empresa_id=empresa_id)
            .first()
        )
        if cliente is None:
            raise IntegracionValidacionError("Credencial no encontrada")

        campos = []
        if "nombre" in datos:
            cliente.nombre = str(datos["nombre"] or "").strip()[:150]
            campos.append("nombre")
        if "scopes" in datos:
            cliente.scopes = validar_scopes_string(
                str(datos["scopes"] or SCOPE_DEFECTO_CREDENCIAL)
            )
            campos.append("scopes")
        if "activo" in datos:
            cliente.activo = bool(datos["activo"])
            campos.append("activo")
        if "webhook_url" in datos:
            cliente.webhook_url = str(datos["webhook_url"] or "")[:500]
            campos.append("webhook_url")
        if "compat_sistext_headers" in datos:
            cliente.compat_sistext_headers = bool(datos["compat_sistext_headers"])
            campos.append("compat_sistext_headers")
        if "usuario_integracion_id" in datos:
            uid = datos["usuario_integracion_id"]
            cliente.usuario_integracion_id = int(uid) if uid is not None else None
            campos.append("usuario_integracion_id")
        if "webhook_suscribe_aplicado" in datos:
            cliente.webhook_suscribe_aplicado = bool(datos["webhook_suscribe_aplicado"])
            campos.append("webhook_suscribe_aplicado")
        if "webhook_suscribe_rechazado" in datos:
            cliente.webhook_suscribe_rechazado = bool(
                datos["webhook_suscribe_rechazado"]
            )
            campos.append("webhook_suscribe_rechazado")

        if campos:
            campos.append("updated_at")
            cliente.save(update_fields=campos)

        return {
            "id": str(cliente.id),
            "client_id": cliente.client_id,
            "nombre": cliente.nombre,
            "scopes": cliente.scopes,
            "activo": cliente.activo,
            "compat_sistext_headers": cliente.compat_sistext_headers,
            "webhook_url": cliente.webhook_url,
            "conexion_id": str(cliente.conexion_id) if cliente.conexion_id else None,
            "webhook_suscribe_aplicado": cliente.webhook_suscribe_aplicado,
            "webhook_suscribe_rechazado": cliente.webhook_suscribe_rechazado,
            "usuario_integracion_id": cliente.usuario_integracion_id or None,
        }


def bind_tenant_context_for_empresa_id(empresa_id: int) -> None:
    from ewoa.pos_qr.services.tenant_context import get_empresa_from_admin

    empresa = get_empresa_from_admin(empresa_id)
    if empresa is None:
        raise IntegracionValidacionError("Empresa no encontrada")
    bind_tenant_context_for_empresa(empresa)
