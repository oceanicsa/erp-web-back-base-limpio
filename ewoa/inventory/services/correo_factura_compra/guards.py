"""Validaciones de negocio para facturas recibidas por correo."""

from __future__ import annotations

from ewoa.inventory.errors.errores_documento import (
    DocumentoCorreoClasificacionPendienteError,
    DocumentoCorreoRevisionPendienteError,
)
from ewoa.inventory.models.documentos import (
    ClasificacionCompraEstadoChoices,
    Documento,
    OrigenChoices,
)


def requiere_clasificacion_correo(documento: Documento) -> bool:
    return (
        int(documento.origen or 0) == OrigenChoices.EMAIL
        and int(documento.clasificacion_compra_estado or 0)
        != ClasificacionCompraEstadoChoices.CONFIRMADA
    )


def requiere_revision_correo_pendiente(documento: Documento) -> bool:
    return int(documento.origen or 0) == OrigenChoices.EMAIL and bool(
        documento.requiere_revision_correo
    )


def validar_clasificacion_correo_confirmada(documento: Documento) -> None:
    if not requiere_clasificacion_correo(documento):
        return
    raise DocumentoCorreoClasificacionPendienteError()


def validar_revision_correo_completada(documento: Documento) -> None:
    if not requiere_revision_correo_pendiente(documento):
        return
    raise DocumentoCorreoRevisionPendienteError()


def validar_factura_correo_para_cierre_contable(documento: Documento) -> None:
    validar_clasificacion_correo_confirmada(documento)
    validar_revision_correo_completada(documento)
