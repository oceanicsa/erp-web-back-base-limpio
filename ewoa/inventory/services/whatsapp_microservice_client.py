"""Cliente HTTP al microservicio de envío WhatsApp."""

from __future__ import annotations
from django.utils.translation import gettext as _

import base64
import logging
from typing import Any, Dict, Optional

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def enviar_documento_whatsapp(
    telefono: str,
    pdf_bytes: bytes,
    filename: Optional[str] = None,
    mensaje: Optional[str] = None,
    timeout: Optional[int] = None,
) -> Dict[str, Any]:
    """
    POST síncrono al microservicio con teléfono, PDF en base64, nombre y texto.

    Respuesta esperada (flexible):
        {"exito": true} o {"success": true}
        {"exito": false, "message": "..."} en error de negocio
    """
    base_url = (getattr(settings, "WHATSAPP_MICROSERVICE_URL", "") or "").strip()
    if not base_url:
        raise ValueError(_("WHATSAPP_MICROSERVICE_URL no está configurado"))

    url = base_url.rstrip("/")
    # Mensajería Oceanic: POST .../api/documento/enviar
    if not url.endswith("/enviar"):
        if url.endswith("/documento"):
            url = f"{url}/enviar"
        else:
            url = f"{url}/api/documento/enviar"
    if not url.startswith("http"):
        url = f"http://{url.lstrip('/')}"

    token = (getattr(settings, "WHATSAPP_MICROSERVICE_TOKEN", "") or "").strip()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if token:
        # Contrato mensajeria.oceanicsa.com (curl de referencia usa X-API-Key).
        headers["X-API-Key"] = token

    nombre = (filename or "").strip() or "documento.pdf"
    if not nombre.lower().endswith(".pdf"):
        nombre = f"{nombre}.pdf"

    texto = (mensaje or "").strip()
    payload = {
        "telefono": telefono,
        "pdf_base64": base64.b64encode(pdf_bytes).decode("ascii"),
        "filename": nombre,
        "nombre_archivo": nombre,
        "mensaje": texto,
        "caption": texto,
        "texto": texto,
    }

    timeout_sec = timeout or getattr(settings, "WHATSAPP_MICROSERVICE_TIMEOUT", 60)
    logger.info(
        "[WhatsApp] Enviando a microservicio telefono=%s filename=%s",
        telefono[:6] + "***",
        nombre,
    )
    response = requests.post(
        url,
        json=payload,
        headers=headers,
        timeout=timeout_sec,
    )

    try:
        data = response.json()
    except ValueError as exc:
        snippet = (response.text or "")[:200]
        raise ValueError(
            f"Microservicio WhatsApp respondió {response.status_code} sin JSON: {snippet}"
        ) from exc

    if not isinstance(data, dict):
        data = {"exito": response.ok, "raw": data}

    if response.status_code >= 400:
        mensaje = (
            data.get("message")
            or data.get("mensaje")
            or data.get("error")
            or f"HTTP {response.status_code}"
        )
        data.setdefault("exito", False)
        data.setdefault("message", str(mensaje))

    if (
        data.get("exito") is False
        or data.get("success") is False
        or response.status_code >= 400
    ):
        logger.warning(
            "[WhatsApp] Respuesta microservicio status=%s body=%s",
            response.status_code,
            {
                k: data.get(k)
                for k in (
                    "exito",
                    "success",
                    "message",
                    "mensaje",
                    "error",
                    "details",
                    "detail",
                )
                if k in data
            },
        )

    return data


def respuesta_es_exitosa(data: Dict[str, Any]) -> bool:
    if data.get("exito") is True or data.get("success") is True:
        return True
    if data.get("exito") is False or data.get("success") is False:
        return False
    return bool(data.get("ok"))
