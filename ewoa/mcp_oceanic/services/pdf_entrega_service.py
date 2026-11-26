"""Materializa PDFs para respuestas MCP (base64)."""

from __future__ import annotations

import base64
import hashlib
from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.http import FileResponse, HttpResponse
from django.test import RequestFactory
from django.urls import resolve
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp


def _limite_pdf() -> int:
    return int(getattr(settings, "MCP_OCEANIC_PDF_MAX_BYTES", 12_000_000))


def _empaquetar_pdf(
    pdf_bytes: bytes, *, filename: str, content_type: str
) -> dict[str, Any]:
    limite = _limite_pdf()
    if len(pdf_bytes) > limite:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            f"El PDF supera el límite de {limite} bytes para MCP.",
        )
    return {
        "filename": filename or "documento.pdf",
        "content_type": content_type or "application/pdf",
        "pdf_base64": base64.b64encode(pdf_bytes).decode("ascii"),
        "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
        "size_bytes": len(pdf_bytes),
    }


def pdf_documento_inventario(
    *, user: AbstractUser, documento_id: int
) -> dict[str, Any]:
    request = RequestFactory().get("/")
    request.user = user
    pdf_bytes, nombre = DocumentoImpresionService.obtener_pdf_bytes(
        documento_id=documento_id,
        request=request,
    )
    return _empaquetar_pdf(
        pdf_bytes,
        filename=nombre or f"documento_{documento_id}.pdf",
        content_type="application/pdf",
    )


def pdf_informe_por_codigo(
    *,
    user: AbstractUser,
    informe_codigo: str,
    filtros: dict[str, Any] | None,
) -> dict[str, Any]:
    from ewoa.mcp_oceanic.informe_pdf_rutas import (
        params_pdf_informe,
        ruta_pdf_informe,
    )

    ruta = ruta_pdf_informe(informe_codigo)
    if not ruta:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            f"Sin ruta PDF registrada para «{informe_codigo}».",
        )
    params = params_pdf_informe(dict(filtros or {}), ruta)
    return pdf_desde_endpoint_interno(
        user=user,
        endpoint=ruta.endpoint,
        method="GET",
        params=params,
    )


def pdf_pos_cuadre_caja(
    *, user: AbstractUser, filtros: dict[str, Any] | None
) -> dict[str, Any]:
    return pdf_informe_por_codigo(
        user=user,
        informe_codigo="pos_cuadre_caja",
        filtros=filtros,
    )


def pdf_desde_endpoint_interno(
    *,
    user: AbstractUser,
    endpoint: str,
    method: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    factory = APIRequestFactory()
    path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
    method_upper = method.upper()

    if method_upper == "GET":
        query_string = urlencode(params, doseq=True)
        request = factory.get(
            f"{path}?{query_string}" if query_string else path,
            data=params,
        )
    else:
        raise IaAccionNoEjecutableError(
            motivo="Solo se admite PDF vía GET en MCP."
        )

    force_authenticate(request, user=user)
    match = resolve(path)
    response = match.func(request, *match.args, **match.kwargs)

    if isinstance(response, FileResponse):
        contenido = b"".join(response.streaming_content)
        filename = f"reporte.pdf"
        dispo = response.headers.get("Content-Disposition", "")
        if "filename=" in dispo:
            filename = dispo.split("filename=", 1)[1].strip('"')
        return _empaquetar_pdf(
            contenido,
            filename=filename,
            content_type=response.headers.get("Content-Type", "application/pdf"),
        )

    if isinstance(response, HttpResponse):
        if response.status_code >= 400:
            raise IaAccionNoEjecutableError(
                motivo=f"El informe respondió status {response.status_code}"
            )
        return _empaquetar_pdf(
            response.content,
            filename="reporte.pdf",
            content_type=response.headers.get(
                "Content-Type", "application/pdf"
            ),
        )

    if isinstance(response, Response):
        raise IaAccionNoEjecutableError(
            motivo="El endpoint no devolvió un archivo PDF."
        )

    raise IaAccionNoEjecutableError(
        motivo="Tipo de respuesta no soportado para PDF."
    )
