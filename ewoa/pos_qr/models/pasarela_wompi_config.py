"""
Configuración Wompi por empresa (BD tenant) — Portal Pagos / pago QR.

Independiente del Centro de pagos SaaS (admin). Llaves privadas cifradas con Fernet.
"""

from __future__ import annotations

import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.woocommerce.utils.credentials_crypto import (
    decrypt_credentials,
    encrypt_credentials,
)


class AmbienteWompiChoices(models.TextChoices):
    SANDBOX = "sandbox", _("Sandbox (pruebas)")
    PRODUCTION = "production", _("Producción")


class PasarelaWompiConfig(models.Model):
    """
    Singleton por tenant: credenciales Wompi del restaurante.

    Tabla: pos_qr_pasarela_wompi_config
    """

    ambiente = models.CharField(
        _("ambiente"),
        max_length=20,
        choices=AmbienteWompiChoices.choices,
        default=AmbienteWompiChoices.SANDBOX,
    )
    llave_publica = models.CharField(
        _("llave pública"),
        max_length=255,
        blank=True,
        default="",
        help_text=_("pub_test_… / pub_prod_… (visible)."),
    )
    llave_privada_cifrada = models.TextField(
        _("llave privada cifrada"),
        blank=True,
        default="",
        help_text=_("prv_… cifrada con Fernet. No exponer en API."),
    )
    llave_eventos_cifrada = models.TextField(
        _("llave de eventos cifrada"),
        blank=True,
        default="",
        help_text=_("Secret de eventos/webhook cifrado. No exponer en API."),
    )
    integrity_secret_cifrado = models.TextField(
        _("integrity secret cifrado"),
        blank=True,
        default="",
        help_text=_("Secret de integridad Widget (opcional) cifrado."),
    )
    webhook_token = models.UUIDField(
        _("token webhook"),
        default=uuid.uuid4,
        unique=True,
        editable=False,
        help_text=_("Identificador único en la URL pública del webhook."),
    )
    validado_en = models.DateTimeField(
        _("validado en"),
        null=True,
        blank=True,
        help_text=_("Última validación exitosa contra Wompi."),
    )
    comercio_nombre = models.CharField(
        _("nombre comercio Wompi"),
        max_length=255,
        blank=True,
        default="",
    )
    comercio_email = models.EmailField(
        _("email comercio Wompi"),
        blank=True,
        default="",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "pos_qr"
        verbose_name = _("configuración pasarela Wompi")
        verbose_name_plural = _("configuraciones pasarela Wompi")
        db_table = "pos_qr_pasarela_wompi_config"

    def __str__(self) -> str:
        return f"PasarelaWompiConfig(ambiente={self.ambiente}, pub={self.llave_publica[:12]}…)"

    def establecer_llave_privada(self, plano: str) -> None:
        if plano:
            self.llave_privada_cifrada = encrypt_credentials({"value": plano})
        else:
            self.llave_privada_cifrada = ""

    def obtener_llave_privada(self) -> str:
        if not self.llave_privada_cifrada:
            return ""
        return decrypt_credentials(self.llave_privada_cifrada).get("value", "")

    def establecer_llave_eventos(self, plano: str) -> None:
        if plano:
            self.llave_eventos_cifrada = encrypt_credentials({"value": plano})
        else:
            self.llave_eventos_cifrada = ""

    def obtener_llave_eventos(self) -> str:
        if not self.llave_eventos_cifrada:
            return ""
        return decrypt_credentials(self.llave_eventos_cifrada).get("value", "")

    def establecer_integrity_secret(self, plano: str) -> None:
        if plano:
            self.integrity_secret_cifrado = encrypt_credentials({"value": plano})
        else:
            self.integrity_secret_cifrado = ""

    def obtener_integrity_secret(self) -> str:
        if not self.integrity_secret_cifrado:
            return ""
        return decrypt_credentials(self.integrity_secret_cifrado).get("value", "")

    @property
    def tiene_llave_privada(self) -> bool:
        return bool(self.llave_privada_cifrada)

    @property
    def tiene_llave_eventos(self) -> bool:
        return bool(self.llave_eventos_cifrada)

    @property
    def tiene_integrity_secret(self) -> bool:
        return bool(self.integrity_secret_cifrado)

    @property
    def esta_validada(self) -> bool:
        return (
            self.validado_en is not None
            and bool(self.llave_publica.strip())
            and self.tiene_llave_privada
            and self.tiene_llave_eventos
            and self.tiene_integrity_secret
        )
