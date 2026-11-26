import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_tipo_documento import TipoDocumentoValidationError
from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService


def _payload_base(clase_documento: int) -> dict:
    return {
        "naturaleza": TipoDocumentoConstants.NATURALEZA_ENTRADA,
        "clase_documento": clase_documento,
        "toma_costo_promedio": False,
        "control_precio_venta": False,
        "cab_req_tercero": 0,
        "modo_interfaz_cxp": 0,
        "kit_generar_consumo": False,
    }


@pytest.mark.django_db
def test_modo_interfaz_cxp_permite_clases_compra_456():
    for clase in (
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
    ):
        data = _payload_base(clase)
        data["modo_interfaz_cxp"] = 1
        TipoDocumentoService._validar_modo_interfaz_cxp(data)


@pytest.mark.django_db
def test_modo_interfaz_cxp_rechaza_clase_fuera_de_456():
    data = _payload_base(TipoDocumentoConstants.CLASE_FACTURA_VENTA)
    data["modo_interfaz_cxp"] = 1
    with pytest.raises(TipoDocumentoValidationError) as exc:
        TipoDocumentoService._validar_modo_interfaz_cxp(data)
    assert exc.value.detail["errors"][0]["code"] == "TIPDINV_023"


@pytest.mark.django_db
def test_modo_interfaz_cxp_rechaza_valor_fuera_de_choices():
    data = _payload_base(TipoDocumentoConstants.CLASE_FACTURA_COMPRA)
    data["modo_interfaz_cxp"] = 2
    with pytest.raises(TipoDocumentoValidationError) as exc:
        TipoDocumentoService._validar_modo_interfaz_cxp(data)
    assert exc.value.detail["errors"][0]["code"] == "TIPDINV_023"


@pytest.mark.django_db
def test_modo_interfaz_cxc_rechaza_valor_fuera_de_choices_en_tipo_documento():
    data = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "modo_interfaz_cxc": 2,
        "cab_req_tercero": TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO,
        "cab_req_forma_pago": TipoDocumentoConstants.CAB_REQ_SI_UNICO,
    }
    with pytest.raises(TipoDocumentoValidationError) as exc:
        TipoDocumentoService._validar_modo_interfaz_cxc(data)
    assert exc.value.detail["errors"][0]["code"] == "TIPDINV_020"
