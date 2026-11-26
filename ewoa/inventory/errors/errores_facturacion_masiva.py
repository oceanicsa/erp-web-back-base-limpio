"""
Errores API — facturación masiva.
"""

from django.utils.translation import gettext as _
from rest_framework import status


class FacturacionMasivaError(Exception):
    def __init__(  # pylint: disable=too-many-arguments
        self,
        *,
        message: str,
        solution: str = "",
        field: str = "",
        code: str = "FMAS_001",
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ):
        self.status_code = status_code
        self.detail = {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": message,
                    "solution": solution,
                    "field": field,
                }
            ],
        }
        super().__init__(message)


class FacturacionMasivaPermissionError(FacturacionMasivaError):
    def __init__(self, *, action: str = "operar"):
        super().__init__(
            message=_("No tiene permiso para %(action)s en facturación masiva.")
            % {"action": action},
            solution=_("Solicite al administrador los permisos de facturación masiva."),
            code="FMAS_002",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class FacturacionMasivaModuloInactivoError(FacturacionMasivaError):
    def __init__(self):
        super().__init__(
            message=_("La facturación masiva no está habilitada en la empresa."),
            solution=_(
                "Active la opción «Usar facturación masiva» en configuraciones."
            ),
            field="usar_facturacion_masiva",
            code="FMAS_003",
        )


class FacturacionMasivaNotFoundError(FacturacionMasivaError):
    def __init__(self, *, field: str = "id"):
        super().__init__(
            message=_("Registro de facturación masiva no encontrado."),
            field=field,
            code="FMAS_004",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class FacturacionMasivaEnCursoError(FacturacionMasivaError):
    def __init__(self):
        super().__init__(
            message=_("Ya hay una ejecución de facturación masiva en curso."),
            solution=_("Consulte el estado o espere a que finalice."),
            field="ejecucion",
            code="FMAS_005",
        )
