"""
Tests firma HMAC integraciones.
"""

from __future__ import annotations

from ewoa.contabilidad.services.erp_pyme_firma_util import generar_firma_oc
from ewoa.integraciones.services.secret_util import (
    material_firma_request,
    verificar_firma_request,
)


def test_material_firma_post_usa_timestamp_y_body():
    body = b'[{"a":1}]'
    material = material_firma_request("123", body, "/ruta/")
    assert material == b"123." + body


def test_material_firma_get_usa_ruta():
    material = material_firma_request("99", b"", "/api/integraciones/mensajes/x/")
    assert material == b"99./api/integraciones/mensajes/x/"


def test_verificar_firma_request_ok():
    secret = "secreto-test"
    body = b"{}"
    ts = "1700000000"
    ruta = "/api/integraciones/documentos/"
    firma = generar_firma_oc(material_firma_request(ts, body, ruta), secret)
    assert verificar_firma_request(secret, ts, body, ruta, firma)
