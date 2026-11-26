from django.test import RequestFactory
from django.utils import translation
from django.utils.translation import gettext

from ewoa.inventory.errors.errores_documento_item import (
    DocumentoItemDescuentoRestringidoError,
    DocumentoItemEliminacionRestringidaError,
)
from ewoa.inventory.errors.errores_gasto_documento import GastoDocumentoPermissionError
from ewoa.inventory.errors.errores_separado_abono import SeparadoAbonoPermissionError
from ewoa.users.exceptions import UserAlreadyExistsError
from ewoa.utils.api_error_sanitizer import (
    is_safe_client_error_payload,
    sanitize_api_error_payload,
)


def test_accept_language_en_traduce_usuario_existente():
    request = RequestFactory().get("/", HTTP_ACCEPT_LANGUAGE="en")
    language = translation.get_language_from_request(request, check_path=False)
    assert language is not None
    assert language.startswith("en")
    with translation.override("en"):
        assert gettext("Usuario ya existente") == "User already exists"
        assert (
            gettext("Ya existe un usuario con el correo {email}").format(email="a@b.co")
            == "A user with email a@b.co already exists"
        )


def test_gastodoc_permission_error_is_translated_en():
    with translation.override("en"):
        exc = GastoDocumentoPermissionError(action="create")
        message = exc.detail["message"]
        assert "to create expense lines" in message
        assert exc.detail["errors"][0]["solution"].startswith("Ask an")


def test_iteminv_delete_restricted_error_is_translated_en():
    with translation.override("en"):
        exc = DocumentoItemEliminacionRestringidaError()
        assert exc.detail["message"] == "Restricted permission"
        msg = exc.detail["errors"][0]["message"]
        assert "delete products" in msg.lower()


def test_iteminv_discount_restricted_error_is_translated_en():
    with translation.override("en"):
        exc = DocumentoItemDescuentoRestringidoError()
        assert exc.detail["message"] == "Restricted permission"
        msg = exc.detail["errors"][0]["message"]
        assert "discounts" in msg.lower()
        assert exc.detail["errors"][0]["code"] == "ITEMINV_DISCOUNT_RESTRICTED"


def test_sepab_permission_error_is_translated_en():
    with translation.override("en"):
        exc = SeparadoAbonoPermissionError(action="read")
        assert "layaway" in exc.detail["message"].lower()
        assert exc.detail["errors"][0]["code"] == "SEPAB_001"


def test_user_already_exists_username_path_is_translated():
    with translation.override("en"):
        exc = UserAlreadyExistsError.for_username()
        detail = exc.detail
        assert detail["message"] == "User already exists"
        assert detail["errors"][0]["field"] == "username"


def test_en_docgen_error_not_sanitized_away():
    with translation.override("en"):
        message = gettext("La bodega no existe.")
    assert "does not exist" not in message.lower()
    payload = {
        "message": message,
        "errors": [
            {
                "code": "DOCGEN_007",
                "message": message,
                "solution": "Select an active warehouse.",
                "field": "bodega_id",
            }
        ],
    }
    assert is_safe_client_error_payload(payload, status_code=400) is True
    assert sanitize_api_error_payload(payload, status_code=400) is payload
