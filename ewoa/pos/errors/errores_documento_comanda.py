"""
Errores para el endpoint de comanda KDS por documento.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class DocumentoComandaError(APIException):
    """Clase base."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al procesar comanda KDS"
    default_code = "documento_comanda_error"


class DocumentoComandaPermissionError(DocumentoComandaError):
    """Sin permisos para comandar."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para enviar comanda a KDS"
    default_code = "documento_comanda_permission"


class DocumentoComandaNotFoundError(DocumentoComandaError):
    """Documento no encontrado."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Documento no encontrado"
    default_code = "documento_comanda_not_found"


class DocumentoComandaValidacionError(DocumentoComandaError):
    """Datos de entrada inválidos."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Datos de comanda inválidos"
    default_code = "documento_comanda_validacion"


class DocumentoComandaPrintnodeError(DocumentoComandaError):
    """Error al comunicarse con PrintNode o configuración ausente."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "Error al enviar impresión a PrintNode"
    default_code = "documento_comanda_printnode"
