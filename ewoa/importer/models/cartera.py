"""Modelos de importación Excel — cartera CxC / CxP."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Type

from django.db import models

from ewoa.importer.models.interface import ImportModelInterface
from ewoa.inventory.models.cartera_importacion_spec import (
    CarteraCxcImportSpec,
    CarteraCxpImportSpec,
)
from ewoa.inventory.services.importar_cartera_service import ImportarCarteraService


class _ImportarCarteraBase(ImportModelInterface):
    numero_factura = models.CharField(max_length=50)
    fecha_factura = models.DateField(null=True, blank=True)
    fecha_vencimiento = models.DateField()
    tercero_identificacion = models.CharField(max_length=50)
    saldo = models.DecimalField(max_digits=21, decimal_places=6)
    anticipos = models.DecimalField(
        max_digits=21, decimal_places=6, null=True, blank=True
    )

    class Meta:
        abstract = True
        app_label = "importer"

    def __str__(self) -> str:
        return f"{self.__class__.__name__}({self.numero_factura})"

    @classmethod
    def map_excel_header_aliases(cls) -> Dict[str, str]:
        return {
            "numero de factura": "numero_factura",
            "número de factura": "numero_factura",
            "fecha de factura": "fecha_factura",
            "fecha factura": "fecha_factura",
            "fecha de vencimiento": "fecha_vencimiento",
            "tercero": "tercero_identificacion",
            "nit": "tercero_identificacion",
            "identificacion": "tercero_identificacion",
            "identificación": "tercero_identificacion",
        }

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "numero_factura": self.numero_factura,
            "fecha_factura": self.fecha_factura,
            "fecha_vencimiento": self.fecha_vencimiento,
            "tercero_identificacion": self.tercero_identificacion,
            "saldo": self.saldo,
            "anticipos": self.anticipos,
        }

    def load_instance(self):
        raise self.FoundExistingInstance(
            f"[CAMPO:numero_factura] Ya existe cartera para la factura '{self.numero_factura}'."
        )

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = False
    ):
        ctx = ImportarCarteraService.get_context()
        if ctx is None:
            raise ValueError(
                "Contexto de importación no inicializado. Contacte al administrador."
            )
        ImportarCarteraService.crear_desde_fila(self, ctx)
        if save_import_instance:
            self.imported = True
            self.save()


class ImportarCarteraCxc(_ImportarCarteraBase):
    class Meta:
        app_label = "importer"

    def destination_model(self) -> Type[CarteraCxcImportSpec]:
        return CarteraCxcImportSpec


class ImportarCarteraCxp(_ImportarCarteraBase):
    class Meta:
        app_label = "importer"

    def destination_model(self) -> Type[CarteraCxpImportSpec]:
        return CarteraCxpImportSpec
