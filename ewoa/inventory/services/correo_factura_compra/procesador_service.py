"""Procesamiento de correos nuevos para facturas de compra."""

from __future__ import annotations

import logging

from django.core.cache import cache
from django.utils import timezone

from ewoa.inventory.models.correo_factura_compra import (
    CorreoFacturaCompraConfig,
    CorreoFacturaCompraLog,
    EstadoConexionCorreoChoices,
    EstadoCorreoFacturaLogChoices,
)
from ewoa.inventory.services.correo_factura_compra.audit_mensajes import (
    mensaje_error_procesamiento,
)
from ewoa.inventory.services.correo_factura_compra.config_service import (
    CorreoFacturaCompraConfigService,
)
from ewoa.inventory.services.correo_factura_compra.detector import CorreoFacturaDetector
from ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service import (
    FacturaDesdeCorreoService,
)
from ewoa.inventory.services.correo_factura_compra.inbox_service import (
    CorreoInboxService,
)
from ewoa.inventory.services.factura_ocr_admin_config_service import (
    FacturaOcrAdminConfigService,
)

logger = logging.getLogger(__name__)

_LOCK_TTL_SECONDS = 300


class CorreoFacturaProcesadorService:
    @staticmethod
    def _lock_tenant(empresa_id: int) -> bool:
        return cache.add(
            f"correo_fc_procesar:{empresa_id}", "1", timeout=_LOCK_TTL_SECONDS
        )

    @staticmethod
    def _unlock_tenant(empresa_id: int) -> None:
        cache.delete(f"correo_fc_procesar:{empresa_id}")

    @staticmethod
    def _marcar_leido_seguro(config: CorreoFacturaCompraConfig, uid: str) -> None:
        if not uid:
            return
        try:
            CorreoInboxService.marcar_leido(config, uid)
        except Exception as exc:
            logger.warning("No se pudo marcar leído uid=%s: %s", uid, exc)

    @staticmethod
    def procesar_tenant(*, empresa_id: int, user) -> dict:
        if not CorreoFacturaProcesadorService._lock_tenant(empresa_id):
            logger.info("Correo FC: proceso en curso empresa=%s", empresa_id)
            return {"procesados": 0, "descartados": 0, "errores": 0}

        try:
            return CorreoFacturaProcesadorService._procesar_tenant_interno(
                empresa_id=empresa_id,
                user=user,
            )
        finally:
            CorreoFacturaProcesadorService._unlock_tenant(empresa_id)

    @staticmethod
    def _procesar_tenant_interno(*, empresa_id: int, user) -> dict:
        config = (
            CorreoFacturaCompraConfig.objects.filter(activo=True)
            .order_by("-id")
            .first()
        )
        if not config:
            return {"procesados": 0, "descartados": 0, "errores": 0}

        ocr = FacturaOcrAdminConfigService.obtener_config_para_empresa(empresa_id)
        if not ocr.activo:
            logger.info("Factura OCR inactivo empresa=%s", empresa_id)
            return {"procesados": 0, "descartados": 0, "errores": 0}

        resumen = {"procesados": 0, "descartados": 0, "errores": 0}
        try:
            correos = CorreoInboxService.listar_nuevos(config)
        except Exception as exc:
            config.estado_conexion = EstadoConexionCorreoChoices.ERROR
            config.ultimo_error = str(exc)
            config.save(update_fields=["estado_conexion", "ultimo_error"])
            raise

        for correo in correos:
            if CorreoFacturaCompraLog.objects.filter(
                message_id=correo.message_id
            ).exists():
                CorreoFacturaProcesadorService._marcar_leido_seguro(config, correo.uid)
                continue

            try:
                procesar, motivo, adjunto = CorreoFacturaDetector.evaluar_correo(correo)
            except Exception as exc:
                logger.exception("Error evaluando correo %s", correo.message_id)
                CorreoFacturaCompraConfigService.registrar_log(
                    message_id=correo.message_id,
                    remitente=correo.remitente,
                    asunto=correo.asunto,
                    fecha_correo=correo.fecha,
                    estado=EstadoCorreoFacturaLogChoices.ERROR,
                    error_detalle=mensaje_error_procesamiento(exc),
                )
                resumen["errores"] += 1
                CorreoFacturaProcesadorService._marcar_leido_seguro(config, correo.uid)
                continue

            if not procesar or not adjunto:
                motivo_descarte = motivo or "sin_adjunto_valido"
                if CorreoFacturaDetector.descarte_requiere_auditoria(motivo_descarte):
                    CorreoFacturaCompraConfigService.registrar_log(
                        message_id=correo.message_id,
                        remitente=correo.remitente,
                        asunto=correo.asunto,
                        fecha_correo=correo.fecha,
                        estado=EstadoCorreoFacturaLogChoices.DESCARTADO,
                        motivo_descarte=motivo_descarte,
                    )
                resumen["descartados"] += 1
                CorreoFacturaProcesadorService._marcar_leido_seguro(config, correo.uid)
                continue

            try:
                documento = FacturaDesdeCorreoService.procesar_adjunto(
                    config=config,
                    adjunto=adjunto,
                    message_id=correo.message_id,
                    empresa_id=empresa_id,
                    fecha_correo=correo.fecha,
                )
                estado = (
                    EstadoCorreoFacturaLogChoices.REVISION_MANUAL
                    if documento.requiere_revision_correo
                    else EstadoCorreoFacturaLogChoices.PROCESADO
                )
                CorreoFacturaCompraConfigService.registrar_log(
                    message_id=correo.message_id,
                    remitente=correo.remitente,
                    asunto=correo.asunto,
                    fecha_correo=correo.fecha,
                    estado=estado,
                    documento_id=documento.id,
                    adjunto_nombre=adjunto.nombre,
                    adjunto_tipo=adjunto.content_type,
                )
                resumen["procesados"] += 1
            except Exception as exc:
                logger.exception("Error procesando correo %s", correo.message_id)
                CorreoFacturaCompraConfigService.registrar_log(
                    message_id=correo.message_id,
                    remitente=correo.remitente,
                    asunto=correo.asunto,
                    fecha_correo=correo.fecha,
                    estado=EstadoCorreoFacturaLogChoices.ERROR,
                    error_detalle=mensaje_error_procesamiento(
                        exc,
                        adjunto_nombre=adjunto.nombre,
                    ),
                    adjunto_nombre=adjunto.nombre,
                    adjunto_tipo=adjunto.content_type,
                )
                resumen["errores"] += 1
                continue

            CorreoFacturaProcesadorService._marcar_leido_seguro(config, correo.uid)

        config.estado_conexion = EstadoConexionCorreoChoices.CONECTADO
        config.ultima_sincronizacion_at = timezone.now()
        config.ultimo_error = ""
        config.save(
            update_fields=[
                "estado_conexion",
                "ultima_sincronizacion_at",
                "ultimo_error",
                "ultimo_uid_procesado",
            ]
        )
        return resumen
