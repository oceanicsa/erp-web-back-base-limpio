"""Helpers compartidos — tests tipo inventario retención cuenta contable."""

from ewoa.contabilidad.tests.factories import ConceptoRetencionFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

URL = "/api/contabilidad/tipo-inventario-retencion-cuenta-contable/"
MENSAJE_OK = "Tipo Inventario - Retenciones - Cuentas contables"


def cuentas_payload(cuenta_id: int) -> dict:
    return {
        "cuenta_retefuente_declarante": cuenta_id,
        "cuenta_retefuente_no_declarante": cuenta_id,
        "cuenta_reteica_declarante": cuenta_id,
        "cuenta_reteica_no_declarante": cuenta_id,
    }


def item_payload(grupo_id: int, cuenta_id: int, concepto_id: int | None = None) -> dict:
    if concepto_id is None:
        concepto_id = ConceptoRetencionFactory().id
    return {
        "grupo_producto": grupo_id,
        "concepto_retencion": concepto_id,
        **cuentas_payload(cuenta_id),
    }


def create_payload(**overrides) -> dict:
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        "grupos_producto": [],
    }
    data.update(overrides)
    return data


def error_code(response) -> str:
    return response.data["errors"][0]["code"]
