"""Errores — informe de gastos (HU-03)."""

from rest_framework import status

from ewoa.inventory.errors.errores_gasto import GastoCatalogoError


class InformeGastosPermissionError(GastoCatalogoError):
    def __init__(self) -> None:
        super().__init__(
            code="GASINF_001",
            message="No tiene permiso para consultar el informe de gastos.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class InformeGastosDatosInvalidosError(GastoCatalogoError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="GASINF_002",
            message=message,
            solution="Revise los filtros e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
