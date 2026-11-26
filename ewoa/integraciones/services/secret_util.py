"""
Secretos y firmas HMAC de integración.
"""

from __future__ import annotations

import secrets

from ewoa.contabilidad.services.erp_pyme_firma_util import generar_firma_oc
from ewoa.woocommerce.utils.credentials_crypto import (
    decrypt_credentials,
    encrypt_credentials,
)


def generar_client_id() -> str:
    return secrets.token_urlsafe(24)[:32]


def generar_client_secret() -> str:
    return secrets.token_urlsafe(48)


def guardar_secret_cifrado(secret: str) -> str:
    return encrypt_credentials({"secret": secret})


def leer_secret(secret_encrypted: str) -> str:
    data = decrypt_credentials(secret_encrypted)
    return str(data.get("secret") or "")


def material_firma_request(timestamp: str, body: bytes, ruta: str) -> bytes:
    if body:
        return f"{timestamp}.".encode("utf-8") + body
    return f"{timestamp}.{ruta}".encode("utf-8")


def verificar_firma_request(
    secret: str,
    timestamp: str,
    body: bytes,
    ruta: str,
    firma_recibida: str,
) -> bool:
    material = material_firma_request(timestamp, body, ruta)
    esperada = generar_firma_oc(material, secret)
    return secrets.compare_digest(firma_recibida, esperada)


def firma_webhook(secret: str, timestamp: str, body: bytes) -> str:
    material = f"{timestamp}.".encode("utf-8") + body
    return generar_firma_oc(material, secret)
