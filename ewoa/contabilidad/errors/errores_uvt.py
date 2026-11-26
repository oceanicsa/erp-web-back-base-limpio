"""Errores API — UVTs (UVT_001 a UVT_006)."""

from rest_framework import status
from rest_framework.exceptions import APIException


class UvtError(APIException):
    """Error base para UVTs."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "UVT_000"
    default_detail = "Error en UVT"

    def __init__(self, code: str, message: str, status_code: int | None = None):
        if status_code is not None:
            self.status_code = status_code
        super().__init__(detail={"code": code, "message": message}, code=code)


class UvtPermissionError(UvtError):
    def __init__(self):
        super().__init__(
            code="UVT_001",
            message="No tiene permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class UvtAlreadyExistsError(UvtError):
    def __init__(self):
        super().__init__(code="UVT_002", message="UVT existente")


class UvtNotFoundError(UvtError):
    def __init__(self):
        super().__init__(
            code="UVT_003",
            message="UVT no existe",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class UvtRequiredFieldError(UvtError):
    def __init__(self):
        super().__init__(code="UVT_004", message="Dato requerido")


class UvtInUseError(UvtError):
    def __init__(self):
        super().__init__(code="UVT_005", message="UVT en uso")


class UvtValidationError(UvtError):
    def __init__(self):
        super().__init__(code="UVT_006", message="Datos no válidos")
