"""Errores del informe balance general."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class BalanceGeneralPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTFINAN_001",
            message="No tiene permiso para consultar informes financieros.",
            solution="Solicite al administrador el permiso contabilidad.view_plandecuentas.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class BalanceGeneralDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str, message: str | None = None) -> None:
        labels = {
            "periodo_inicial": "período inicial",
            "periodo_final": "período final",
            "presentacion": "presentación",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="INFCTBG_001",
            message=message or f"El campo {label} es obligatorio.",
            solution="Complete los parámetros requeridos del informe.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class BalanceGeneralDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "parametros") -> None:
        super().__init__(
            code="INFCTBG_002",
            message=message,
            solution="Corrija los parámetros e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
