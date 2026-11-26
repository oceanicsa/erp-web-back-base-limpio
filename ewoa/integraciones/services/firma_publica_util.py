"""
Headers HMAC para clientes de /api/integraciones/ (compat X-OC-* + X-Timestamp).
"""

from __future__ import annotations

import time

from ewoa.contabilidad.services.erp_pyme_firma_util import generar_firma_oc
from ewoa.integraciones.services.secret_util import material_firma_request


def generar_headers_pasarela_post(
    nit_empresa: str,
    body: bytes,
    ruta_firma: str,
    client_secret: str,
) -> dict[str, str]:
    timestamp = str(int(time.time()))
    material = material_firma_request(timestamp, body, ruta_firma)
    firma = generar_firma_oc(material, client_secret)
    return {
        "X-OC-Empresa": nit_empresa,
        "X-Timestamp": timestamp,
        "X-OC-Firma": firma,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def generar_headers_pasarela_get(
    nit_empresa: str,
    ruta_firma: str,
    client_secret: str,
) -> dict[str, str]:
    timestamp = str(int(time.time()))
    material = material_firma_request(timestamp, b"", ruta_firma)
    firma = generar_firma_oc(material, client_secret)
    return {
        "X-OC-Empresa": nit_empresa,
        "X-Timestamp": timestamp,
        "X-OC-Firma2": firma,
        "Accept": "application/json",
    }
