"""
Servicio para enviar notificaciones en tiempo real vía WebSocket.
"""

import logging
from typing import Optional

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

logger = logging.getLogger(__name__)


def enviar_notificacion_empresa(
    empresa_id: int,
    titulo: str,
    mensaje: str,
    nivel: str = "info",
    **metadata,
) -> None:
    """
    Envía una notificación a todos los usuarios conectados de una empresa.

    Args:
        empresa_id: ID de la empresa
        titulo: Título de la notificación
        mensaje: Mensaje de la notificación
        nivel: Nivel de la notificación ('success', 'error', 'warning', 'info')

    Returns:
        None
    """
    try:
        logger.info(
            f"[NOTIFICACION] Intentando enviar notificación - empresa_id={empresa_id}, titulo={titulo}, nivel={nivel}"
        )

        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning(
                "[NOTIFICACION] Channel layer no configurado, no se puede enviar notificación"
            )
            return

        grupo = f"empresa_{empresa_id}"

        logger.info(f"[NOTIFICACION] Enviando al grupo {grupo}")

        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "notificacion",
                "titulo": titulo,
                "mensaje": mensaje,
                "nivel": nivel,
                **metadata,
            },
        )
        print(
            f"[WEBSOCKET] Notificación enviada - empresa_id={empresa_id}, grupo={grupo}, "
            f"titulo={titulo!r}, nivel={nivel}"
        )
        logger.info(
            f"[NOTIFICACION] Notificación enviada exitosamente al grupo {grupo}: {titulo}"
        )
    except Exception as e:
        logger.error(
            f"[NOTIFICACION] Error al enviar notificación a empresa {empresa_id}: {str(e)}",
            exc_info=True,
        )


def enviar_notificacion_usuario(
    user_id: int,
    titulo: str,
    mensaje: str,
    nivel: str = "info",
    **metadata,
) -> None:
    """
    Envía una notificación solo al usuario conectado indicado (grupo ``usuario_{id}``).
    Usa el mismo handler WebSocket ``notificacion`` → tipo ``NOTIFICACION`` en el front.
    """
    if not user_id:
        return
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning(
                "[NOTIFICACION] Channel layer no configurado, no se puede enviar al usuario"
            )
            return

        grupo = f"usuario_{user_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "notificacion",
                "titulo": titulo,
                "mensaje": mensaje,
                "nivel": nivel,
                **metadata,
            },
        )
        logger.info(
            "[NOTIFICACION] Notificación enviada al usuario %s (grupo %s): %s",
            user_id,
            grupo,
            titulo,
        )
    except Exception as e:
        logger.error(
            "[NOTIFICACION] Error al enviar notificación al usuario %s: %s",
            user_id,
            str(e),
            exc_info=True,
        )


def enviar_resultado_pago_empresa(
    empresa_id: int,
    transaccion_id: int,
    estado: str,
    titulo: Optional[str] = None,
    mensaje: Optional[str] = None,
) -> None:
    """
    Envía el resultado de un pago (Centro de pagos) al grupo WebSocket de la empresa.
    El admin-back llama a un endpoint interno que usa esta función tras el webhook de Wompi.

    Args:
        empresa_id: ID de la empresa (suscriptor_empresa_id en admin = empresa_id en ERP).
        transaccion_id: ID de TransaccionPago.
        estado: "PAGADA" | "CANCELADA" | "ERROR".
        titulo: Título opcional para notificación.
        mensaje: Mensaje opcional para notificación.
    """
    try:
        logger.info(
            "[RESULTADO_PAGO] Enviando resultado pago - empresa_id=%s, transaccion_id=%s, estado=%s",
            empresa_id,
            transaccion_id,
            estado,
        )
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning(
                "[RESULTADO_PAGO] Channel layer no configurado, no se puede enviar"
            )
            return

        grupo = f"empresa_{empresa_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "resultado_pago",
                "transaccion_id": transaccion_id,
                "estado": estado,
                "titulo": titulo or "",
                "mensaje": mensaje or "",
            },
        )
        logger.info("[RESULTADO_PAGO] Resultado de pago enviado al grupo %s", grupo)
    except Exception as e:
        logger.error(
            "[RESULTADO_PAGO] Error al enviar a empresa %s: %s",
            empresa_id,
            str(e),
            exc_info=True,
        )


