"""
Configuración de credenciales DIAN para Consultas DIAN (BD empresa).

Un único registro activo por tenant. La contraseña se almacena cifrada
con Fernet (settings.FERNET_KEY) y nunca se expone en respuestas API.
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.woocommerce.utils.credentials_crypto import (
    decrypt_credentials,
    encrypt_credentials,
)


class ConsultasDianConfig(models.Model):
    """Credenciales DIAN para el módulo Consultas DIAN.

    Tabla: ctp_consultas_dian_config (BD empresa).
    Singleton por tenant: se usa update_or_create sobre pk o filtro único.
    """

    cedula_representante = models.CharField(
        _("cédula del representante"),
        max_length=30,
    )
    nit_tercero = models.CharField(
        _("NIT del tercero"),
        max_length=20,
        blank=True,
        default="",
        help_text=_(
            "NIT para consultas a nombre de tercero. Vacío = NIT de la empresa."
        ),
    )
    correo_electronico = models.EmailField(
        _("correo electrónico"),
        max_length=254,
        blank=True,
        default="",
    )
    contrasena_cifrada = models.TextField(
        _("contraseña cifrada"),
        help_text=_("Contraseña DIAN cifrada con Fernet. No exponer en API."),
        blank=True,
        default="",
    )
    enviar_por_correo = models.BooleanField(
        _("enviar por correo"),
        default=False,
        help_text=_(
            "Preferencia por defecto: enviar archivo al correo tras consultar."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "contabilidad"
        verbose_name = _("configuración consultas DIAN")
        verbose_name_plural = _("configuraciones consultas DIAN")
        db_table = "ctp_consultas_dian_config"

    def __str__(self) -> str:
        return f"ConsultasDianConfig(cedula={self.cedula_representante})"

    # ──────────────────────────────────────────────────────────────────
    # Helpers de cifrado (misma infra que WooCommerce credentials)
    # ──────────────────────────────────────────────────────────────────

    def establecer_contrasena(self, plano: str) -> None:
        """Cifra y almacena la contraseña. No hace save()."""
        if plano:
            self.contrasena_cifrada = encrypt_credentials({"password": plano})
        else:
            self.contrasena_cifrada = ""

    def obtener_contrasena(self) -> str:
        """Descifra y devuelve la contraseña en texto plano."""
        if not self.contrasena_cifrada:
            return ""
        data = decrypt_credentials(self.contrasena_cifrada)
        return data.get("password", "")

    @property
    def tiene_contrasena(self) -> bool:
        return bool(self.contrasena_cifrada)
