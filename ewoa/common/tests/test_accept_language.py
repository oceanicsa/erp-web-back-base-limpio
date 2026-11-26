from django.test import RequestFactory
from django.utils import translation
from django.utils.translation import gettext

from ewoa.utils.request_language import (
    language_code_from_request,
    translation_override_for_request,
)


def test_language_code_from_request_en():
    request = RequestFactory().get("/", HTTP_ACCEPT_LANGUAGE="en")
    assert language_code_from_request(request) == "en"


def test_language_code_from_request_es_default():
    request = RequestFactory().get("/")
    assert language_code_from_request(request) == "es"


def test_translation_override_traduce_titulo_factura():
    request = RequestFactory().get("/", HTTP_ACCEPT_LANGUAGE="en")
    with translation_override_for_request(request):
        titulo = gettext("Factura Electrónica de Venta")
    assert titulo == "Electronic sales invoice"
