"""Escrituras de documentos vía servicios del inventario."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp


def anular_documento(*, user: AbstractUser, documento_id: int) -> dict[str, Any]:
    documento = Documento.objects.filter(pk=documento_id).first()
    if documento is None:
        raise ErrorMcp(
            CodigoError.PARAMETROS_INVALIDOS,
            "No existe el documento.",
        )
    motivo = DocumentoService.mensaje_bloqueo_anulacion(documento, user)
    if motivo:
        raise ErrorMcp(CodigoError.PERMISO_DENEGADO, motivo)
    return DocumentoService.anular_documento(user, documento_id)
