"""Errores del informe movimiento consulta (contabilidad)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class MovimientoConsultaPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTMVTO_001",
            message="No tiene permiso para consultar movimiento contable.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class MovimientoConsultaDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "fecha_inicial": "fecha inicial",
            "fecha_final": "fecha final",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="INFCTMVTO_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios de la consulta.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class MovimientoConsultaDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "movimiento_consulta") -> None:
        super().__init__(
            code="INFCTMVTO_006",
            message=message,
            solution="Corrija los parámetros e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