def enviar_kds_comanda_empresa(
    empresa_id: int,
    *,
    documento_id: int,
    prefijo: str,
    numero_documento: int,
    items_nuevos_count: int,
    usuario_comando: str = "",
    documento_item_ids_nuevos: list | None = None,
) -> None:
    """
    Notifica a todos los WebSockets de la empresa que hubo una comanda KDS.

    El front del KDS debe escuchar el tipo ``KDS_COMANDA`` y refrescar pedidos.
    ``documento_item_ids_nuevos``: IDs de líneas recién registradas en KDS cuando
    el documento ya tenía ``DocumentoKds`` (comanda adicional al mismo pedido).
    """
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning(
                "[KDS_COMANDA] Channel layer no configurado, no se puede enviar"
            )
            return

        ids_nuevos = list(documento_item_ids_nuevos or [])
        grupo = f"empresa_{empresa_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "kds_comanda",
                "documento_id": documento_id,
                "prefijo": prefijo or "",
                "numero_documento": numero_documento,
                "items_nuevos_count": items_nuevos_count,
                "usuario_comando": usuario_comando or "",
                "documento_item_ids_nuevos": ids_nuevos,
            },
        )
        logger.info(
            "[KDS_COMANDA] Evento enviado al grupo %s documento_id=%s líneas_nuevas=%s ids=%s",
            grupo,
            documento_id,
            items_nuevos_count,
            ids_nuevos,
        )
    except Exception as e:
        logger.error(
            "[KDS_COMANDA] Error al enviar a empresa %s: %s",
            empresa_id,
            str(e),
            exc_info=True,
        )


def enviar_kds_item_estado_empresa(
    empresa_id: int,
    *,
    documento_id: int,
    documento_item_id: int,
    estado_preparacion: int,
    prefijo: str,
    numero_documento: int,
    usuario: str = "",
) -> None:
    """
    Notifica que una línea KDS cambió de pendiente ↔ listo.
    El front escucha ``KDS_ITEM_ESTADO`` y refresca pedidos.
    """
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning(
                "[KDS_ITEM_ESTADO] Channel layer no configurado, no se puede enviar"
            )
            return

        grupo = f"empresa_{empresa_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "kds_item_estado",
                "documento_id": documento_id,
                "documento_item_id": documento_item_id,
                "estado_preparacion": estado_preparacion,
                "prefijo": prefijo or "",
                "numero_documento": numero_documento,
                "usuario": usuario or "",
            },
        )
        logger.info(
            "[KDS_ITEM_ESTADO] documento_id=%s item_id=%s estado=%s grupo=%s",
            documento_id,
            documento_item_id,
            estado_preparacion,
            grupo,
        )
    except Exception as e:
        logger.error(
            "[KDS_ITEM_ESTADO] Error al enviar a empresa %s: %s",
            empresa_id,
            str(e),
            exc_info=True,
        )


def enviar_kds_items_estado_bulk_empresa(
    empresa_id: int,
    *,
    documento_id: int,
    documento_item_ids: list[int],
    estado_preparacion: int,
    prefijo: str,
    numero_documento: int,
    usuario: str = "",
) -> None:
    """
    Notifica en un solo mensaje WS que varias líneas KDS cambiaron de estado.
    El front escucha ``KDS_ITEMS_ESTADO_BULK`` y refresca pedidos una vez.
    """
    if not documento_item_ids:
        return
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning(
                "[KDS_ITEMS_ESTADO_BULK] Channel layer no configurado, no se puede enviar"
            )
            return

        grupo = f"empresa_{empresa_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "kds_items_estado_bulk",
                "documento_id": documento_id,
                "documento_item_ids": documento_item_ids,
                "estado_preparacion": estado_preparacion,
                "prefijo": prefijo or "",
                "numero_documento": numero_documento,
                "usuario": usuario or "",
            },
        )
        logger.info(
            "[KDS_ITEMS_ESTADO_BULK] documento_id=%s items=%s estado=%s grupo=%s",
            documento_id,
            len(documento_item_ids),
            estado_preparacion,
            grupo,
        )
    except Exception as e:
        logger.error(
            "[KDS_ITEMS_ESTADO_BULK] Error al enviar a empresa %s: %s",
            empresa_id,
            str(e),
            exc_info=True,
        )


