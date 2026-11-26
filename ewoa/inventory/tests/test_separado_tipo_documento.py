"""
Tests — parámetros de tipo documento clase Separado.
"""

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_tipo_documento import TipoDocumentoValidationError
from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService

C = TipoDocumentoConstants


def _data_separado_base():
    return {
        "clase_documento": C.CLASE_SEPARADO_VENTA,
        "naturaleza": C.NATURALEZA_SALIDA,
        "afecta_inventario": False,
        "compromete_inventario": True,
        "cab_req_tercero": C.CAB_REQ_SI_REQUERIDO,
        "cab_req_observacion": C.CAB_REQ_SI_REQUERIDO,
        "es_documento_electronico": False,
    }


def test_normalizar_separado_fuerza_flags():
    data = {
        "clase_documento": C.CLASE_SEPARADO_VENTA,
        "afecta_inventario": True,
        "compromete_inventario": False,
        "toma_costo_promedio": True,
        "control_precio_venta": False,
        "cab_req_forma_pago": C.CAB_REQ_NO,
        "cab_req_tercero": 0,
    }
    TipoDocumentoService._normalizar_parametros_por_clase(data)
    assert data["afecta_inventario"] is False
    assert data["compromete_inventario"] is True
    assert data["toma_costo_promedio"] is False
    assert data["control_precio_venta"] is True
    assert data["cab_req_forma_pago"] == C.CAB_REQ_SI_MULTIPLE
    assert data["cab_req_tercero"] == C.CAB_REQ_SI_REQUERIDO
    assert data["cab_req_vendedor"] == C.CAB_REQ_SI_REQUERIDO


def test_validar_separado_rechaza_afecta_inventario():
    data = _data_separado_base()
    data["afecta_inventario"] = True
    with pytest.raises(TipoDocumentoValidationError) as exc:
        TipoDocumentoService._validar_simplificacion_parametros(data)
    assert exc.value.detail["errors"][0]["field"] == "afecta_inventario"


def test_validar_separado_rechaza_sin_comprometer():
    data = _data_separado_base()
    data["compromete_inventario"] = False
    with pytest.raises(TipoDocumentoValidationError) as exc:
        TipoDocumentoService._validar_simplificacion_parametros(data)
    assert exc.value.detail["errors"][0]["field"] == "compromete_inventario"


def test_conversiones_permitidas_incluye_separado_a_fv():
    from ewoa.inventory.services.documento_generacion_service import (
        CONVERSIONES_PERMITIDAS,
    )

    assert (
        C.CLASE_SEPARADO_VENTA,
        C.CLASE_FACTURA_VENTA,
    ) in CONVERSIONES_PERMITIDAS.items()


def test_validar_conversion_separado_permite_remision():
    from ewoa.inventory.services.documento_generacion_service import (
        DocumentoGeneracionService,
    )

    DocumentoGeneracionService.validar_conversion(
        C.CLASE_SEPARADO_VENTA,
        C.CLASE_REMISION_VENTA,
    )
