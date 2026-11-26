"""Errores — informe compras de activos fijos (HU-AF-04)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class InformeComprasActivoFijoPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="AFINF_001",
            message="No tiene permiso para consultar el informe de compras de activos fijos.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class InformeComprasActivoFijoDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="AFINF_002",
            message=message,
            solution="Revise los filtros e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
