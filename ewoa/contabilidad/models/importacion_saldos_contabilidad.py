"""Trazabilidad de importaciones de saldos contables."""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.periodo import Periodo
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.inventory.models.bodega import Bodega


@auditlog.register()
class ImportacionSaldosContabilidadEjecucion(models.Model):
    """Registro de cada ejecución de importación de saldos contables."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        related_name="importaciones_saldos_contabilidad",
    )
    periodo = models.ForeignKey(
        Periodo,
        on_delete=models.RESTRICT,
        related_name="importaciones_saldos_contabilidad",
    )
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        related_name="importaciones_saldos_contabilidad",
    )
    documento = models.ForeignKey(
        DocumentoCt,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="importaciones_saldos",
    )
    cant_procesados = models.PositiveIntegerField(default=0)
    cant_creados = models.PositiveIntegerField(default=0)
    cant_con_error = models.PositiveIntegerField(default=0)
    confirmo_descuadrado = models.BooleanField(default=False)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctm_importacion_saldos_contabilidad_ejecucion"
        verbose_name = _("importación saldos contables")
        verbose_name_plural = _("importaciones saldos contables")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return (
            f"Importación saldos ({self.cant_creados}/{self.cant_procesados}) "
            f"por {self.usuario_id}"
        )
