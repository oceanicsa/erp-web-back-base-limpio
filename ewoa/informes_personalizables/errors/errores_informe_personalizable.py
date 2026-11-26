from rest_framework import status
from rest_framework.exceptions import APIException


class InformePersonalizableError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Error en informe personalizable"
    default_code = "informe_personalizable_error"
    error_code = "INFP_000"

    def __init__(self, detail=None, code=None, campo=None, mensaje=None, solucion=None):
        if detail is None:
            detail = self._build_detail(campo, mensaje, solucion)
        super().__init__(detail=detail, code=code)

    def _build_detail(self, campo=None, mensaje=None, solucion=None) -> dict:
        return {
            "message": self.default_detail,
            "errors": [
                {
                    "code": self.error_code,
                    "message": mensaje or self.default_detail,
                    "solution": solucion or "Revise los datos e intente de nuevo.",
                    "field": campo or "campo",
                }
            ],
        }


class InformePersonalizablePermissionError(InformePersonalizableError):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "No tiene permiso para informes personalizables"
    default_code = "informe_personalizable_permission"
    error_code = "INFP_001"

    def __init__(self):
        super().__init__(
            campo="permiso",
            mensaje="No tiene permiso para informes personalizables.",
            solucion="Solicite el permiso al administrador.",
        )


class InformePersonalizableNotFoundError(InformePersonalizableError):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Estructura de informe no encontrada"
    default_code = "informe_personalizable_not_found"
    error_code = "INFP_002"

    def __init__(self):
        super().__init__(
            campo="id",
            mensaje="La estructura de informe no existe o no le pertenece.",
            solucion="Recargue la lista de informes guardados.",
        )


class InformePersonalizableDatosInvalidosError(InformePersonalizableError):
    default_detail = "Datos inválidos"
    default_code = "informe_personalizable_datos_invalidos"
    error_code = "INFP_003"

    def __init__(self, mensaje: str, campo: str = "campo"):
        super().__init__(
            campo=campo,
            mensaje=mensaje,
            solucion="Corrija el valor e intente de nuevo.",
        )
