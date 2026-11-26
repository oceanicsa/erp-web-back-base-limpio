from ewoa.inventory.utils.cartera_importacion_externo import (
    extraer_referencia_importacion,
    formato_documento_externo_importacion,
)


def test_formato_documento_externo_importacion_cxc():
    assert formato_documento_externo_importacion("cxc", "FV-1001") == (
        "IMPORTACION-CXC(FV-1001)"
    )


def test_formato_documento_externo_importacion_cxp():
    assert formato_documento_externo_importacion("cxp", "OC-55") == (
        "IMPORTACION-CXP(OC-55)"
    )


def test_extraer_referencia_importacion():
    assert extraer_referencia_importacion("IMPORTACION-CXC(FV-1001)") == "FV-1001"
    assert extraer_referencia_importacion("FACTURA-123") is None
    assert extraer_referencia_importacion("") is None
