"""Consecutivo de egreso/pago por bodega (CxP)."""

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.inventory.models.bodega import Bodega


@auditlog.register()
class ConsecutivoEgresoCxp(models.Model):
    """Consecutivo de egreso por bodega."""

    bodega = models.OneToOneField(
        Bodega,
        on_delete=models.CASCADE,
        related_name="cxp_consecutivo_egreso",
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
        db_table = "cpc_consecutivo_egreso"
        verbose_name = _("consecutivo egreso CxP")
        verbose_name_plural = _("consecutivos egreso CxP")

    def __str__(self) -> str:
        return f"{self.bodega_id}: {self.consecutivo}"
