from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.suscriptor import SuscriptorEmpresa


class FacturacionQrPublicTokenIndex(models.Model):
    """
    Índice en BD admin para resolver tenant desde token público sin auth.
    """

    empresa = models.OneToOneField(
        to=SuscriptorEmpresa,
        on_delete=models.CASCADE,
        related_name="facturacion_qr_public_token_index",
        verbose_name=_("empresa"),
    )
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
        db_table = "facturacion_qr_public_token_index"
        verbose_name = _("índice token tienda virtual")
        verbose_name_plural = _("índices token tienda virtual")
        indexes = [
            models.Index(fields=["is_active"]),
        ]

    def __str__(self) -> str:
        return f"Tienda virtual idx empresa={self.empresa_id}"
