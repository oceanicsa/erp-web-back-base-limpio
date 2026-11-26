from ewoa.utils.api_error_sanitizer import (
    is_safe_client_error_payload,
    is_technical_text,
    sanitize_api_error_payload,
)


def test_technical_text_detects_python_errors():
    assert is_technical_text("'ErrorDetail' object has no attribute 'get'")
    assert is_technical_text("Internal Server Error")
    assert not is_technical_text("El email no existe.")


def test_en_business_warehouse_message_is_not_technical():
    assert not is_technical_text("The warehouse is invalid or missing.")
    assert not is_technical_text("The specified warehouse is invalid or missing")


def test_db_does_not_exist_still_technical():
    assert is_technical_text('relation "inm_documento" does not exist')
    assert is_technical_text("column foo.bar does not exist")
    assert is_technical_text('schema "tenant" does not exist')
    assert is_technical_text('sequence "foo_id_seq" does not exist')
    assert is_technical_text('role "readonly" does not exist')
    assert is_technical_text("function uuid_generate_v4() does not exist")


def test_safe_business_error_payload():
    data = {
        "message": "Tipo de comprobante existente.",
        "errors": [
            {
                "code": "TIPCOMP_002",
                "message": "Tipo de comprobante existente.",
                "solution": "Use otro código.",
                "field": "codigo",
            }
        ],
    }
    assert is_safe_client_error_payload(data, status_code=400) is True


def test_unsafe_technical_payload_is_sanitized():
    data = {"message": "'ErrorDetail' object has no attribute 'get'"}
    result = sanitize_api_error_payload(data, status_code=400)
    assert result["errors"][0]["code"] == "SYS_0001"
    assert "inconvenientes" in result["message"].lower()


def test_500_always_generic():
    data = {
        "message": "Algo controlado",
        "errors": [
            {"code": "TIPCOMP_001", "message": "x", "solution": "y", "field": None}
        ],
    }
    assert is_safe_client_error_payload(data, status_code=500) is False
    result = sanitize_api_error_payload(data, status_code=500)
    assert result["errors"][0]["code"] == "SYS_500"
    assert "error_tecnico" not in result


def test_500_includes_error_tecnico_when_exposed():
    data = {
        "message": "Error al generar el PDF",
        "error": "column inm_documento.operador_crediticio_id does not exist",
        "code": "DOCINV_PDF_001",
    }
    result = sanitize_api_error_payload(
        data,
        status_code=500,
        expose_technical=True,
    )
    assert result["errors"][0]["code"] == "SYS_500"
    assert "operador_crediticio_id" in result["error_tecnico"]


def test_500_preserves_friendly_message_when_exposed():
    data = {"error": "ProgrammingError: column foo does not exist"}
    result = sanitize_api_error_payload(
        data,
        status_code=500,
        expose_technical=True,
    )
    assert "inconvenientes" in result["message"].lower()
    assert result["error_tecnico"]


def test_validation_error_with_drf_code_invalid_is_safe():
    data = {
        "message": "Error de validación en tipo de identificación",
        "errors": [
            {
                "code": "invalid",
                "message": "Introduzca un número entero válido.",
                "solution": "Proporcione un valor válido para el campo ID Faclatam",
                "field": "faclatam_id",
            }
        ],
    }
    assert is_safe_client_error_payload(data, status_code=400) is True
    assert sanitize_api_error_payload(data, status_code=400) is data


def test_drf_field_validation_payload_is_safe():
    data = {
        "archivo": ["No se envió ningún archivo."],
        "password": ["Este campo es requerido."],
    }
    assert is_safe_client_error_payload(data, status_code=400) is True
    assert sanitize_api_error_payload(data, status_code=400) is data


def test_plan_error_with_valid_errors_is_safe():
    data = {
        "message": "Límite del plan",
        "is_plan_error": True,
        "errors": [
            {
                "code": "PLAN_LIMIT_USERS",
                "message": "Límite de usuarios alcanzado.",
                "solution": "Actualice el plan.",
                "field": None,
            }
        ],
    }
    assert is_safe_client_error_payload(data, status_code=403) is True


def test_delete_many_failed_payload_with_data_is_safe():
    data = {
        "message": "El Producto ya fue utilizado no es posible eliminarlo.",
        "data": {
            "eliminados": 0,
            "no_eliminados": 2,
            "ids_no_eliminados": [1, 2],
        },
        "errors": [
            {
                "code": "PRO_009",
                "message": "El Producto ya fue utilizado no es posible eliminarlo.",
                "solution": "Recomendamos dejarlo inactivo.",
                "field": "producto",
            }
        ],
    }
    assert is_safe_client_error_payload(data, status_code=400) is True
    assert sanitize_api_error_payload(data, status_code=400) is data


def test_docgen_bodega_envelope_survives_sanitizer():
    data = {
        "message": "The warehouse is invalid or missing.",
        "errors": [
            {
                "code": "DOCGEN_007",
                "message": "The warehouse is invalid or missing.",
                "solution": "Select an active warehouse.",
                "field": "bodega_id",
            }
        ],
    }
    assert is_safe_client_error_payload(data, status_code=400) is True
    assert sanitize_api_error_payload(data, status_code=400) is data


def test_parametrizacion_datos_generales_duplicate_is_safe():
    data = {
        "message": "Ya existe una empresa registrada con este NIT.",
        "field_errors": {
            "nit": ["Ya existe una empresa registrada con este NIT."],
        },
        "errors": [
            {
                "code": "PARAMDG_NIT_001",
                "message": "Ya existe una empresa registrada con este NIT.",
                "solution": "Use un NIT distinto al de otra empresa registrada.",
                "field": "nit",
            }
        ],
    }
    assert is_safe_client_error_payload(data, status_code=400) is True
    assert sanitize_api_error_payload(data, status_code=400) is data
