"""Errores API — columnas destino exógena (tenant)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ExogenaColumnaDestinoPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="EXOCOL_001",
            message="No tiene permiso.",
            solution="Solicite el permiso para consultar columnas destino exógena.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )
