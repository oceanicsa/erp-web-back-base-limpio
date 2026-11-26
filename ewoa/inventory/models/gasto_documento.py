"""Línea de gasto en Factura de Compra — HU-02.

Tabla: ``inm_documento_gasto``.
No afecta inventario; alimenta totales de cabecera y CxP (RN-07).
"""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva


@auditlog.register()
class GastoDocumento(CreateUpdateMixin):
    """Detalle de gasto ligado a la cabecera de Factura de Compra."""

    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="gastos_documento",
        verbose_name=_("documento"),
        db_index=True,
    )
    gasto = models.ForeignKey(
        Gasto,
        on_delete=models.RESTRICT,
        related_name="documentos_gasto",
        verbose_name=_("gasto"),
        db_index=True,
    )
    valor_base = models.DecimalField(
        _("valor base"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    impuesto_iva = models.ForeignKey(
        DianTarifaIva,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="gastos_documento",
        verbose_name=_("tarifa IVA"),
        db_index=True,
    )
    porcentaje_iva = models.DecimalField(
        _("porcentaje IVA"),
        max_digits=8,
        decimal_places=4,
        default=0,
        help_text=_("Opcional (RN-08). Digitación manual."),
    )
    valor_iva = models.DecimalField(
        _("valor IVA"),
        max_digits=20,
        decimal_places=6,
        default=0,
        help_text=_("Calculado: valor_base × % IVA / 100"),
    )
    porcentaje_consumo = models.DecimalField(
        _("porcentaje impuesto al consumo"),
        max_digits=8,
        decimal_places=4,
        default=0,
        help_text=_("Opcional (RN-08). Digitación manual."),
    )
    valor_consumo = models.DecimalField(
        _("valor impuesto al consumo"),
        max_digits=20,
        decimal_places=6,
        default=0,
        help_text=_("Calculado: valor_base × % consumo / 100"),
    )
    porcentaje_icui = models.DecimalField(
        _("porcentaje ICUI"),
        max_digits=8,
        decimal_places=4,
        default=0,
        help_text=_("Opcional. Digitación manual."),
    )
    valor_icui = models.DecimalField(
        _("valor ICUI"),
        max_digits=20,
        decimal_places=6,
        default=0,
        help_text=_("Calculado: valor_base × % ICUI / 100"),
    )
    valor_ibua = models.DecimalField(
        _("valor IBUA"),
        max_digits=20,
        decimal_places=6,
        default=0,
        help_text=_("Digitación manual (no es porcentaje)."),
    )
    valor_total = models.DecimalField(
        _("valor total"),
        max_digits=20,
        decimal_places=6,
        default=0,
        help_text=_(
            "valor_base + valor_iva + valor_consumo + valor_icui + valor_ibua"
        ),
    )
    observacion = models.TextField(
        _("observación"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("gasto documento")
        verbose_name_plural = _("gastos documento")
        ordering = ["id"]
        db_table = "inm_documento_gasto"
        indexes = [
            models.Index(fields=["documento"]),
            models.Index(fields=["gasto"]),
        ]

    def __str__(self) -> str:
        return f"Doc {self.documento_id} · {self.gasto_id} · {self.valor_total}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="documento_id", titulo="Documento"),
            ExportarColumnaProp(llave="gasto.codigo", titulo="Código gasto"),
            ExportarColumnaProp(llave="gasto.nombre", titulo="Gasto"),
            ExportarColumnaProp(llave="valor_base", titulo="Valor base"),
            ExportarColumnaProp(llave="valor_iva", titulo="IVA"),
            ExportarColumnaProp(llave="valor_consumo", titulo="Imp. consumo"),
            ExportarColumnaProp(llave="valor_icui", titulo="ICUI"),
            ExportarColumnaProp(llave="valor_ibua", titulo="IBUA"),
            ExportarColumnaProp(llave="valor_total", titulo="Total"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []
