from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.inventory.models.productos import Producto


class AlertaInventarioEstado(models.Model):
    """Estado de alertas de stock crítico por producto (transiciones y límite de avisos)."""

    producto = models.OneToOneField(
        Producto,
        on_delete=models.CASCADE,
        related_name="alerta_inventario_estado",
        verbose_name=_("producto"),
    )
    contador_avisos = models.PositiveIntegerField(
        default=0,
        verbose_name=_("contador de avisos"),
    )
    estaba_bajo_umbral = models.BooleanField(
        default=False,
        verbose_name=_("estaba bajo umbral"),
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "inventory"
        verbose_name = _("estado alerta inventario")
        verbose_name_plural = _("estados alerta inventario")
        db_table = "ine_alerta_inventario_estado"

    def __str__(self) -> str:
        return f"Alerta inventario producto {self.producto_id}"
