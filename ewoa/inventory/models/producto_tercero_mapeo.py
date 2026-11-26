"""Mapeo código producto proveedor → producto ERP.

Tabla: ``inu_producto_tercero_mapeo``.
"""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.tercero import Tercero
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.productos import Producto


@auditlog.register()
class ProductoTerceroMapeo(CreateUpdateMixin):
    """Relación reutilizable: proveedor + código proveedor → producto ERP."""

    tercero = models.ForeignKey(
        Tercero,
        on_delete=models.CASCADE,
        related_name="productos_mapeo",
        verbose_name=_("tercero (proveedor)"),
    )
    codigo_producto_proveedor = models.CharField(
        _("código producto proveedor"),
        max_length=250,
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.CASCADE,
        related_name="mapeos_terceros",
        verbose_name=_("producto ERP"),
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("mapeo producto tercero")
        verbose_name_plural = _("mapeos producto tercero")
        ordering = ["tercero_id", "codigo_producto_proveedor"]
        db_table = "inu_producto_tercero_mapeo"
        constraints = [
            models.UniqueConstraint(
                fields=["tercero", "codigo_producto_proveedor"],
                name="uq_inu_prod_tercero_mapeo_tercero_codigo",
            ),
        ]
        indexes = [
            models.Index(fields=["tercero", "activo"]),
            models.Index(fields=["producto"]),
        ]

    def __str__(self) -> str:
        return (
            f"Tercero {self.tercero_id} [{self.codigo_producto_proveedor}] "
            f"→ producto {self.producto_id}"
        )

    def clean(self):
        super().clean()
        if self.codigo_producto_proveedor is not None:
            self.codigo_producto_proveedor = self.codigo_producto_proveedor.strip()

    def save(self, *args, **kwargs):
        if self.codigo_producto_proveedor is not None:
            self.codigo_producto_proveedor = self.codigo_producto_proveedor.strip()
        super().save(*args, **kwargs)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="tercero_id", titulo="Tercero ID"),
            ExportarColumnaProp(
                llave="codigo_producto_proveedor", titulo="Código proveedor"
            ),
            ExportarColumnaProp(llave="producto_id", titulo="Producto ID"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []
