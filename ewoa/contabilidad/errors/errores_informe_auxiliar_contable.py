"""Errores del informe auxiliar contable."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class AuxiliarContablePermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTAUX_001",
            message="No tiene permiso para generar el auxiliar contable.",
            solution="Solicite al administrador el permiso de consulta de documentos contables.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class AuxiliarContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str, message: str, solution: str) -> None:
        super().__init__(
            code="INFCTAUX_004",
            message=message,
            solution=solution,
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class AuxiliarContablePresentacionInvalidaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTAUX_005",
            message="La presentación indicada no es válida.",
            solution="Use C, N, CC, NC o CN.",
            field="presentacion",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class AuxiliarContablePeriodoRangoInvalidoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="INFCTAUX_006",
            message="La fecha inicial no puede ser posterior a la fecha final.",
            solution="Verifique los valores de fecha_inicial y fecha_final.",
            field="fecha",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
