"""Validación de webhooks SNS/SES de marketing."""

from __future__ import annotations

import base64
import hashlib
import logging
from typing import Any, Mapping, Optional
from urllib.error import URLError
from urllib.request import urlopen

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from django.conf import settings

logger = logging.getLogger(__name__)

_CAMPOS_FIRMA = (
    "Message",
    "MessageId",
    "Subject",
    "SubscribeURL",
    "Timestamp",
    "Token",
    "TopicArn",
    "Type",
)


def _secreto_webhook() -> str:
    return (getattr(settings, "MARKETING_SES_WEBHOOK_SECRET", "") or "").strip()


def verificar_secreto_webhook(request) -> bool:
    secreto = _secreto_webhook()
    if not secreto:
        return False
    recibido = (request.headers.get("X-Marketing-Webhook-Secret") or "").strip()
    return bool(recibido) and recibido == secreto


def _cadena_firmada(payload: Mapping[str, Any]) -> str:
    partes: list[str] = []
    for campo in _CAMPOS_FIRMA:
        if campo in payload and payload[campo] is not None:
            partes.append(campo)
            partes.append(str(payload[campo]))
    return "\n".join(partes) + "\n"


def _obtener_certificado(url: str) -> bytes:
    with urlopen(url, timeout=5) as respuesta:
        return respuesta.read()


def verificar_firma_sns(payload: Mapping[str, Any]) -> bool:
    """Verifica la firma de un mensaje SNS (SignatureVersion 1)."""
    if payload.get("SignatureVersion") != "1":
        return False

    cert_url = (payload.get("SigningCertURL") or "").strip()
    firma_b64 = (payload.get("Signature") or "").strip()
    if not cert_url.startswith("https://sns.") or not firma_b64:
        return False

    try:
        certificado_pem = _obtener_certificado(cert_url)
        public_key = serialization.load_pem_public_key(certificado_pem)
        firma = base64.b64decode(firma_b64)
        public_key.verify(
            firma,
            _cadena_firmada(payload).encode("utf-8"),
            padding.PKCS1v15(),
            hashes.SHA1(),
        )
        return True
    except (InvalidSignature, ValueError, URLError, TypeError) as error:
        logger.warning("Firma SNS inválida: %s", error)
        return False


def webhook_autorizado(request, payload: Mapping[str, Any]) -> bool:
    if verificar_secreto_webhook(request):
        return True
    return verificar_firma_sns(payload)
