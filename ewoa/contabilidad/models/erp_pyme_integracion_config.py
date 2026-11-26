"""
Configuración integración ERP Pyme (singleton por tenant).
"""

from __future__ import annotations

import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.woocommerce.utils.credentials_crypto import (
    decrypt_credentials,
    encrypt_credentials,
)


class ErpPymeIntegracionConfig(models.Model):
    """
    Conexión API ERP Pyme — Configuración general → Contabilidad.
    """

    activo = models.BooleanField(_("integración activa"), default=False)
    url_api = models.URLField(
        _("URL API ERP Pyme"), max_length=500, blank=True, default=""
    )
    webhook_url = models.URLField(
        _("URL webhook notificación"),
        max_length=500,
        blank=True,
        default="",
        help_text=_("URL donde ERP Pyme notifica el resultado de la pasarela."),
    )
    token_cifrado = models.TextField(_("token cifrado"), blank=True, default="")
    ipc_token_cifrado = models.TextField(
        _("token IPC webhook cifrado"),
        blank=True,
        default="",
        help_text=_("Reservado — autenticación adicional IPC (opcional)."),
    )
    webhook_token = models.UUIDField(
        _("token URL webhook"),
        default=uuid.uuid4,
        unique=True,
        editable=False,
        help_text=_("Identificador en la URL pública del webhook (patrón Wompi/QR)."),
    )
    recibos_caja_habilitado = models.BooleanField(
        _("trasladar recibos de caja"),
        default=False,
    )
    codigo_documento_oceanic = models.CharField(
        _("código documento Oceanic"),
        max_length=20,
        blank=True,
        default="",
        help_text=_(
            "Transacción Oceanic (ej. FV). Si vacío, usa código del tipo documento ERP Web."
        ),
    )
    patron_contable_oceanic = models.CharField(
        _("patrón contable Oceanic"),
        max_length=20,
        blank=True,
        default="",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_erp_pyme_integracion_config"
        verbose_name = _("configuración integración ERP Pyme")
        verbose_name_plural = _("configuraciones integración ERP Pyme")

    def __str__(self) -> str:
        return f"ErpPymeIntegracionConfig(activo={self.activo})"

    def establecer_token(self, plano: str) -> None:
        if plano:
            self.token_cifrado = encrypt_credentials({"token": plano})
        else:
            self.token_cifrado = ""

    def obtener_token(self) -> str:
        if not self.token_cifrado:
            return ""
        data = decrypt_credentials(self.token_cifrado)
        return (data.get("token", "") or "").strip()

    @property
    def tiene_token(self) -> bool:
        return bool(self.token_cifrado)

    @property
    def tiene_ipc_token(self) -> bool:
        return bool(self.ipc_token_cifrado)

    def establecer_ipc_token(self, plano: str) -> None:
        if plano:
            self.ipc_token_cifrado = encrypt_credentials({"ipc_token": plano})
        else:
            self.ipc_token_cifrado = ""

    def obtener_ipc_token(self) -> str:
        if not self.ipc_token_cifrado:
            return ""
        data = decrypt_credentials(self.ipc_token_cifrado)
        return data.get("ipc_token", "")


class ErpPymeTipoDocumentoHabilitado(models.Model):
    """
    Tipos de documento de inventario habilitados para envío a ERP Pyme.
    """

    config = models.ForeignKey(
        ErpPymeIntegracionConfig,
        on_delete=models.CASCADE,
        related_name="tipos_documento_habilitados",
    )
    tipo_documento = models.ForeignKey(
        "inventory.TipoDocumento",
        on_delete=models.CASCADE,
        related_name="erp_pyme_habilitaciones",
    )
    codigo_documento_oceanic = models.CharField(
        _("código documento Oceanic"),
        max_length=20,
        blank=True,
        default="",
        help_text=_("Transacción Oceanic si difiere del código del tipo ERP Web."),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_erp_pyme_tipo_documento_habilitado"
        verbose_name = _("tipo documento ERP Pyme habilitado")
        verbose_name_plural = _("tipos documento ERP Pyme habilitados")
        constraints = [
            models.UniqueConstraint(
                fields=["config", "tipo_documento"],
                name="uniq_erp_pyme_config_tipo_doc",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tipo_documento_id}"
