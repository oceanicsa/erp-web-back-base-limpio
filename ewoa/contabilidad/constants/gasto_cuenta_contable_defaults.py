"""
Cuentas contables por gasto del catálogo (Factura de compra / Documento Soporte).

- BASE → cuenta de gasto
- IVA → 240810 cuando aplica (null = sin IVA)
- Retefuente → cuenta bajo el gasto cuando aplica (null = sin retención)
- ReteICA global → 236801 (declarante y no declarante)
- Impuesto al consumo global → 511595

Códigos de gasto = catálogo v2 (`gastos_catalogo_defaults.GASTOS_CATALOGO`).
"""

from __future__ import annotations

from dataclasses import dataclass

CUENTA_IVA_GASTOS = "240810"
CUENTA_RETEICA_GASTOS = "236801"
CUENTA_IMPUESTO_CONSUMO_GASTOS = "511595"

# Diagrama cita 236571 (combustible); no existe en PUC → 236570 Otras retenciones.
CUENTA_RETEFUENTE_COMBUSTIBLE = "236570"


@dataclass(frozen=True)
class GastoCuentaPlantilla:
    codigo_gasto: str
    cuenta_gasto: str
    cuenta_iva: str | None = None
    # Prefijo / cuenta retefuente; el loader resuelve declarante (…01) y no declarante (…02).
    cuenta_retefuente: str | None = None


GASTOS_CUENTA_CONTABLE: tuple[GastoCuentaPlantilla, ...] = (
    GastoCuentaPlantilla("G000101", "513525"),
    GastoCuentaPlantilla("G000102", "512010", CUENTA_IVA_GASTOS, "236530"),
    GastoCuentaPlantilla("G000103", "513505", CUENTA_IVA_GASTOS, "236540"),
    GastoCuentaPlantilla("G000104", "510563", CUENTA_IVA_GASTOS, "236515"),
    GastoCuentaPlantilla("G000105", "519535", None, CUENTA_RETEFUENTE_COMBUSTIBLE),
    GastoCuentaPlantilla("G000107", "519525", CUENTA_IVA_GASTOS, "236540"),
    GastoCuentaPlantilla("G000108", "513530"),
    GastoCuentaPlantilla("G000109", "511010", CUENTA_IVA_GASTOS, "236515"),
    GastoCuentaPlantilla("G000111", "513535", CUENTA_IVA_GASTOS),
    GastoCuentaPlantilla("G000112", "514520", CUENTA_IVA_GASTOS, "236525"),
    GastoCuentaPlantilla("G000113", "513550", CUENTA_IVA_GASTOS, "236520"),
    GastoCuentaPlantilla("G000115", "519530", CUENTA_IVA_GASTOS, "236540"),
    GastoCuentaPlantilla("G000116", "515520", CUENTA_IVA_GASTOS),
    GastoCuentaPlantilla("G000118", "513595", CUENTA_IVA_GASTOS, "236525"),
    GastoCuentaPlantilla("G000119", "513010", CUENTA_IVA_GASTOS),
    GastoCuentaPlantilla("G000120", "514015", CUENTA_IVA_GASTOS, "236525"),
    GastoCuentaPlantilla("G000121", "515505", CUENTA_IVA_GASTOS, "236525"),
)

GASTOS_CUENTA_POR_CODIGO: dict[str, GastoCuentaPlantilla] = {
    p.codigo_gasto: p for p in GASTOS_CUENTA_CONTABLE
}
