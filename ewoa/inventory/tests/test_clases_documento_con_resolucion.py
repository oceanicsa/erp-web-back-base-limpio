"""Regla: resolución DIAN solo para FV / Doc Soporte electrónicos."""

from types import SimpleNamespace

import pytest

from ewoa.inventory.constants.documento_constants import ClasesDocumentoConResolucion
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


@pytest.mark.parametrize(
    "es_electronico,clase,esperado",
    [
        (True, ClasesDocumentoConResolucion.FACTURA_VENTA, True),
        (True, ClasesDocumentoConResolucion.DOC_SOPORTE, True),
        (False, ClasesDocumentoConResolucion.FACTURA_VENTA, False),
        (False, ClasesDocumentoConResolucion.DOC_SOPORTE, False),
        (False, 99, False),
        (True, 99, False),
        # Notas crédito/débito de venta nunca exigen resolución.
        (True, ClasesDocumentoConResolucion.NC_FACTURA_VENTA, False),
        (True, ClasesDocumentoConResolucion.ND_FACTURA_VENTA, False),
        (False, ClasesDocumentoConResolucion.NC_FACTURA_VENTA, False),
        (False, ClasesDocumentoConResolucion.ND_FACTURA_VENTA, False),
        # Factura de compra (y NC/ND compra): recepción, sin resolución DIAN.
        (True, TipoDocumentoConstants.CLASE_FACTURA_COMPRA, False),
        (True, TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA, False),
        (True, TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA, False),
        (False, TipoDocumentoConstants.CLASE_FACTURA_COMPRA, False),
    ],
)
def test_requiere_resolucion_solo_emision_dian(es_electronico, clase, esperado):
    tipo = SimpleNamespace(
        es_documento_electronico=es_electronico,
        clase_documento=clase,
    )
    assert ClasesDocumentoConResolucion.requiere_resolucion(tipo) is esperado
