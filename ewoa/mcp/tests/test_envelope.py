from ewoa.mcp.protocol.envelope import respuesta_error, respuesta_ok
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp


def test_respuesta_ok_tiene_forma_json_rpc():
    assert respuesta_ok(1, {"tools": []}) == {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"tools": []},
    }


def test_respuesta_error_tiene_forma_json_rpc():
    error = ErrorMcp(CodigoError.METODO_NO_ENCONTRADO, "No existe")

    assert respuesta_error(7, error) == {
        "jsonrpc": "2.0",
        "id": 7,
        "error": {"code": -32601, "message": "No existe"},
    }


def test_respuesta_error_admite_id_nulo_cuando_no_se_pudo_leer_la_peticion():
    error = ErrorMcp(CodigoError.PARSE_ERROR, "JSON inválido")

    assert respuesta_error(None, error)["id"] is None
