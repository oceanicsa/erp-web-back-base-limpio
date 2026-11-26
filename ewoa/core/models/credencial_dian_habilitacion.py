"""Credenciales MUISCA del paso de resoluciones (BD empresa).

Un registro por tenant. La contraseña se guarda cifrada con Fernet
y solo se devuelve al usuario autenticado de esa empresa para
rellenar el formulario.
"""

from __future__ import annotations

from cryptography.fernet import InvalidToken
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.woocommerce.utils.credentials_crypto import (
    decrypt_credentials,
    encrypt_credentials,
)


class ModoLoginDian(models.TextChoices):
    TERCERO = "tercero", _("A nombre de un tercero")
    PROPIO = "propio", _("A nombre propio")


class CredencialDianHabilitacion(models.Model):
    """Credenciales del portal MUISCA para consultar resoluciones."""

    modo_login = models.CharField(
        _("modo de login"),
        max_length=20,
        choices=ModoLoginDian.choices,
        default=ModoLoginDian.TERCERO,
    )
    tipo_identificacion = models.CharField(
        _("tipo de identificación"),
        max_length=20,
        default="13",
    )
    nit_representante = models.CharField(
        _("documento del representante"),
        max_length=30,
        blank=True,
        default="",
    )
    nit_empresa = models.CharField(
        _("NIT de la empresa"),
        max_length=20,
        blank=True,
        default="",
    )
    contrasena_cifrada = models.TextField(
        _("contraseña cifrada"),
        blank=True,
        default="",
        help_text=_("Contraseña MUISCA cifrada con Fernet. No exponer en logs."),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "core"
        verbose_name = _("credencial DIAN de habilitación")
        verbose_name_plural = _("credenciales DIAN de habilitación")
        db_table = "core_credencial_dian_habilitacion"

    def __str__(self) -> str:
        return f"CredencialDianHabilitacion(modo={self.modo_login})"

    def establecer_contrasena(self, plano: str) -> None:
        """Cifra y asigna la contraseña. No hace save()."""
        if plano:
            self.contrasena_cifrada = encrypt_credentials({"password": plano})
        else:
            self.contrasena_cifrada = ""

    def obtener_contrasena(self) -> str:
        """Descifra la contraseña. Vacío si no hay dato o el token falla."""
        if not self.contrasena_cifrada:
            return ""
        try:
            data = decrypt_credentials(self.contrasena_cifrada)
        except (InvalidToken, ValueError, TypeError):
            return ""
        if not isinstance(data, dict):
            return ""
        return data.get("password", "")

    @property
    def tiene_contrasena(self) -> bool:
        return bool(self.contrasena_cifrada)