def enviar_kds_item_eliminado_empresa(
    empresa_id: int,
    *,
    documento_id: int,
    prefijo: str,
    numero_documento: int,
    eliminado_id: int,
    producto_cod: str,
    producto_desc: str,
    cantidad: str,
    observaciones: str,
) -> None:
    """
    Línea comandada eliminada del pedido. El front escucha ``KDS_ITEM_ELIMINADO``.
    """
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning(
                "[KDS_ITEM_ELIMINADO] Channel layer no configurado, no se puede enviar"
            )
            return

        grupo = f"empresa_{empresa_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "kds_item_eliminado",
                "documento_id": documento_id,
                "prefijo": prefijo or "",
                "numero_documento": numero_documento,
                "eliminado_id": eliminado_id,
                "producto_cod": producto_cod or "",
                "producto_desc": producto_desc or "",
                "cantidad": cantidad or "",
                "observaciones": observaciones or "",
            },
        )
        logger.info(
            "[KDS_ITEM_ELIMINADO] documento_id=%s eliminado_id=%s grupo=%s",
            documento_id,
            eliminado_id,
            grupo,
        )
    except Exception as e:
        logger.error(
            "[KDS_ITEM_ELIMINADO] Error al enviar a empresa %s: %s",
            empresa_id,
            str(e),
            exc_info=True,
        )


def enviar_kds_documento_anulado_empresa(
    empresa_id: int,
    *,
    documento_id: int,
    prefijo: str,
    numero_documento: int,
    usuario: str = "",
) -> None:
    """
    Notifica que un documento POS fue anulado y debe refrescarse la grilla KDS.

    El front escucha ``KDS_DOCUMENTO_ANULADO`` y refresca pedidos.
    """
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning(
                "[KDS_DOCUMENTO_ANULADO] Channel layer no configurado, no se puede enviar"
            )
            return

        grupo = f"empresa_{empresa_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "kds_documento_anulado",
                "documento_id": documento_id,
                "prefijo": prefijo or "",
                "numero_documento": numero_documento,
                "usuario": usuario or "",
            },
        )
        logger.info(
            "[KDS_DOCUMENTO_ANULADO] Evento enviado al grupo %s documento_id=%s",
            grupo,
            documento_id,
        )
    except Exception as e:
        logger.error(
            "[KDS_DOCUMENTO_ANULADO] Error al enviar a empresa %s: %s",
            empresa_id,
            str(e),
            exc_info=True,
        )


def enviar_qr_new_order_empresa(
    empresa_id: int,
    *,
    documento_id: int,
    mesa_id: int,
    mesa_nombre: str,
    pending_review: bool = True,
    items_count: int = 0,
    qr_pagado: bool = False,
) -> None:
    """Notifica al Touch POS que llegó un pedido QR nuevo."""
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning("[QR_NEW_ORDER] Channel layer no configurado")
            return

        grupo = f"empresa_{empresa_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "qr_new_order",
                "documento_id": documento_id,
                "mesa_id": mesa_id,
                "mesa_nombre": mesa_nombre or "",
                "timestamp": timezone.now().isoformat(),
                "pending_review": pending_review,
                "items_count": items_count,
                "qr_pagado": bool(qr_pagado),
            },
        )
        logger.info(
            "[QR_NEW_ORDER] empresa=%s documento=%s mesa=%s",
            empresa_id,
            documento_id,
            mesa_id,
        )
    except Exception as e:
        logger.error(
            "[QR_NEW_ORDER] Error empresa %s: %s", empresa_id, e, exc_info=True
        )


def enviar_qr_table_updated_empresa(
    empresa_id: int,
    *,
    mesa_id: int,
    mesa_nombre: str,
    documento_id: int | None = None,
    pending_review: bool = False,
    qr_pagado: bool = False,
) -> None:
    """Actualiza estado visual de mesa en Touch (color / badge)."""
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            logger.warning("[QR_TABLE_UPDATED] Channel layer no configurado")
            return

        grupo = f"empresa_{empresa_id}"
        async_to_sync(channel_layer.group_send)(
            grupo,
            {
                "type": "qr_table_updated",
                "mesa_id": mesa_id,
                "mesa_nombre": mesa_nombre or "",
                "documento_id": documento_id,
                "timestamp": timezone.now().isoformat(),
                "pending_review": pending_review,
                "qr_pagado": bool(qr_pagado),
            },
        )
    except Exception as e:
        logger.error(
            "[QR_TABLE_UPDATED] Error empresa %s: %s", empresa_id, e, exc_info=True
        )
