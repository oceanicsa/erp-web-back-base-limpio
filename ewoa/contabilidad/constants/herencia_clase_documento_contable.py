"""
Herencia única NC/ND/DS → FV/FC para parametrización contable automática.

Un solo mapa de clase base y helpers compartidos por forma de pago, tipo de
inventario y retenciones. Evita descuadres al agregar una clase nueva.
"""

from __future__ import annotations

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

# Solo estas se parametrizan en UI/API (NC/ND y DS heredan de FV/FC).
CLASES_PARAMETRIZABLES_CONTABILIDAD = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    }
)

# Familia compra (inventory gastos + motor modo gasto).
CLASES_FAMILIA_COMPRA_GASTO = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
    }
)

# Nota / DS → documento base cuya fila PUC se usa.
CLASE_BASE_CUENTA_CONTABILIDAD: dict[int, int] = {
    TipoDocumentoConstants.CLASE_DOC_SOPORTE: (
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    ),
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA: (
        TipoDocumentoConstants.CLASE_FACTURA_VENTA
    ),
    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA: (
        TipoDocumentoConstants.CLASE_FACTURA_VENTA
    ),
    TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA: (
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    ),
    TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA: (
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    ),
    TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE: (
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    ),
}

CLASES_NOTA_CREDITO_CONTABILIDAD = frozenset(
    {
        TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
    }
)

CLASES_NOTA_DEBITO_CONTABILIDAD = frozenset(
    {
        TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
    }
)

CLASES_NOTA_CONTABILIDAD = (
    CLASES_NOTA_CREDITO_CONTABILIDAD | CLASES_NOTA_DEBITO_CONTABILIDAD
)

# Clases no parametrizables que podían existir como filas legacy.
# Usado por la migración de consolidación y documentación de herencia.
CLASES_LEGACY_HEREDABLES = frozenset(CLASE_BASE_CUENTA_CONTABILIDAD.keys())


def clase_documento_cuenta_base(clase_documento: int) -> int:
    """
    Clase cuya parametrización PUC se usa.

    NC/ND heredan FV/FC. Documento Soporte y su Nota de Ajuste heredan FC.
    """
    return CLASE_BASE_CUENTA_CONTABILIDAD.get(
        int(clase_documento), int(clase_documento)
    )


def es_nota_credito_contabilidad(clase_documento: int) -> bool:
    return int(clase_documento) in CLASES_NOTA_CREDITO_CONTABILIDAD


def es_nota_debito_contabilidad(clase_documento: int) -> bool:
    return int(clase_documento) in CLASES_NOTA_DEBITO_CONTABILIDAD


def es_nota_contabilidad(clase_documento: int) -> bool:
    return int(clase_documento) in CLASES_NOTA_CONTABILIDAD


def es_familia_compra_gasto(clase_documento: int) -> bool:
    """Documentos donde el motor de gastos puede contabilizar (misma regla que inventory)."""
    return int(clase_documento) in CLASES_FAMILIA_COMPRA_GASTO
