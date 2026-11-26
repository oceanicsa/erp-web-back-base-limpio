"""Errores API — abonos de separado."""

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException


class SeparadoAbonoError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "separado_abono_error"


class SeparadoAbonoPermissionError(SeparadoAbonoError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "separado_abono_permission"

    def __init__(self, action: str = "create"):
        super().__init__(
            {
                "message": _("Sin permiso para abonos de separado"),
                "errors": [
                    {
                        "code": "SEPAB_001",
                        "message": _("No tiene permiso para esta operación."),
                        "solution": _("Solicite permisos de pago en inventario."),
                        "field": action,
                    }
                ],
            }
        )


class SeparadoAbonoNotFoundError(SeparadoAbonoError):
    status_code = status.HTTP_404_NOT_FOUND

    def __init__(self):
        super().__init__(
            {
                "message": _("Abono no encontrado"),
                "errors": [
                    {
                        "code": "SEPAB_002",
                        "message": _("No existe el abono indicado."),
                        "solution": _("Verifique el identificador."),
                        "field": "abono_id",
                    }
                ],
            }
        )


class SeparadoAbonoReglaNegocioError(SeparadoAbonoError):
    def __init__(self, code: str, mensaje: str, solucion: str, campo: str):
        msg = _(mensaje)
        sol = _(solucion)
        super().__init__(
            {
                "message": msg,
                "errors": [
                    {
                        "code": code,
                        "message": msg,
                        "solution": sol,
                        "field": campo,
                    }
                ],
            }
        )
