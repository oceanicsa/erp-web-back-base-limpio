"""Detalle de activo fijo en Factura de Compra — HU-AF-03.

Tabla: ``ctm_activo_fijo_documento`` (detalle FC de activo fijo).
No afecta inventario (RN-07); alimenta informes HU-AF-04 y contabilización HU-AF-05.
"""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento


@auditlog.register()
class ActivoFijoDocumento(CreateUpdateMixin):
    """
    Línea de compra de activo fijo ligada a la cabecera de Factura de Compra
    (``inm_documento``), compartida con productos y gastos.
    """

    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="activos_fijos_documento",
        verbose_name=_("documento"),
        db_index=True,
    )
    activo_fijo = models.ForeignKey(
        ActivoFijo,
        on_delete=models.RESTRICT,
        related_name="documentos_compra",
        verbose_name=_("activo fijo"),
        db_index=True,
    )
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        related_name="activos_fijos_documento",
        verbose_name=_("bodega"),
        help_text=_("Heredada de la cabecera FC (RN-09); no impacta kardex."),
    )
    cantidad = models.DecimalField(
        _("cantidad"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )
    valor_unitario = models.DecimalField(
        _("valor unitario"),
        max_digits=18,
        decimal_places=6,
        default=0,
    )
    impuesto_iva = models.ForeignKey(
        "inventory.DianTarifaIva",
        on_delete=models.RESTRICT,
        related_name="activos_fijos_documento",
        verbose_name=_("tarifa IVA"),
        null=True,
        blank=True,
        db_index=True,
    )
    porcentaje_iva = models.DecimalField(
        _("porcentaje IVA"),
        max_digits=8,
        decimal_places=4,
        default=0,
    )
    valor_iva = models.DecimalField(
        _("valor IVA"),
        max_digits=20,
        decimal_places=6,
        default=0,
        help_text=_("Calculado: cantidad × valor_unitario × (% IVA / 100)"),
    )
    descuento_porcentaje = models.DecimalField(
        _("descuento %"),
        max_digits=8,
        decimal_places=4,
        default=0,
        blank=True,
    )
    descuento_valor = models.DecimalField(
        _("descuento valor"),
        max_digits=18,
        decimal_places=6,
        default=0,
        blank=True,
    )
    descuento_total = models.DecimalField(
        _("descuento total"),
        max_digits=20,
        decimal_places=6,
        default=0,
        help_text=_(
            "((cantidad × valor_unitario) × %descuento / 100) + descuento_valor"
        ),
    )
    valor_total = models.DecimalField(
        _("valor total"),
        max_digits=20,
        decimal_places=6,
        default=0,
        help_text=_("(cantidad × valor_unitario) + valor_iva − descuento_total"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctm_activo_fijo_documento"
        verbose_name = _("activo fijo documento")
        verbose_name_plural = _("activos fijos documento")
        ordering = ["id"]

    def __str__(self) -> str:
        return f"Doc {self.documento_id} — AF {self.activo_fijo_id}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="documento_id", titulo="Documento"),
            ExportarColumnaProp(llave="activo_fijo.codigo", titulo="Código AF"),
            ExportarColumnaProp(llave="activo_fijo.descripcion", titulo="Activo fijo"),
            ExportarColumnaProp(llave="bodega.descripcion", titulo="Bodega"),
            ExportarColumnaProp(llave="cantidad", titulo="Cantidad"),
            ExportarColumnaProp(llave="valor_unitario", titulo="Valor unitario"),
            ExportarColumnaProp(llave="porcentaje_iva", titulo="% IVA"),
            ExportarColumnaProp(llave="valor_iva", titulo="Valor IVA"),
            ExportarColumnaProp(llave="descuento_total", titulo="Descuento"),
            ExportarColumnaProp(llave="valor_total", titulo="Valor total"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []
