"""
Errores personalizados para DocumentoItem.
"""

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException


class DocumentoItemError(APIException):
    """
    Clase base para errores de DocumentoItem.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en la operación del producto en el documento"
    default_code = "documento_item_error"


class DocumentoItemPermissionError(DocumentoItemError):
    """
    Error cuando el usuario no tiene permisos.
    """

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para acceder a documentos"
    default_code = "documento_item_permission_error"

    def __init__(self, action="read", detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No tiene permiso para acceder a documentos",
                "errors": [
                    {
                        "code": "DOCINV_001",
                        "message": "No tiene permiso para acceder a documentos.",
                        "solution": (
                            "Comunicarse con el administrador y solicitar permiso "
                            "para acceder a documentos de inventarios."
                        ),
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemEliminacionRestringidaError(DocumentoItemPermissionError):
    """
    Error cuando el usuario no puede eliminar productos de movimientos.
    """

    default_detail = "Permiso restringido"
    default_code = "ITEMINV_DELETE_RESTRICTED"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": _("Permiso restringido"),
                "errors": [
                    {
                        "code": "ITEMINV_DELETE_RESTRICTED",
                        "message": _(
                            "No tienes permisos para eliminar productos de "
                            "los movimientos. Comunícate con el administrador "
                            "del sistema si necesitas realizar esta acción."
                        ),
                        "solution": _(
                            "Comunícate con el administrador del sistema si "
                            "necesitas realizar esta acción."
                        ),
                        "field": "permiso",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemDescuentoRequeridoError(DocumentoItemError):
    """
    Error cuando el tipo de documento exige descuento y la línea no lo trae.
    """

    default_code = "ITEMINV_DISCOUNT_REQUIRED"

    def __init__(self, campo: str = "descuento", detail=None, code=None):
        if detail is None:
            if campo == "descuento_valor":
                msg = _(
                    "El tipo de documento exige descuento en valor en cada línea."
                )
            else:
                msg = _(
                    "El tipo de documento exige descuento porcentaje en cada línea."
                )
            detail = {
                "message": _("Datos de línea incompletos"),
                "errors": [
                    {
                        "code": "ITEMINV_DISCOUNT_REQUIRED",
                        "message": msg,
                        "solution": _(
                            "Indique el descuento requerido en la línea antes de "
                            "continuar."
                        ),
                        "field": campo,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemDescuentoRestringidoError(DocumentoItemPermissionError):
    """
    Error cuando el usuario o el tipo de documento no permiten descuentos.
    """

    default_code = "ITEMINV_DISCOUNT_RESTRICTED"

    def __init__(self, detail=None, code=None):
        if detail is None:
            detail = {
                "message": _("Permiso restringido"),
                "errors": [
                    {
                        "code": "ITEMINV_DISCOUNT_RESTRICTED",
                        "message": _(
                            "No tienes permiso para aplicar descuentos en "
                            "este movimiento."
                        ),
                        "solution": _(
                            "Comunícate con el administrador del sistema si "
                            "necesitas realizar esta acción."
                        ),
                        "field": "descuento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemNotFoundError(DocumentoItemError):
    """
    Error cuando no se encuentra el documento.
    """

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló documento"
    default_code = "documento_item_not_found"

    def __init__(self, documento_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló documento",
                "errors": [
                    {
                        "code": "DOCINV_003",
                        "message": "No existe documento",
                        "solution": (
                            "Verificar documento no se haya eliminado. Recargar datos."
                        ),
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemItemNotFoundError(DocumentoItemError):
    """
    Error cuando no se encuentra el item.
    """

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "No se halló el producto"
    default_code = "documento_item_item_not_found"

    def __init__(self, item_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "No se halló el producto",
                "errors": [
                    {
                        "code": "ITEMINV_003",
                        "message": f"No existe el producto {item_id}",
                        "solution": (
                            "Verificar que el producto no se haya eliminado. "
                            "Recargar datos."
                        ),
                        "field": "item",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemAlreadyExistsError(DocumentoItemError):
    """
    Error cuando el item ya existe.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Producto ya existente"
    default_code = "documento_item_already_exists"

    def __init__(self, numero_item=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Producto ya existente",
                "errors": [
                    {
                        "code": "ITEMINV_002",
                        "message": f"Ya existe el producto {numero_item}",
                        "solution": "Verificar los datos.",
                        "field": "item",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemRequiredFieldError(DocumentoItemError):
    """
    Error cuando falta un campo requerido.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Falta(n) dato(s) requerido(s)"
    default_code = "documento_item_required_field"

    def __init__(self, campo=None, detail=None, code=None):
        if detail is None:
            campo_nombre = campo or "campo"
            detail = {
                "message": "Falta(n) dato(s) requerido(s)",
                "errors": [
                    {
                        "code": "ITEMINV_004",
                        "message": "Se debe proporcionar un valor y ser válido.",
                        "solution": (
                            f"Proporcione un valor válido para el campo "
                            f"{campo_nombre}"
                        ),
                        "field": campo_nombre,
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemCreateError(DocumentoItemError):
    """
    Error al crear producto en el documento.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error al crear producto"
    default_code = "documento_item_create_error"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error al crear producto",
                "errors": [
                    {
                        "code": "ITEMINV_006",
                        "message": mensaje or "Error al crear producto.",
                        "solution": solucion
                        or "Verificar datos del producto. Recargar datos.",
                        "field": "item",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemAiuError(DocumentoItemError):
    """
    Error relacionado con AIU en items.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en AIU de items"
    default_code = "documento_item_aiu_error"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error en AIU de productos",
                "errors": [
                    {
                        "code": "ITEMINV_006",
                        "message": mensaje or "Error en AIU de productos.",
                        "solution": solucion
                        or "Verificar datos de AIU. Recargar datos.",
                        "field": "item",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemInUseError(DocumentoItemError):
    """
    Error cuando el item está siendo usado.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El producto está en uso, no se permite eliminar"
    default_code = "documento_item_in_use"

    def __init__(self, item_id=None, producto=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "El producto está en uso, no se permite eliminar",
                "errors": [
                    {
                        "code": "ITEMINV_005",
                        "message": f"El producto está en uso {item_id} - {producto}",
                        "solution": "Verificar los datos.",
                        "field": "item",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemSinItemsError(DocumentoItemError):
    """
    Error cuando el documento no tiene ítems.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Documento sin productos"
    default_code = "documento_item_sin_items"

    def __init__(self, documento_id=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Documento sin productos",
                "errors": [
                    {
                        "code": "ITEMINV_007",
                        "message": "El documento no tiene productos registrados.",
                        "solution": (
                            "Agregar productos al documento antes de realizar "
                            "la operación."
                        ),
                        "field": "documento",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)


class DocumentoItemValidationError(DocumentoItemError):
    """
    Error de validación en item.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error de validación del producto"
    default_code = "documento_item_validation_error"

    def __init__(self, mensaje=None, solucion=None, detail=None, code=None):
        if detail is None:
            detail = {
                "message": "Error de validación del producto",
                "errors": [
                    {
                        "code": "ITEMINV_008",
                        "message": mensaje or "Error de validación del producto.",
                        "solution": solucion or "Verificar los datos proporcionados.",
                        "field": "item",
                    }
                ],
            }
        super().__init__(detail=detail, code=code)
