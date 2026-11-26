import pytest

from ewoa.mcp.protocol.errores import (
    CodigoError,
    ErrorMcp,
    ErrorPermisoFaltante,
    ErrorScopeFaltante,
)


def test_codigos_json_rpc_estandar():
    assert CodigoError.PARSE_ERROR == -32700
    assert CodigoError.PETICION_INVALIDA == -32600
    assert CodigoError.METODO_NO_ENCONTRADO == -32601
    assert CodigoError.PARAMETROS_INVALIDOS == -32602
    assert CodigoError.ERROR_INTERNO == -32603
    assert CodigoError.HEADERS_NO_COINCIDEN == -32020
    assert CodigoError.PERMISO_DENEGADO == -32001
    assert CodigoError.LIMITE_EXCEDIDO == -32002


def test_error_mcp_se_serializa_como_objeto_json_rpc():
    error = ErrorMcp(CodigoError.METODO_NO_ENCONTRADO, "No existe el método 'foo'")

    assert error.a_dict() == {
        "code": -32601,
        "message": "No existe el método 'foo'",
    }


def test_error_mcp_incluye_datos_cuando_se_proporcionan():
    error = ErrorMcp(
        CodigoError.PARAMETROS_INVALIDOS,
        "El parámetro 'limite' debe ser un entero",
        datos={"campo": "limite"},
    )

    assert error.a_dict()["data"] == {"campo": "limite"}


def test_error_de_scope_nombra_el_scope_faltante():
    error = ErrorScopeFaltante("erp:cartera:read")

    assert "erp:cartera:read" in error.mensaje
    assert error.codigo == CodigoError.PERMISO_DENEGADO
    assert error.datos == {"scope_faltante": "erp:cartera:read"}


def test_error_de_permiso_nombra_el_permiso_django_faltante():
    error = ErrorPermisoFaltante("inventory.view_producto_precios")

    assert "inventory.view_producto_precios" in error.mensaje
    assert error.datos == {"permiso_faltante": "inventory.view_producto_precios"}


def test_error_mcp_es_una_excepcion():
    with pytest.raises(ErrorMcp):
        raise ErrorMcp(CodigoError.ERROR_INTERNO, "boom")
