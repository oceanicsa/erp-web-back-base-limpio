from rest_framework import status
from rest_framework.exceptions import APIException


class ParametrizacionDashboardError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "PARDASH_000"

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
            }
        )


class ParametrizacionDashboardPermissionError(ParametrizacionDashboardError):
    def __init__(self) -> None:
        super().__init__(
            code="PARDASH_001",
            message="No tiene permiso para configurar el dashboard.",
            solution="Solicite al administrador que realice este cambio.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ParametrizacionDashboardCodigoInvalidoError(ParametrizacionDashboardError):
    def __init__(self, codigo: str) -> None:
        super().__init__(
            code="PARDASH_002",
            message=f"El widget '{codigo}' no es válido.",
            solution="Use un código de widget soportado por el sistema.",
            field="codigo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
