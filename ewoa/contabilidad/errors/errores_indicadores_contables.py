"""
Errores API — dashboard Indicadores contables (HU-IND-001).

Códigos ``IND_001`` … ``IND_004``.
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class IndicadoresPermissionError(ContabilidadError):
    """IND_001 — Sin permiso de contabilidad para ver indicadores."""

    def __init__(self) -> None:
        super().__init__(
            code="IND_001",
            message="No tiene permiso para consultar los indicadores contables.",
            solution=(
                "Solicite el permiso contabilidad.view_indicadorescontables "
                "o acceso de superusuario."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class IndicadoresDatoRequeridoError(ContabilidadError):
    """IND_002 — Campo obligatorio ausente."""

    def __init__(self, field: str) -> None:
        super().__init__(
            code="IND_002",
            message=f"El campo {field.replace('_', ' ')} es obligatorio.",
            solution="Complete los datos obligatorios.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IndicadoresDatosInvalidosError(ContabilidadError):
    """IND_003 — Valor inválido."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="IND_003",
            message=message,
            solution="Revise los parámetros enviados.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IndicadoresPeriodoError(ContabilidadError):
    """IND_004 — Periodo inexistente o no resoluble."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            code="IND_004",
            message=message or "No se pudo resolver el período contable.",
            solution="Indique anio y mes de un período existente, o abra un período operativo.",
            field="periodo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
