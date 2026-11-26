"""Errores del informe saldos por fecha (contabilidad)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class SaldosFechaPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTSFC_001",
            message="No tiene permiso para consultar el informe de saldos por fecha.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class SaldosFechaDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "fecha_inicial": "fecha inicial",
            "fecha_final": "fecha final",
            "cuenta_contable": "cuenta contable",
            "presentacion": "presentación",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="INFCTSFC_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios del informe.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class SaldosFechaDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "saldos_fecha_cuenta") -> None:
        super().__init__(
            code="INFCTSFC_006",
            message=message,
            solution="Corrija los parámetros e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
