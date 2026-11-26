"""Errores del informe balance de prueba."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class BalancePruebaPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTFINAN_001",
            message="No tiene permiso para generar informes financieros.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class BalancePruebaDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "periodo_inicial": "periodo inicial",
            "periodo_final": "periodo final",
            "periodo_inicial.anio": "año del periodo inicial",
            "periodo_inicial.mes": "mes del periodo inicial",
            "periodo_final.anio": "año del periodo final",
            "periodo_final.mes": "mes del periodo final",
            "presentacion": "presentación",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="INFCTFINAN_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios del informe.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class BalancePruebaDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "balance_prueba") -> None:
        super().__init__(
            code="INFCTFINAN_006",
            message=message,
            solution="Corrija los parámetros e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
