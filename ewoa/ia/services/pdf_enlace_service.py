"""PDF temporales con enlace público (OceanicIA chat y MCP)."""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Any

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.cache import cache
from django.http import FileResponse
from django.test import RequestFactory

from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)

PREFIJO_CACHE_PDF_ERP = "erp_pdf_enlace:"
VIGENCIA_PDF_SEGUNDOS = 900
_LIMITE_PDF_BYTES = 12_000_000


def _base_url_absoluta() -> str:
    candidatos = (
        getattr(settings, "MCP_OCEANIC_ISSUER_URL", None),
        getattr(settings, "MCP_ISSUER_URL", None),
    )
    for raw in candidatos:
        if raw:
            return str(raw).rstrip("/")
    return ""


def _ruta_publica(canal: str, token: str) -> str:
    if canal == "mcp":
        return f"/mcp-oceanic/pdf/{token}/"
    return f"/api/ia/pdf/{token}/"


def publicar_pdf_bytes(
    *,
    usuario_id: int,
    pdf_bytes: bytes,
    filename: str,
    content_type: str = "application/pdf",
    canal: str = "ia",
) -> dict[str, Any]:
    if len(pdf_bytes) > _LIMITE_PDF_BYTES:
        raise ValueError(
            f"El PDF supera el límite de {_LIMITE_PDF_BYTES} bytes."
        )
    token = secrets.token_urlsafe(18)
    cache.set(
        f"{PREFIJO_CACHE_PDF_ERP}{token}",
        {
            "usuario_id": usuario_id,
            "filename": filename or "documento.pdf",
            "content_type": content_type or "application/pdf",
            "pdf_b64": base64.b64encode(pdf_bytes).decode("ascii"),
        },
        timeout=VIGENCIA_PDF_SEGUNDOS,
    )
    ruta = _ruta_publica(canal, token)
    base = _base_url_absoluta()
    url = f"{base}{ruta}" if base else ruta
    return {
        "filename": filename or "documento.pdf",
        "content_type": content_type or "application/pdf",
        "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
        "size_bytes": len(pdf_bytes),
        "url_path": ruta,
        "url_descarga": url,
        "url_vigencia_segundos": VIGENCIA_PDF_SEGUNDOS,
        "pdf_token": token,
    }


def publicar_desde_file_response(
    *,
    user: AbstractUser,
    response: FileResponse,
    canal: str = "ia",
) -> dict[str, Any]:
    contenido = b"".join(response.streaming_content)
    filename = "reporte.pdf"
    dispo = response.headers.get("Content-Disposition", "")
    if "filename=" in dispo:
        filename = dispo.split("filename=", 1)[1].strip('"')
    ctype = response.headers.get("Content-Type", "application/pdf")
    return publicar_pdf_bytes(
        usuario_id=int(user.id),
        pdf_bytes=contenido,
        filename=filename,
        content_type=ctype,
        canal=canal,
    )


def publicar_pdf_documento_inventario(
    *, user: AbstractUser, documento_id: int, canal: str = "ia"
) -> dict[str, Any]:
    request = RequestFactory().get("/")
    request.user = user
    pdf_bytes, nombre = DocumentoImpresionService.obtener_pdf_bytes(
        documento_id=documento_id,
        request=request,
    )
    return publicar_pdf_bytes(
        usuario_id=int(user.id),
        pdf_bytes=pdf_bytes,
        filename=nombre or f"documento_{documento_id}.pdf",
        canal=canal,
    )


def obtener_registro_pdf(token: str) -> dict[str, Any] | None:
    return cache.get(f"{PREFIJO_CACHE_PDF_ERP}{token}")


def pdf_bytes_desde_registro(registro: dict[str, Any]) -> bytes:
    return base64.b64decode(registro.get("pdf_b64") or "")


def metadata_entrega_chat(entrega: dict[str, Any]) -> dict[str, Any]:
    """Bloque report_delivery para el front OceanicIA."""
    return {
        "mode": "public_link",
        "method": "GET",
        "endpoint": entrega.get("url_path") or entrega.get("url_descarga") or "",
        "url_descarga": entrega.get("url_descarga"),
        "url_path": entrega.get("url_path"),
        "params": {},
        "filename": entrega.get("filename") or "documento.pdf",
        "content_type": entrega.get("content_type") or "application/pdf",
        "status": "generated_and_delivered",
    }


def enriquecer_entrega_mcp(entrega: dict[str, Any], usuario_id: int) -> dict[str, Any]:
    """Añade url_descarga a entrega que ya trae pdf_base64 (MCP)."""
    blob = entrega.get("pdf_base64")
    if not blob:
        return entrega
    try:
        pdf_bytes = base64.b64decode(blob)
    except (ValueError, TypeError):
        return entrega
    publicado = publicar_pdf_bytes(
        usuario_id=usuario_id,
        pdf_bytes=pdf_bytes,
        filename=str(entrega.get("filename") or "documento.pdf"),
        content_type=str(entrega.get("content_type") or "application/pdf"),
        canal="mcp",
    )
    salida = dict(entrega)
    salida["url_descarga"] = publicado["url_descarga"]
    salida["url_path"] = publicado["url_path"]
    salida["url_vigencia_segundos"] = publicado["url_vigencia_segundos"]
    return salida
