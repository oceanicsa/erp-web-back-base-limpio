"""Definición de campos Excel para importación de saldos contables."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List

from django.utils.translation import gettext_lazy as _

from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    ModeloImportableExportable,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class SaldosContabilidadImportSpec(ModeloImportableExportable):
    """Metadatos de plantilla Excel; no persiste en BD."""

    class Meta:
        abstract = True
        verbose_name = _("saldos contables")
        verbose_name_plural = _("saldos contables")

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="cuenta_contable",
                titulo="Cuenta contable",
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
                llave="naturaleza",
                titulo="Naturaleza (D/C)",
                tipo=str,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="tercero_identificacion",
                titulo="NIT tercero",
                tipo=str,
                obligatorio=False,
            ),
            CampoDescripcionTipoImportar(
                llave="centro_costo_descripcion",
                titulo="Centro de costo",
                tipo=str,
                obligatorio=False,
            ),
            CampoDescripcionTipoImportar(
                llave="tarifa",
                titulo="Tarifa",
                tipo=Decimal,
                obligatorio=False,
            ),
        ]

    @classmethod
    def obtener_filas_ejemplo_importar(cls) -> List[Dict[str, Any]]:
        return [
            {
                "cuenta_contable": "11050501",
                "saldo": Decimal("1500000"),
                "naturaleza": "D",
                "tercero_identificacion": "",
                "centro_costo_descripcion": "",
                "tarifa": None,
            },
            {
                "cuenta_contable": "31050501",
                "saldo": Decimal("1500000"),
                "naturaleza": "C",
                "tercero_identificacion": "",
                "centro_costo_descripcion": "",
                "tarifa": None,
            },
        ]
