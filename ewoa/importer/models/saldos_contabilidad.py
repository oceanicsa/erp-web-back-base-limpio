"""Modelo de importación Excel — saldos de cuentas contables.

Solo staging para parseo Excel; la persistencia ocurre en
ImportarSaldosContabilidadService.procesar_archivo (lote).
"""

from __future__ import annotations

from typing import Any, Dict, Type

from django.db import models

from ewoa.contabilidad.models.saldos_contabilidad_importacion_spec import (
    SaldosContabilidadImportSpec,
)
from ewoa.importer.models.interface import ImportModelInterface


class ImportarSaldosContabilidad(ImportModelInterface):
    cuenta_contable = models.CharField(max_length=30)
    saldo = models.DecimalField(max_digits=21, decimal_places=6)
    naturaleza = models.CharField(max_length=10)
    tercero_identificacion = models.CharField(max_length=50, blank=True, default="")
    centro_costo_descripcion = models.CharField(max_length=250, blank=True, default="")
    tarifa = models.DecimalField(max_digits=21, decimal_places=6, null=True, blank=True)

    class Meta:
        app_label = "importer"

    def __str__(self) -> str:
        return f"ImportarSaldosContabilidad({self.cuenta_contable})"

    @classmethod
    def map_excel_header_aliases(cls) -> Dict[str, str]:
        return {
            "cuenta contable": "cuenta_contable",
            "nit tercero": "tercero_identificacion",
            "nit": "tercero_identificacion",
            "tercero": "tercero_identificacion",
            "identificacion": "tercero_identificacion",
            "identificación": "tercero_identificacion",
            "centro de costo": "centro_costo_descripcion",
            "naturaleza (d/c)": "naturaleza",
            "naturaleza": "naturaleza",
            "d/c": "naturaleza",
            "tarifa": "tarifa",
        }

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "cuenta_contable": self.cuenta_contable,
            "saldo": self.saldo,
            "naturaleza": self.naturaleza,
            "tercero_identificacion": self.tercero_identificacion,
            "centro_costo_descripcion": self.centro_costo_descripcion,
            "tarifa": self.tarifa,
        }

    def destination_model(self) -> Type[SaldosContabilidadImportSpec]:
        return SaldosContabilidadImportSpec

    def load_instance(self):
        raise NotImplementedError(
            "ImportarSaldosContabilidad no usa el pipeline genérico por fila."
        )

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = False
    ):
        raise NotImplementedError(
            "ImportarSaldosContabilidad se procesa en lote vía procesar_archivo."
        )
