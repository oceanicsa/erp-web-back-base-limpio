"""Parametrización de contabilización automática desde Conciliación."""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class ContabilizacionAutomatica(CreateUpdateMixin):
    """
    Plantilla por concepto bancario para generar el asiento desde el portal.

    Tabla: ctp_contabilizacion_automatica (BD empresa).
    Un registro activo por ``concepto``.
    """

    concepto = models.CharField(
        _("concepto"),
        max_length=250,
        db_index=True,
        help_text=_(
            "Debe coincidir con el concepto enviado por el portal de conciliación."
        ),
    )
    tipo_comprobante = models.ForeignKey(
        "contabilidad.TipoComprobante",
        on_delete=models.PROTECT,
        related_name="contabilizaciones_automaticas",
        verbose_name=_("documento"),
    )
    bodega = models.ForeignKey(
        "inventory.Bodega",
        on_delete=models.PROTECT,
        related_name="contabilizaciones_automaticas",
        verbose_name=_("bodega / centro de costo"),
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.PROTECT,
        related_name="contabilizaciones_automaticas",
        verbose_name=_("tercero"),
    )
    observaciones = models.TextField(
        _("observación"),
        blank=True,
        default="",
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_contabilizacion_automatica"
        verbose_name = _("contabilización automática")
        verbose_name_plural = _("contabilizaciones automáticas")
        ordering = ["concepto", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["concepto"],
                condition=models.Q(activo=True),
                name="uniq_contab_auto_concepto_activo",
            ),
        ]
        permissions = [
            (
                "contabilizacionautomatica_export",
                _("Exportar contabilización automática"),
            ),
        ]

    def __str__(self) -> str:
        return self.concepto

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="concepto", titulo="Concepto", ancho_porcentaje=24
            ),
            ExportarColumnaProp(
                llave="tipo_comprobante.descripcion",
                titulo="Documento",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="bodega.descripcion",
                titulo="Bodega",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="tercero.descripcion",
                titulo="Tercero",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=8),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []
