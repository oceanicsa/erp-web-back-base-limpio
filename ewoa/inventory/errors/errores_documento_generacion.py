"""Errores API — generación de documentos a partir de otros.

Códigos DOCGEN_001 … DOCGEN_013.
"""

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException


class DocumentoGeneracionError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "DOCGEN_000"

    def __init__(
        self,
        *,
        code: str,
        message: str,
        solution: str,
        field: str | None = None,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ):
        self.status_code = status_code
        super().__init__(
            detail={
                "message": message,
                "errors": [
                    {
                        "code": code,
                        "message": message,
                        "solution": solution,
                        "field": field,
                    }
                ],
            },
            code=code,
        )


class DocumentoGeneracionPermissionError(DocumentoGeneracionError):
    def __init__(self, action: str = "generar documentos") -> None:
        super().__init__(
            code="DOCGEN_001",
            message=f"No tiene permiso para {action}.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class DocumentoGeneracionNotFoundError(DocumentoGeneracionError):
    def __init__(
        self, message: str = "Documento no encontrado.", field: str = "id"
    ) -> None:
        super().__init__(
            code="DOCGEN_002",
            message=message,
            solution="Verifique el identificador e intente nuevamente.",
            field=field,
            status_code=status.HTTP_404_NOT_FOUND,
        )


class DocumentoGeneracionConversionInvalidaError(DocumentoGeneracionError):
    def __init__(self, message: str) -> None:
        super().__init__(
            code="DOCGEN_003",
            message=message,
            solution=(
                "Use solo las conversiones permitidas: "
                "Cotización/Pedido/Remisión → Factura Venta; "
                "Orden de Compra → Factura Compra."
            ),
            field="tipo_documento_origen",
        )


class DocumentoGeneracionDocumentoAnuladoError(DocumentoGeneracionError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCGEN_004",
            message="No se pueden usar documentos anulados.",
            solution="Seleccione un documento que no esté anulado.",
            field="documento_origen_id",
        )


class DocumentoGeneracionCantidadInvalidaError(DocumentoGeneracionError):
    def __init__(self, message: str, field: str = "cantidad_a_procesar") -> None:
        super().__init__(
            code="DOCGEN_005",
            message=message,
            solution="Ajuste la cantidad a un valor mayor a cero y no superior a la pendiente.",
            field=field,
        )


class DocumentoGeneracionTerceroDistintoError(DocumentoGeneracionError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCGEN_006",
            message="El NIT/identificación del tercero del documento origen es distinto al del destino.",
            solution=(
                "Solo puede agregar al documento actual ítems del mismo tercero. "
                "Use «Crear documento nuevo» para generar con el tercero del origen."
            ),
            field="tercero",
        )


class DocumentoGeneracionBodegaInvalidaError(DocumentoGeneracionError):
    def __init__(self, message: str) -> None:
        super().__init__(
            code="DOCGEN_007",
            message=message,
            solution=_(
                "Seleccione una bodega activa. En Remisión, la bodega de "
                "generación debe ser distinta a la del ítem origen."
            ),
            field="bodega_id",
        )


class DocumentoGeneracionDestinoNoEditableError(DocumentoGeneracionError):
    def __init__(self, message: str = "El documento destino no es editable.") -> None:
        super().__init__(
            code="DOCGEN_008",
            message=message,
            solution="El destino debe estar en edición y no anulado.",
            field="documento_destino_id",
        )


class DocumentoGeneracionItemBloqueadoError(DocumentoGeneracionError):
    def __init__(self, message: str) -> None:
        super().__init__(
            code="DOCGEN_009",
            message=message,
            solution="Los ítems generados desde otro documento no permiten modificar producto ni cantidad.",
            field="item",
        )


class DocumentoGeneracionDatosInvalidosError(DocumentoGeneracionError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="DOCGEN_010",
            message=message,
            solution="Revise los datos enviados e intente nuevamente.",
            field=field,
        )


class DocumentoGeneracionSinItemsError(DocumentoGeneracionError):
    def __init__(self) -> None:
        super().__init__(
            code="DOCGEN_011",
            message="Debe indicar al menos un ítem con cantidad a procesar.",
            solution="Seleccione ítems pendientes y cantidades válidas.",
            field="items",
        )


class DocumentoGeneracionOrigenConRelacionesError(DocumentoGeneracionError):
    def __init__(
        self,
        message: str = (
            "No se puede eliminar/anular el documento u ítem origen porque "
            "tiene cantidades generadas en documentos destino."
        ),
    ) -> None:
        super().__init__(
            code="DOCGEN_012",
            message=message,
            solution=(
                "Elimine o anule primero los ítems/documentos destino "
                "generados a partir de este origen."
            ),
            field="documento_origen_id",
        )


class DocumentoGeneracionInconsistenciaRelacionesError(DocumentoGeneracionError):
    def __init__(self, message: str) -> None:
        super().__init__(
            code="DOCGEN_013",
            message=message,
            solution=(
                "Revise las relaciones de generación: la suma de cantidades "
                "generadas no puede superar la cantidad del ítem origen."
            ),
            field="cantidad",
        )
