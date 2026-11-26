"""Trazabilidad de importaciones de cartera CxC / CxP."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.inventory.models.bodega import Bodega


class ModuloCarteraImportacionChoices(models.TextChoices):
    CXC = "cxc", _("CxC")
    CXP = "cxp", _("CxP")


@auditlog.register()
class ImportacionCarteraEjecucion(models.Model):
    """Registro de cada ejecución de importación de cartera."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    modulo = models.CharField(
        max_length=3,
        choices=ModuloCarteraImportacionChoices.choices,
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        related_name="importaciones_cartera",
    )
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="importaciones_cartera",
    )
    cant_procesados = models.PositiveIntegerField(default=0)
    cant_creados = models.PositiveIntegerField(default=0)
    cant_con_error = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = "cxc"
        db_table = "cxc_importacion_cartera_ejecucion"
        verbose_name = _("importación cartera")
        verbose_name_plural = _("importaciones cartera")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return (
            f"Importación {self.modulo} "
            f"({self.cant_creados}/{self.cant_procesados}) "
            f"por {self.usuario_id}"
        )
