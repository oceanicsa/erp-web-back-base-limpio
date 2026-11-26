"""
Rango NC/ND automáticas al registrar resolución FV en Faclatam.
"""

from types import SimpleNamespace

from ewoa.inventory.constants.documento_electronico_constants import (
    FACLATAM_RESOLUCION_NOTA_AUTO_FROM,
    FACLATAM_RESOLUCION_NOTA_AUTO_TO,
    PAYLOAD_FACLATAM_FROM,
    PAYLOAD_FACLATAM_TO,
    DocumentoInfo,
)
from ewoa.inventory.services.resoluciones_services import ResolucionesService


def test_nc_nd_auto_usan_rango_amplio_faclatam():
    validated = {
        "bodega": SimpleNamespace(prefijo="CHG"),
        "prefijo_facturacion": "CHG",
        "factura_inicial": 2261,
        "factura_final": 10000,
    }
    nc = ResolucionesService._validated_para_resolucion_nota(
        validated, DocumentoInfo.ID_TIPO_DOC_NOTA_CREDITO
    )
    assert nc["factura_inicial"] == FACLATAM_RESOLUCION_NOTA_AUTO_FROM
    assert nc["factura_final"] == FACLATAM_RESOLUCION_NOTA_AUTO_TO
    payload = ResolucionesService._construir_json_faclatam_para_cola(
        nc, DocumentoInfo.ID_TIPO_DOC_NOTA_CREDITO
    )
    assert payload[PAYLOAD_FACLATAM_FROM] == 1
    assert payload[PAYLOAD_FACLATAM_TO] == 9_999_999_999
