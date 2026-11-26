"""Definición de campos Excel para importación de cartera CxC / CxP."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List

from django.utils.translation import gettext_lazy as _

from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    ModeloImportableExportable,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class _CarteraImportSpecBase(ModeloImportableExportable):
    """Metadatos de plantilla Excel; no persiste en BD."""

    class Meta:
        abstract = True
        verbose_name = _("cartera")
        verbose_name_plural = _("carteras")

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="numero_factura",
                titulo="Número de factura",
                tipo=str,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_factura",
                titulo="Fecha de factura",
                tipo=date,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_vencimiento",
                titulo="Fecha de vencimiento",
                tipo=date,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="tercero_identificacion",
                titulo="Tercero",
                tipo=str,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="saldo",
                titulo="Saldo",
                tipo=Decimal,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="anticipos",
                titulo="Anticipos",
                tipo=Decimal,
                obligatorio=False,
            ),
        ]

    @classmethod
    def obtener_filas_ejemplo_importar(cls) -> List[Dict[str, Any]]:
        return [
            {
                "numero_factura": "FV-1001",
                "fecha_factura": "2025-12-15",
                "fecha_vencimiento": "2026-01-01",
                "tercero_identificacion": "900123456",
                "saldo": Decimal("1500000"),
                "anticipos": Decimal("50000"),
            }
        ]


class CarteraCxcImportSpec(_CarteraImportSpecBase):
    class Meta:
        abstract = True
        verbose_name = _("cartera CxC")
        verbose_name_plural = _("carteras CxC")


class CarteraCxpImportSpec(_CarteraImportSpecBase):
    class Meta:
        abstract = True
        verbose_name = _("cartera CxP")
        verbose_name_plural = _("carteras CxP")
