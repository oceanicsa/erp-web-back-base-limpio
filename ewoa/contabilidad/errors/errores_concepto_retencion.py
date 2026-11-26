"""Errores API — Conceptos de retención (CRET_001+)."""

from rest_framework import status
from rest_framework.exceptions import APIException


class ConceptoRetencionError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "CRET_000"
    default_detail = "Error en concepto de retención"

    def __init__(self, code: str, message: str, status_code: int | None = None):
        if status_code is not None:
            self.status_code = status_code
        super().__init__(detail={"code": code, "message": message}, code=code)


class ConceptoRetencionPermissionError(ConceptoRetencionError):
    def __init__(self):
        super().__init__(
            code="CRET_001",
            message="No tiene permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ConceptoRetencionNotFoundError(ConceptoRetencionError):
    def __init__(self):
        super().__init__(
            code="CRET_002",
            message="Concepto de retención no existe",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ConceptoRetencionAnioInvalidoError(ConceptoRetencionError):
    def __init__(self):
        super().__init__(
            code="CRET_003",
            message="Parámetro anio inválido",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
