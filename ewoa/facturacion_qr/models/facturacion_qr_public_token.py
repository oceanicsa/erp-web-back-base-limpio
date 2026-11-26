from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


@auditlog.register()
class FacturacionQrPublicToken(models.Model):
    """Token de acceso público al catálogo/tienda (una fila por tenant)."""

    token = models.CharField(
        _("token"),
        max_length=64,
        unique=True,
        db_index=True,
    )
    is_active = models.BooleanField(_("activo"), default=True)
    created_at = models.DateTimeField(_("creado"), auto_now_add=True)
    regenerated_at = models.DateTimeField(_("regenerado"), null=True, blank=True)

    class Meta:
        app_label = "facturacion_qr"
        db_table = "facturacion_qr_public_token"
        verbose_name = _("token público tienda virtual")
        verbose_name_plural = _("tokens públicos tienda virtual")
        indexes = [
            models.Index(fields=["is_active"]),
        ]

    def __str__(self) -> str:
        return f"Token tienda virtual ({'activo' if self.is_active else 'inactivo'})"
