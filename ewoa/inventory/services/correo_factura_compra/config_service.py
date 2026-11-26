"""CRUD y operaciones de configuración del buzón de facturas."""

from __future__ import annotations
from django.utils.translation import gettext as _

from typing import Any, Dict, Optional

from django.utils import timezone

from ewoa.inventory.models.correo_factura_compra import (
    CorreoFacturaCompraConfig,
    CorreoFacturaCompraLog,
    EstadoConexionCorreoChoices,
    EstadoCorreoFacturaLogChoices,
    TipoConexionCorreoChoices,
)
from ewoa.inventory.services.correo_factura_compra.catalog_sync import (
    sync_correo_fc_buzon_desde_tenant,
)
from ewoa.inventory.services.correo_factura_compra.inbox_service import (
    CorreoInboxService,
)


class CorreoFacturaCompraConfigError(Exception):
    def __init__(self, mensaje: str, status_code: int = 400):
        self.mensaje = mensaje
        self.status_code = status_code
        super().__init__(mensaje)


class CorreoFacturaCompraConfigService:
    @staticmethod
    def obtener_o_crear() -> CorreoFacturaCompraConfig:
        config = CorreoFacturaCompraConfig.objects.order_by("-id").first()
        if config:
            return config
        return CorreoFacturaCompraConfig.objects.create()

    @staticmethod
    def desactivar_otros(excluir_id: Optional[int] = None) -> None:
        qs = CorreoFacturaCompraConfig.objects.filter(activo=True)
        if excluir_id:
            qs = qs.exclude(pk=excluir_id)
        qs.update(activo=False)

    @staticmethod
    def serializar_publico(config: CorreoFacturaCompraConfig) -> Dict[str, Any]:
        return {
            "id": config.id,
            "tipo_conexion": config.tipo_conexion,
            "email": config.email,
            "activo": config.activo,
            "imap_host": config.imap_host,
            "imap_port": config.imap_port,
            "imap_use_ssl": config.imap_use_ssl,
            "tipo_documento_id": config.tipo_documento_id,
            "estado_conexion": config.estado_conexion,
            "ultimo_error": config.ultimo_error,
            "ultima_sincronizacion_at": config.ultima_sincronizacion_at,
            "tiene_credenciales": bool(config.credenciales_cifradas),
        }

    @staticmethod
    def guardar_imap(data: Dict[str, Any]) -> CorreoFacturaCompraConfig:
        config = CorreoFacturaCompraConfigService.obtener_o_crear()
        CorreoFacturaCompraConfigService.desactivar_otros(excluir_id=config.id)
        config.tipo_conexion = TipoConexionCorreoChoices.IMAP
        config.email = (data.get("email") or "").strip()
        config.imap_host = (data.get("imap_host") or "imap.gmail.com").strip()
        config.imap_port = int(data.get("imap_port") or 993)
        config.imap_use_ssl = bool(data.get("imap_use_ssl", True))
        password = data.get("password")
        if password:
            config.set_secreto(str(password))
        if not config.email or not config.get_secreto():
            raise CorreoFacturaCompraConfigError(
                "Correo y contraseña IMAP son obligatorios."
            )
        if data.get("tipo_documento_id"):
            config.tipo_documento_id = int(data["tipo_documento_id"])
        try:
            CorreoInboxService.probar_conexion(config)
        except Exception as exc:
            raise CorreoFacturaCompraConfigError(
                f"No se pudo conectar al buzón: {exc}", status_code=400
            ) from exc
        config.activo = True
        config.estado_conexion = EstadoConexionCorreoChoices.CONECTADO
        config.ultimo_error = ""
        config.save()
        sync_correo_fc_buzon_desde_tenant(True)
        return config

    @staticmethod
    def probar_conexion(config: Optional[CorreoFacturaCompraConfig] = None) -> None:
        cfg = config or CorreoFacturaCompraConfigService.obtener_o_crear()
        if not cfg.credenciales_cifradas:
            raise CorreoFacturaCompraConfigError(_("No hay credenciales configuradas."))
        try:
            CorreoInboxService.probar_conexion(cfg)
            cfg.estado_conexion = EstadoConexionCorreoChoices.CONECTADO
            cfg.ultimo_error = ""
            cfg.save(update_fields=["estado_conexion", "ultimo_error"])
        except Exception as exc:
            cfg.estado_conexion = EstadoConexionCorreoChoices.ERROR
            cfg.ultimo_error = str(exc)
            cfg.save(update_fields=["estado_conexion", "ultimo_error"])
            raise CorreoFacturaCompraConfigError(
                f"No se pudo conectar al buzón: {exc}", status_code=400
            ) from exc

    @staticmethod
    def desconectar() -> CorreoFacturaCompraConfig:
        config = CorreoFacturaCompraConfigService.obtener_o_crear()
        config.activo = False
        config.estado_conexion = EstadoConexionCorreoChoices.DESCONECTADO
        config.credenciales_cifradas = ""
        config.oauth_access_token_cifrado = ""
        config.oauth_provider_user_id = ""
        config.ultimo_error = ""
        config.save()
        sync_correo_fc_buzon_desde_tenant(False)
        return config

    @staticmethod
    def registrar_log(
        *,
        message_id: str,
        remitente: str,
        asunto: str,
        fecha_correo,
        estado: str,
        motivo_descarte: str = "",
        error_detalle: str = "",
        documento_id: Optional[int] = None,
        adjunto_nombre: str = "",
        adjunto_tipo: str = "",
    ) -> CorreoFacturaCompraLog:
        log, _ = CorreoFacturaCompraLog.objects.update_or_create(
            message_id=message_id,
            defaults={
                "remitente": remitente[:512],
                "asunto": asunto[:1024],
                "fecha_correo": fecha_correo,
                "estado": estado,
                "motivo_descarte": motivo_descarte[:255],
                "error_detalle": error_detalle,
                "documento_id": documento_id,
                "adjunto_nombre": adjunto_nombre[:512],
                "adjunto_tipo": adjunto_tipo[:128],
            },
        )
        return log

    @staticmethod
    def marcar_sincronizacion(config: CorreoFacturaCompraConfig) -> None:
        config.ultima_sincronizacion_at = timezone.now()
        config.save(update_fields=["ultima_sincronizacion_at", "ultimo_uid_procesado"])
