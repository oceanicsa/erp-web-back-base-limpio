"""
WebSocket consumers para notificaciones en tiempo real.
"""

import json
import logging

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)


class NotificationConsumer(AsyncWebsocketConsumer):
    """
    Consumer de WebSocket para notificaciones en tiempo real.

    Los usuarios se conectan y se agregan a un grupo basado en su empresa_id.
    Las notificaciones se envían al grupo empresa_{empresa_id}.
    """

    async def connect(self):
        """
        Maneja la conexión WebSocket.
        Verifica autenticación y agrega al grupo de la empresa.
        """
        # El usuario debe estar autenticado (AuthMiddlewareStack lo garantiza)
        self.user = self.scope["user"]

        if not self.user or not self.user.is_authenticated:
            logger.warning("Intento de conexión WebSocket sin autenticación")
            await self.close()
            return

        # Obtener empresa_id del usuario
        empresa_id = await self.get_empresa_id()

        if not empresa_id:
            logger.warning(
                f"Usuario {self.user.username} sin empresa asignada, cerrando conexión WebSocket"
            )
            await self.close()
            return

        # Grupo por empresa (broadcast) y por usuario (notificaciones dirigidas)
        self.group_name = f"empresa_{empresa_id}"
        self.user_group_name = f"usuario_{self.user.id}"

        # Obtener channel_layer explícitamente
        # Channels puede no inicializarlo automáticamente en algunos casos, así que lo obtenemos siempre
        channel_layer = getattr(self, "channel_layer", None)
        if not channel_layer:
            channel_layer = get_channel_layer()
            self.channel_layer = channel_layer
            logger.info(
                f"Channel layer obtenido manualmente: {type(channel_layer).__name__}"
            )
        else:
            logger.debug(
                f"Channel layer ya inicializado: {type(channel_layer).__name__}"
            )

        # Verificar que channel_layer esté configurado
        if not channel_layer:
            logger.error(
                "Channel layer no está configurado. Verificar CHANNEL_LAYERS en settings."
            )
            await self.close()
            return

        # Agregar al grupo usando el channel_layer obtenido
        try:
            await channel_layer.group_add(self.group_name, self.channel_name)
            await channel_layer.group_add(self.user_group_name, self.channel_name)
            logger.debug(
                f"Agregado a grupos {self.group_name} y {self.user_group_name}"
            )
        except AttributeError as e:
            logger.error(
                f"Error al agregar al grupo: {e}. "
                f"Channel layer: {channel_layer}, "
                f"Type: {type(channel_layer).__name__}"
            )
            await self.close()
            return
        except Exception as e:
            logger.error(f"Error inesperado al agregar al grupo: {e}", exc_info=True)
            await self.close()
            return

        # Aceptar la conexión
        await self.accept()

        logger.info(
            f"WebSocket conectado: usuario={self.user.username} (id={self.user.id}), "
            f"empresa_id={empresa_id}, grupos={self.group_name}+{self.user_group_name}"
        )

    async def disconnect(self, close_code):
        """
        Maneja la desconexión WebSocket.
        Remueve del grupo.
        """
        if hasattr(self, "group_name"):
            channel_layer = getattr(self, "channel_layer", None) or get_channel_layer()
            if channel_layer:
                await channel_layer.group_discard(self.group_name, self.channel_name)
                if hasattr(self, "user_group_name"):
                    await channel_layer.group_discard(
                        self.user_group_name, self.channel_name
                    )
                logger.info(
                    f"WebSocket desconectado: usuario={getattr(self, 'user', None) and self.user.username or 'N/A'}, "
                    f"grupo={self.group_name}, código={close_code}"
                )

    async def receive(self, text_data):
        """
        Maneja mensajes recibidos del cliente.
        Por ahora no se esperan mensajes del cliente, pero se puede extender.
        """
        try:
            data = json.loads(text_data)
            logger.debug(f"Mensaje recibido de WebSocket: {data}")
            # Por ahora no se procesan mensajes del cliente
        except json.JSONDecodeError:
            logger.warning(f"Mensaje WebSocket inválido: {text_data}")

    async def notificacion(self, event):
        """
        Maneja mensajes del tipo 'notificacion' enviados al grupo.
        Envía la notificación al cliente WebSocket.

        Formato esperado del evento:
        {
            "type": "notificacion",
            "titulo": "...",
            "mensaje": "...",
            "nivel": "success" | "error" | "warning" | "info"
        }
        """
        # Enviar mensaje al WebSocket
        await self.send(
            text_data=json.dumps(
                {
                    "type": "NOTIFICACION",
                    "titulo": event.get("titulo", "Notificación"),
                    "mensaje": event.get("mensaje", ""),
                    "nivel": event.get("nivel", "info"),
                    "codigo_error": event.get("codigo_error", ""),
                    "origen": event.get("origen", ""),
                    "documento_id": event.get("documento_id"),
                    "evento": event.get("evento", ""),
                    "job_id": event.get("job_id"),
                    "archivo_errores": event.get("archivo_errores"),
                }
            )
        )

        logger.info(
            "[NOTIFICACION] WS entregada a usuario=%s grupos=%s/%s: %s",
            getattr(getattr(self, "user", None), "id", "?"),
            getattr(self, "group_name", "?"),
            getattr(self, "user_group_name", "?"),
            event.get("titulo", "Sin título"),
        )

    async def datos_tercero(self, event):
        """
        Maneja mensajes del tipo 'datos_tercero' enviados al grupo.
        Envía los datos del tercero al cliente WebSocket para autocompletar el formulario.

        Formato esperado del evento:
        {
            "type": "datos_tercero",
            "peticion_id": int,
            "datos": {
                "primer_nombre": "...",
                "segundo_nombre": "...",
                "primer_apellido": "...",
                "segundo_apellido": "...",
                "descripcion": "...",
                "email": "...",
                "sexo": "...",
                "mensaje": "...",
                "nit": "...",
                "tipo_documento_id": int
            }
        }
        """
        # Enviar mensaje al WebSocket
        mensaje = {
            "type": "DATOS_TERCERO",
            "peticion_id": event.get("peticion_id"),
            "datos": event.get("datos", {}),
        }
        logger.info(
            f"[WEBSOCKET] Enviando DATOS_TERCERO - peticion_id={event.get('peticion_id')}, "
            f"datos_keys={list(event.get('datos', {}).keys())}"
        )
        await self.send(text_data=json.dumps(mensaje))

        logger.info(
            f"[WEBSOCKET] Datos de tercero enviados vía WebSocket exitosamente: "
            f"peticion_id={event.get('peticion_id')}"
        )

    async def resultado_pago(self, event):
        """
        Maneja mensajes del tipo 'resultado_pago' (Centro de pagos).
        El admin-back envía este evento vía endpoint interno tras el webhook de Wompi.
        Formato: type, transaccion_id, estado (PAGADA|CANCELADA|ERROR), titulo, mensaje.
        """
        mensaje = {
            "type": "RESULTADO_PAGO",
            "transaccion_id": event.get("transaccion_id"),
            "estado": event.get("estado", ""),
            "titulo": event.get("titulo", ""),
            "mensaje": event.get("mensaje", ""),
        }
        await self.send(text_data=json.dumps(mensaje))
        logger.info(
            "[WEBSOCKET] Resultado de pago enviado: transaccion_id=%s, estado=%s",
            event.get("transaccion_id"),
            event.get("estado"),
        )

    async def kds_comanda(self, event):
        """
        Comanda enviada al KDS (POS). Todas las pestañas conectadas de la empresa
        que escuchan este tipo pueden actualizar la grilla y mostrar aviso.
        """
        mensaje = {
            "type": "KDS_COMANDA",
            "documento_id": event.get("documento_id"),
            "prefijo": event.get("prefijo", ""),
            "numero_documento": event.get("numero_documento"),
            "items_nuevos_count": event.get("items_nuevos_count", 0),
            "usuario_comando": event.get("usuario_comando", ""),
            "documento_item_ids_nuevos": event.get("documento_item_ids_nuevos") or [],
        }
        await self.send(text_data=json.dumps(mensaje))
        logger.debug(
            "[WEBSOCKET] KDS_COMANDA enviado: documento_id=%s",
            event.get("documento_id"),
        )

    async def kds_item_estado(self, event):
        """
        Línea KDS marcada como lista o vuelta a pendiente.
        """
        mensaje = {
            "type": "KDS_ITEM_ESTADO",
            "documento_id": event.get("documento_id"),
            "documento_item_id": event.get("documento_item_id"),
            "estado_preparacion": event.get("estado_preparacion"),
            "prefijo": event.get("prefijo", ""),
            "numero_documento": event.get("numero_documento"),
            "usuario": event.get("usuario", ""),
        }
        await self.send(text_data=json.dumps(mensaje))
        logger.debug(
            "[WEBSOCKET] KDS_ITEM_ESTADO enviado: documento_id=%s item_id=%s",
            event.get("documento_id"),
            event.get("documento_item_id"),
        )

    async def kds_items_estado_bulk(self, event):
        """Varias líneas KDS marcadas listas/pendientes en una sola operación."""
        mensaje = {
            "type": "KDS_ITEMS_ESTADO_BULK",
            "documento_id": event.get("documento_id"),
            "documento_item_ids": event.get("documento_item_ids") or [],
            "estado_preparacion": event.get("estado_preparacion"),
            "prefijo": event.get("prefijo", ""),
            "numero_documento": event.get("numero_documento"),
            "usuario": event.get("usuario", ""),
        }
        await self.send(text_data=json.dumps(mensaje))
        logger.debug(
            "[WEBSOCKET] KDS_ITEMS_ESTADO_BULK enviado: documento_id=%s items=%s",
            event.get("documento_id"),
            len(mensaje["documento_item_ids"]),
        )

    async def kds_item_eliminado(self, event):
        """
        Línea que estaba en KDS fue eliminada del documento; aviso persistente en UI.
        """
        mensaje = {
            "type": "KDS_ITEM_ELIMINADO",
            "documento_id": event.get("documento_id"),
            "prefijo": event.get("prefijo", ""),
            "numero_documento": event.get("numero_documento"),
            "eliminado_id": event.get("eliminado_id"),
            "producto_cod": event.get("producto_cod", ""),
            "producto_desc": event.get("producto_desc", ""),
            "cantidad": event.get("cantidad", ""),
            "observaciones": event.get("observaciones", ""),
        }
        await self.send(text_data=json.dumps(mensaje))
        logger.debug(
            "[WEBSOCKET] KDS_ITEM_ELIMINADO enviado: documento_id=%s",
            event.get("documento_id"),
        )

    async def qr_new_order(self, event):
        """Pedido QR confirmado por un cliente."""
        mensaje = {
            "type": "QR_NEW_ORDER",
            "documento_id": event.get("documento_id"),
            "mesa_id": event.get("mesa_id"),
            "mesa_nombre": event.get("mesa_nombre", ""),
            "timestamp": event.get("timestamp", ""),
            "pending_review": event.get("pending_review", True),
            "items_count": event.get("items_count", 0),
            "qr_pagado": bool(event.get("qr_pagado", False)),
        }
        await self.send(text_data=json.dumps(mensaje))
        logger.debug(
            "[WEBSOCKET] QR_NEW_ORDER mesa_id=%s documento_id=%s",
            event.get("mesa_id"),
            event.get("documento_id"),
        )

    async def qr_table_updated(self, event):
        """Cambio de estado de mesa (p. ej. pedido QR pendiente / pagado)."""
        mensaje = {
            "type": "QR_TABLE_UPDATED",
            "mesa_id": event.get("mesa_id"),
            "mesa_nombre": event.get("mesa_nombre", ""),
            "documento_id": event.get("documento_id"),
            "timestamp": event.get("timestamp", ""),
            "pending_review": event.get("pending_review", False),
            "qr_pagado": bool(event.get("qr_pagado", False)),
        }
        await self.send(text_data=json.dumps(mensaje))

    async def kds_documento_anulado(self, event):
        """
        Documento POS anulado con líneas registradas en KDS.
        El front debe refrescar pedidos y mostrar el estado cancelada.
        """
        mensaje = {
            "type": "KDS_DOCUMENTO_ANULADO",
            "documento_id": event.get("documento_id"),
            "prefijo": event.get("prefijo", ""),
            "numero_documento": event.get("numero_documento"),
            "usuario": event.get("usuario", ""),
        }
        await self.send(text_data=json.dumps(mensaje))
        logger.debug(
            "[WEBSOCKET] KDS_DOCUMENTO_ANULADO enviado: documento_id=%s",
            event.get("documento_id"),
        )

    @database_sync_to_async
    def get_empresa_id(self):
        """
        Obtiene el empresa_id del usuario autenticado.
        Usa la relación ForeignKey empresa del modelo User.
        """
        try:
            if hasattr(self.user, "empresa") and self.user.empresa:
                return self.user.empresa.id
            return None
        except Exception as e:
            logger.error(f"Error al obtener empresa_id del usuario: {e}")
            return None
