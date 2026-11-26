"""Configuración y auditoría de facturas de compra recibidas por correo."""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@lru_cache(maxsize=1)
def _get_fernet() -> Fernet:
    return Fernet(settings.FERNET_KEY)


class TipoConexionCorreoChoices(models.TextChoices):
    IMAP = "imap", _("IMAP")
    GMAIL_OAUTH = "gmail_oauth", _("Gmail (OAuth)")
    OUTLOOK_OAUTH = "outlook_oauth", _("Outlook (OAuth)")


class EstadoConexionCorreoChoices(models.TextChoices):
    DESCONECTADO = "desconectado", _("Desconectado")
    CONECTADO = "conectado", _("Conectado")
    ERROR = "error", _("Error")


class EstadoCorreoFacturaLogChoices(models.TextChoices):
    DESCARTADO = "descartado", _("Descartado")
    PROCESADO = "procesado", _("Procesado")
    ERROR = "error", _("Error")
    REVISION_MANUAL = "revision_manual", _("Revisión manual")


@auditlog.register()
class CorreoFacturaCompraConfig(CreateUpdateMixin):
    """Un solo buzón activo por empresa (tenant DB)."""

    tipo_conexion = models.CharField(
        max_length=32,
        choices=TipoConexionCorreoChoices.choices,
        default=TipoConexionCorreoChoices.IMAP,
    )
    email = models.CharField(max_length=254, blank=True, default="")
    activo = models.BooleanField(default=False)
    imap_host = models.CharField(max_length=255, blank=True, default="")
    imap_port = models.PositiveIntegerField(default=993)
    imap_use_ssl = models.BooleanField(default=True)
    credenciales_cifradas = models.TextField(blank=True, default="")
    oauth_provider_user_id = models.CharField(max_length=255, blank=True, default="")
    oauth_access_token_cifrado = models.TextField(blank=True, default="")
    tipo_documento = models.ForeignKey(
        "inventory.TipoDocumento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="correo_factura_configs",
    )
    ultimo_uid_procesado = models.CharField(max_length=64, blank=True, default="")
    gmail_history_id = models.CharField(max_length=64, blank=True, default="")
    ultima_sincronizacion_at = models.DateTimeField(null=True, blank=True)
    estado_conexion = models.CharField(
        max_length=32,
        choices=EstadoConexionCorreoChoices.choices,
        default=EstadoConexionCorreoChoices.DESCONECTADO,
    )
    ultimo_error = models.TextField(blank=True, default="")

    class Meta:
        app_label = "inventory"
        db_table = "inc_correo_factura_compra_config"
        verbose_name = _("configuración correo factura compra")
        verbose_name_plural = _("configuraciones correo factura compra")

    def __str__(self) -> str:
        return f"{self.email or 'sin email'} ({self.tipo_conexion})"

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        return []

    def set_secreto(self, valor: str) -> None:
        if not valor:
            self.credenciales_cifradas = ""
            return
        self.credenciales_cifradas = _get_fernet().encrypt(valor.encode()).decode()

    def get_secreto(self) -> str:
        if not self.credenciales_cifradas:
            return ""
        return _get_fernet().decrypt(self.credenciales_cifradas.encode()).decode()

    def set_access_token(self, token: str) -> None:
        if not token:
            self.oauth_access_token_cifrado = ""
            return
        self.oauth_access_token_cifrado = _get_fernet().encrypt(token.encode()).decode()

    def get_access_token(self) -> str:
        if not self.oauth_access_token_cifrado:
            return ""
        return _get_fernet().decrypt(self.oauth_access_token_cifrado.encode()).decode()


class CorreoFacturaCompraLog(models.Model):
    message_id = models.CharField(max_length=512, unique=True)
    remitente = models.CharField(max_length=512, blank=True, default="")
    asunto = models.CharField(max_length=1024, blank=True, default="")
    fecha_correo = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(
        max_length=32,
        choices=EstadoCorreoFacturaLogChoices.choices,
    )
    motivo_descarte = models.CharField(max_length=255, blank=True, default="")
    error_detalle = models.TextField(blank=True, default="")
    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="correos_factura_origen",
    )
    adjunto_nombre = models.CharField(max_length=512, blank=True, default="")
    adjunto_tipo = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "inventory"
        db_table = "inc_correo_factura_compra_log"
        verbose_name = _("log correo factura compra")
        verbose_name_plural = _("logs correo factura compra")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.message_id[:40]} — {self.estado}"
