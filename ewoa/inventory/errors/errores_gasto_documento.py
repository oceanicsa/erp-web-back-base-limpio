"""Errores API — líneas de gasto en Factura de Compra (HU-02).

Códigos GASDOC_001 … GASDOC_008.
"""

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException


class GastoDocumentoError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "GASDOC_000"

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


class GastoDocumentoPermissionError(GastoDocumentoError):
    def __init__(self, action: str = "consultar") -> None:
        super().__init__(
            code="GASDOC_001",
            message=_("No tiene permiso para %(action)s líneas de gasto.")
            % {"action": action},
            solution=_(
                "Solicite al administrador el permiso correspondiente."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class GastoDocumentoNotFoundError(GastoDocumentoError):
    def __init__(self) -> None:
        super().__init__(
            code="GASDOC_002",
            message=_("La línea de gasto no existe."),
            solution=_("Verifique el identificador e intente nuevamente."),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class GastoDocumentoRequiredFieldError(GastoDocumentoError):
    def __init__(self, field: str) -> None:
        labels = {
            "documento_id": _("documento"),
            "gasto_id": _("gasto"),
            "valor_base": _("valor base"),
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="GASDOC_003",
            message=_("El campo %(field)s es obligatorio.") % {"field": label},
            solution=_(
                "Complete los datos obligatorios para poder guardar."
            ),
            field=field,
        )


class GastoDocumentoDatosInvalidosError(GastoDocumentoError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="GASDOC_004",
            message=message,
            solution=_(
                "Revise los valores ingresados e intente nuevamente."
            ),
            field=field,
        )


class GastoDocumentoNoEditableError(GastoDocumentoError):
    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            code="GASDOC_005",
            message=message or _("El documento no está en estado editable"),
            solution=_(
                "Abra el documento en edición o verifique el período."
            ),
            field="documento_id",
        )


class GastoDocumentoGastoInactivoError(GastoDocumentoError):
    def __init__(self) -> None:
        super().__init__(
            code="GASDOC_006",
            message=_("El gasto no está activo o no existe."),
            solution=_("Seleccione un gasto activo del catálogo."),
            field="gasto_id",
        )


class GastoDocumentoMezclaProductosError(GastoDocumentoError):
    def __init__(self) -> None:
        super().__init__(
            code="GASDOC_007",
            message=_(
                "Esta factura ya tiene líneas de producto. "
                "No se pueden mezclar productos y gastos en el mismo documento."
            ),
            solution=_(
                "Genere una factura de compra aparte para los gastos (RN-05)."
            ),
            field="documento_id",
        )


class GastoDocumentoModoInmutableError(GastoDocumentoError):
    def __init__(self) -> None:
        super().__init__(
            code="GASDOC_008",
            message=_(
                "El modo del documento (producto/gasto) no se puede cambiar "
                "porque ya fue contabilizado."
            ),
            solution=_(
                "No modifique el tipo de líneas de un documento interfazado "
                "(RN-06)."
            ),
            field="modo_detalle",
        )
