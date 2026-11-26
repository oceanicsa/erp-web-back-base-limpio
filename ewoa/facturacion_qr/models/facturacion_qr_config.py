from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.facturacion_qr.constants import ModoPublicacionChoices


@auditlog.register()
class FacturacionQrConfig(models.Model):
    """
    Configuración única por BD tenant (catálogo / tienda virtual).
    """

    modo = models.CharField(
        _("modo de publicación"),
        max_length=20,
        choices=ModoPublicacionChoices.choices,
        default=ModoPublicacionChoices.DESACTIVADO,
    )
    tipo_documento = models.ForeignKey(
        to="inventory.TipoDocumento",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("tipo de documento venta"),
    )
    forma_pago = models.ForeignKey(
        to="inventory.FormaDePago",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("forma de pago al registrar venta"),
    )
    bodega = models.ForeignKey(
        to="inventory.Bodega",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("bodega"),
    )
    vendedor = models.ForeignKey(
        to="common.Vendedores",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("vendedor"),
    )
    domiciliario = models.ForeignKey(
        to="common.Domiciliario",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("domiciliario por defecto"),
    )
    todos_los_productos = models.BooleanField(
        _("publicar todos los productos activos"),
        default=True,
    )
    campos_opcionales_formulario = models.JSONField(
        _("campos opcionales del checkout"),
        default=list,
        blank=True,
    )
    updated_at = models.DateTimeField(_("actualizado"), auto_now=True)

    class Meta:
        app_label = "facturacion_qr"
        db_table = "facturacion_qr_config"
        verbose_name = _("configuración tienda virtual")
        verbose_name_plural = _("configuraciones tienda virtual")

    def __str__(self) -> str:
        return f"Tienda virtual ({self.get_modo_display()})"


@auditlog.register()
class FacturacionQrProductoPublicado(models.Model):
    """Productos incluidos cuando ``todos_los_productos`` es False."""

    config = models.ForeignKey(
        FacturacionQrConfig,
        on_delete=models.CASCADE,
        related_name="productos_publicados",
    )
    producto = models.ForeignKey(
        to="inventory.Producto",
        on_delete=models.CASCADE,
        related_name="+",
    )

    class Meta:
        app_label = "facturacion_qr"
        db_table = "facturacion_qr_producto_publicado"
        verbose_name = _("producto publicado tienda virtual")
        verbose_name_plural = _("productos publicados tienda virtual")
        constraints = [
            models.UniqueConstraint(
                fields=["config", "producto"],
                name="facturacion_qr_prod_pub_unique",
            ),
        ]
