"""
Plantillas de cuenta contable por forma de pago y clase de documento.

Alimenta /api/contabilidad/forma-pago-cuenta-contable/
Tabla: ttp_forma_pago_cuenta_contable

Códigos PUC según catálogo Oceanic (PUC.csv). El diagrama cita 11005/11050;
equivalentes: 112005 Bancos, 110505 Caja general, 130505/220505 Nacionales.
"""

from __future__ import annotations

from dataclasses import dataclass

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA

CUENTA_BANCO = "112005"
CUENTA_CAJA = "110505"
CUENTA_CLIENTES = "130505"
CUENTA_PROVEEDORES = "220505"


@dataclass(frozen=True)
class PlantillaFormaPagoCuenta:
    etiqueta: str
    forma_pago_busqueda: tuple[str, ...]
    clase_documento: int
    cuenta_contable: str


def _plantillas_forma(
    etiqueta_base: str,
    busqueda: tuple[str, ...],
    cuenta_fv: str,
    cuenta_fc: str,
) -> tuple[PlantillaFormaPagoCuenta, PlantillaFormaPagoCuenta]:
    return (
        PlantillaFormaPagoCuenta(
            etiqueta=f"{etiqueta_base} / FV",
            forma_pago_busqueda=busqueda,
            clase_documento=FV,
            cuenta_contable=cuenta_fv,
        ),
        PlantillaFormaPagoCuenta(
            etiqueta=f"{etiqueta_base} / FC",
            forma_pago_busqueda=busqueda,
            clase_documento=FC,
            cuenta_contable=cuenta_fc,
        ),
    )


PLANTILLAS_FORMA_PAGO_CUENTA_CONTABLE: tuple[PlantillaFormaPagoCuenta, ...] = (
    *_plantillas_forma(
        "Transferencia",
        ("Transferencia",),
        CUENTA_BANCO,
        CUENTA_BANCO,
    ),
    *_plantillas_forma(
        "Tarjeta Débito",
        ("Tarjeta Débito",),
        CUENTA_BANCO,
        CUENTA_BANCO,
    ),
    *_plantillas_forma(
        "Tarjeta Crédito",
        ("Tarjeta Crédito",),
        CUENTA_BANCO,
        CUENTA_BANCO,
    ),
    *_plantillas_forma(
        "Efectivo",
        ("Efectivo",),
        CUENTA_CAJA,
        CUENTA_CAJA,
    ),
    *_plantillas_forma(
        "Crédito",
        ("Crédito",),
        CUENTA_CLIENTES,
        CUENTA_PROVEEDORES,
    ),
    *_plantillas_forma(
        "Consignación bancaria",
        ("Consignación bancaria", "Consignación Bancaria"),
        CUENTA_BANCO,
        CUENTA_BANCO,
    ),
    *_plantillas_forma(
        "Nequi",
        ("Nequi",),
        CUENTA_BANCO,
        CUENTA_BANCO,
    ),
    *_plantillas_forma(
        "QR",
        ("QR",),
        CUENTA_BANCO,
        CUENTA_BANCO,
    ),
)
