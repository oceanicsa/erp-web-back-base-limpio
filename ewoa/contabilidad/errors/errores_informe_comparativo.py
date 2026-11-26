"""Errores de informes comparativos contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ComparativoPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTCOMP_001",
            message="No tiene permiso para generar comparativos contables.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ComparativoDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "anio": "año",
            "cuenta_contable": "cuenta contable",
            "periodo_1": "período 1",
            "periodo_2": "período 2",
            "periodo": "período",
            "cuentas_1": "cuentas 1",
            "cuentas_2": "cuentas 2",
            "mes_inicial": "mes inicial",
            "mes_final": "mes final",
            "modo": "modo",
            "presentacion": "presentación",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="INFCTCOMP_002",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los parámetros requeridos del informe.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ComparativoDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "parametros") -> None:
        super().__init__(
            code="INFCTCOMP_003",
            message=message,
            solution="Corrija los parámetros e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
