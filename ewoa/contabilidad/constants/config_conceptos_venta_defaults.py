"""Cuentas PUC por defecto — conceptos de venta (BD en blanco)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PlantillaConceptoVenta:
    concepto: str
    etiqueta: str
    cuenta_contable: str
    campo_modelo: str


PLANTILLAS_CONFIG_CONCEPTOS_VENTA: tuple[PlantillaConceptoVenta, ...] = (
    PlantillaConceptoVenta(
        concepto="propina",
        etiqueta="Propina",
        cuenta_contable="281505",
        campo_modelo="cuenta_propina",
    ),
    PlantillaConceptoVenta(
        concepto="bolsa",
        etiqueta="Bolsa",
        cuenta_contable="249501",
        campo_modelo="cuenta_bolsa",
    ),
    PlantillaConceptoVenta(
        concepto="domicilio",
        etiqueta="Domicilio",
        cuenta_contable="414505",
        campo_modelo="cuenta_domicilio",
    ),
    PlantillaConceptoVenta(
        concepto="flete",
        etiqueta="Flete",
        cuenta_contable="414505",
        campo_modelo="cuenta_flete",
    ),
)
