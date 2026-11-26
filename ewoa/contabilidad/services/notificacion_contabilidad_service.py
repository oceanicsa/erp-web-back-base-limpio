"""
Notificaciones al usuario cuando queda pendiente de contabilización o termina el proceso.

El aviso dirigido prioriza ``usuario_disparador_id`` (sesión que pagó/cerró/creó el recibo)
y, si falta, ``documento.usuario`` / ``recibo.usuario`` / ``egreso.usuario``.
Siempre se mantiene el broadcast por empresa (KDS, Faclatam y otros WS de empresa).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ewoa.contabilidad.constants.eventos_contabilidad import (
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_POS,
)
from ewoa.core.services.notification_service import (
    enviar_notificacion_empresa,
    enviar_notificacion_usuario,
)
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.inventory.models.documentos import Documento
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

logger = logging.getLogger(__name__)

_ETIQUETA_ORIGEN = {
    ORIGEN_INVENTORY: "Inventario",
    ORIGEN_CXC: "CxC",
    ORIGEN_CXP: "CxP",
    ORIGEN_POS: "POS",
}


@dataclass(frozen=True)
class ContextoDocumentoNotificacion:
    referencia: str
    usuario_id: int | None


def _contexto_documento(
    origen: str,
    documento_id: int,
    db_alias: str | None,
) -> ContextoDocumentoNotificacion:
    qs_kwargs = {"pk": documento_id}
    if origen == ORIGEN_INVENTORY:
        qs = Documento.objects
        if db_alias:
            qs = qs.using(db_alias)
        doc = (
            qs.filter(**qs_kwargs)
            .select_related("tipo_de_documento")
            .only(
                "prefijo",
                "numero_documento",
                "usuario_id",
                "tipo_de_documento__codigo",
            )
            .first()
        )
        if doc is None:
            return ContextoDocumentoNotificacion(
                referencia=f"documento #{documento_id}",
                usuario_id=None,
            )
        codigo = doc.tipo_de_documento.codigo if doc.tipo_de_documento_id else ""
        referencia = f"{codigo} {doc.prefijo}-{doc.numero_documento}".strip()
        return ContextoDocumentoNotificacion(
            referencia=referencia,
            usuario_id=doc.usuario_id,
        )

    if origen == ORIGEN_CXC:
        qs = ReciboCaja.objects
        if db_alias:
            qs = qs.using(db_alias)
        recibo = (
            qs.filter(**qs_kwargs)
            .select_related("bodega")
            .only(
                "numero_recibo",
                "tipo_documento_recibo",
                "usuario_id",
                "bodega__prefijo",
            )
            .first()
        )
        if recibo is None:
            return ContextoDocumentoNotificacion(
                referencia=f"recibo #{documento_id}",
                usuario_id=None,
            )
        prefijo = recibo.bodega.prefijo if recibo.bodega_id else ""
        referencia = (
            f"{prefijo}-{recibo.tipo_documento_recibo}-{recibo.numero_recibo}".strip(
                "-"
            )
        )
        return ContextoDocumentoNotificacion(
            referencia=referencia,
            usuario_id=recibo.usuario_id,
        )

    if origen == ORIGEN_CXP:
        qs = EgresoPago.objects
        if db_alias:
            qs = qs.using(db_alias)
        egreso = (
            qs.filter(**qs_kwargs)
            .only("numero_egreso", "tipo_documento_egreso", "usuario_id")
            .first()
        )
        if egreso is None:
            return ContextoDocumentoNotificacion(
                referencia=f"egreso #{documento_id}",
                usuario_id=None,
            )
        return ContextoDocumentoNotificacion(
            referencia=f"{egreso.tipo_documento_egreso}-{egreso.numero_egreso}",
            usuario_id=egreso.usuario_id,
        )

    if origen == ORIGEN_POS:
        recibo_ingreso = (
            PosReciboIngreso.objects.using(db_alias).filter(**qs_kwargs).first()
            if db_alias
            else PosReciboIngreso.objects.filter(**qs_kwargs).first()
        )
        if recibo_ingreso is not None:
            prefijo = recibo_ingreso.bodega.prefijo if recibo_ingreso.bodega_id else ""
            referencia = f"{prefijo}-ingreso-{recibo_ingreso.numero}".strip("-")
            return ContextoDocumentoNotificacion(
                referencia=referencia,
                usuario_id=recibo_ingreso.usuario_id,
            )
        recibo_egreso = (
            PosReciboEgreso.objects.using(db_alias).filter(**qs_kwargs).first()
            if db_alias
            else PosReciboEgreso.objects.filter(**qs_kwargs).first()
        )
        if recibo_egreso is not None:
            prefijo = recibo_egreso.bodega.prefijo if recibo_egreso.bodega_id else ""
            referencia = f"{prefijo}-egreso-{recibo_egreso.numero}".strip("-")
            return ContextoDocumentoNotificacion(
                referencia=referencia,
                usuario_id=recibo_egreso.usuario_id,
            )
        return ContextoDocumentoNotificacion(
            referencia=f"recibo POS #{documento_id}",
            usuario_id=None,
        )

    return ContextoDocumentoNotificacion(
        referencia=f"documento #{documento_id}",
        usuario_id=None,
    )


def _resolver_usuario_notificacion(
    *,
    origen: str,
    documento_id: int,
    db_alias: str | None,
    usuario_disparador_id: int | None = None,
) -> tuple[ContextoDocumentoNotificacion, int | None]:
    ctx = _contexto_documento(origen, documento_id, db_alias)
    usuario_id = usuario_disparador_id or ctx.usuario_id
    return ctx, usuario_id


def _enviar_notificaciones_contabilidad(
    *,
    empresa_id: int,
    origen: str,
    documento_id: int,
    db_alias: str | None,
    titulo: str,
    mensaje: str,
    nivel: str,
    evento: str,
    usuario_disparador_id: int | None = None,
    codigo_error: str = "",
    **metadata,
) -> None:
    if not empresa_id or not documento_id:
        return

    ctx, usuario_id = _resolver_usuario_notificacion(
        origen=origen,
        documento_id=documento_id,
        db_alias=db_alias,
        usuario_disparador_id=usuario_disparador_id,
    )

    try:
        if usuario_id:
            enviar_notificacion_usuario(
                usuario_id,
                titulo,
                mensaje,
                nivel=nivel,
                codigo_error=codigo_error,
                origen=origen,
                documento_id=documento_id,
                evento=evento,
                **metadata,
            )
        else:
            logger.warning(
                "[CTB_NOTIF] Sin usuario destino origen=%s id=%s; "
                "solo broadcast empresa",
                origen,
                documento_id,
            )

        enviar_notificacion_empresa(
            empresa_id,
            titulo,
            mensaje,
            nivel=nivel,
            codigo_error=codigo_error,
            origen=origen,
            documento_id=documento_id,
            evento=evento,
            **metadata,
        )
    except Exception:
        logger.exception(
            "[CTB_NOTIF] Error enviando notificación origen=%s doc=%s usuario=%s",
            origen,
            documento_id,
            usuario_id,
        )


def notificar_pendiente_contabilidad(
    *,
    empresa_id: int,
    origen: str,
    documento_id: int,
    codigo_error: str,
    mensaje_error: str,
    db_alias: str | None = None,
    usuario_disparador_id: int | None = None,
) -> None:
    """
    Avisa por WebSocket que quedó en ``PENDIENTE_CONTABILIDAD``.
    """
    modulo = _ETIQUETA_ORIGEN.get(origen, origen or "documento")
    ctx, _ = _resolver_usuario_notificacion(
        origen=origen,
        documento_id=documento_id,
        db_alias=db_alias,
        usuario_disparador_id=usuario_disparador_id,
    )
    titulo = f"Pendiente de contabilidad ({codigo_error})"
    mensaje = f"{modulo} {ctx.referencia}: {mensaje_error}"

    _enviar_notificaciones_contabilidad(
        empresa_id=empresa_id,
        origen=origen,
        documento_id=documento_id,
        db_alias=db_alias,
        titulo=titulo,
        mensaje=mensaje,
        nivel="warning",
        evento="contabilidad_pendiente",
        usuario_disparador_id=usuario_disparador_id,
        codigo_error=codigo_error,
    )


def notificar_contabilizacion_exitosa(
    *,
    empresa_id: int,
    origen: str,
    documento_id: int,
    documento_ct_id: int | None = None,
    db_alias: str | None = None,
    usuario_disparador_id: int | None = None,
) -> None:
    """
    Avisa por WebSocket que la contabilización terminó bien.
    """
    modulo = _ETIQUETA_ORIGEN.get(origen, origen or "documento")
    ctx, _ = _resolver_usuario_notificacion(
        origen=origen,
        documento_id=documento_id,
        db_alias=db_alias,
        usuario_disparador_id=usuario_disparador_id,
    )
    titulo = "Contabilización exitosa"
    detalle_ct = f" Comprobante contable #{documento_ct_id}." if documento_ct_id else ""
    mensaje = f"{modulo} {ctx.referencia}: contabilizado correctamente.{detalle_ct}"

    _enviar_notificaciones_contabilidad(
        empresa_id=empresa_id,
        origen=origen,
        documento_id=documento_id,
        db_alias=db_alias,
        titulo=titulo,
        mensaje=mensaje,
        nivel="success",
        evento="contabilidad_exitosa",
        usuario_disparador_id=usuario_disparador_id,
    )


def notificar_fallo_encolado_contabilidad(
    *,
    empresa_id: int,
    origen: str,
    documento_id: int,
    error: str,
    evento_cola_id: int | None = None,
    db_alias: str | None = None,
    usuario_disparador_id: int | None = None,
) -> None:
    """
    Avisa que no se pudo encolar la contabilización.

    El movimiento de negocio (pagar, cerrar, crear recibo) ya terminó; el error
    quedó en ``EventoCola`` para reintento desde contabilidad.
    """
    modulo = _ETIQUETA_ORIGEN.get(origen, origen or "documento")
    ctx, _ = _resolver_usuario_notificacion(
        origen=origen,
        documento_id=documento_id,
        db_alias=db_alias,
        usuario_disparador_id=usuario_disparador_id,
    )
    titulo = "Contabilización no encolada"
    detalle_evento = f" Evento cola #{evento_cola_id}." if evento_cola_id else ""
    mensaje = (
        f"{modulo} {ctx.referencia}: no se pudo encolar para contabilizar "
        f"({error}).{detalle_evento} "
        "Revise eventos de cola o reintente la publicación."
    )

    _enviar_notificaciones_contabilidad(
        empresa_id=empresa_id,
        origen=origen,
        documento_id=documento_id,
        db_alias=db_alias,
        titulo=titulo,
        mensaje=mensaje,
        nivel="warning",
        evento="contabilidad_encolado_fallido",
        usuario_disparador_id=usuario_disparador_id,
    )
