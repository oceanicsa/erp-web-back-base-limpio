"""Consecutivo de nota crédito por bodega (CxP)."""

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.inventory.models.bodega import Bodega


@auditlog.register()
class ConsecutivoNotaCreditoCxp(models.Model):
    """Consecutivo de nota crédito CxP por bodega."""

    bodega = models.OneToOneField(
        Bodega,
        on_delete=models.CASCADE,
        related_name="cxp_consecutivo_nota_credito",
        verbose_name=_("bodega"),
    )
    consecutivo = models.IntegerField(
        _("consecutivo"),
        default=0,
        validators=[MinValueValidator(0)],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "cxp"
        db_table = "cpc_consecutivo_nota_credito"
        verbose_name = _("consecutivo nota crédito CxP")
        verbose_name_plural = _("consecutivos nota crédito CxP")

    def __str__(self) -> str:
        return f"{self.bodega_id}: {self.consecutivo}"
