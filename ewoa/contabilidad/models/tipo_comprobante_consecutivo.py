"""Consecutivos por tipo de comprobante y bodega."""

from typing import List

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.bodega import Bodega


@auditlog.register()
class TipoComprobanteConsecutivo(models.Model):
    """
    Consecutivo numérico asociado a un tipo de comprobante y una bodega.

    Tabla: ctp_tipo_comprobante_consecutivo (BD empresa).
    """

    tipo_comprobante = models.ForeignKey(
        TipoComprobante,
        on_delete=models.CASCADE,
        related_name="consecutivos",
        verbose_name=_("tipo de comprobante"),
        db_index=True,
    )
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        related_name="consecutivos_tipo_comprobante",
        verbose_name=_("bodega"),
        db_index=True,
    )
    consecutivo = models.IntegerField(
        _("consecutivo"),
        default=0,
        validators=[MinValueValidator(0)],
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_tipo_comprobante_consecutivo"
        verbose_name = _("consecutivo tipo de comprobante")
        verbose_name_plural = _("consecutivos tipos de comprobante")
        ordering = ["tipo_comprobante_id", "bodega_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_comprobante", "bodega"],
                name="uq_ctp_tipo_comprobante_consecutivo_tipo_bodega",
            ),
        ]

    def __str__(self) -> str:
        tipo_cod = getattr(self.tipo_comprobante, "codigo", self.tipo_comprobante_id)
        bodega_desc = getattr(self.bodega, "descripcion", self.bodega_id)
        return f"{tipo_cod} / {bodega_desc}: {self.consecutivo}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="tipo_comprobante.codigo",
                titulo="Código tipo",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="tipo_comprobante.descripcion",
                titulo="Tipo comprobante",
                ancho_porcentaje=25,
            ),
            ExportarColumnaProp(
                llave="bodega.descripcion",
                titulo="Bodega",
                ancho_porcentaje=25,
            ),
            ExportarColumnaProp(
                llave="consecutivo",
                titulo="Consecutivo",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
                ancho_porcentaje=14,
            ),
        ]
