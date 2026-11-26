"""Errores API — reglas depreciación activo fijo (tenant)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ReglaDepreciacionPermissionError(ContabilidadError):
    def __init__(self, action: str = "adicionar") -> None:
        super().__init__(
            code="REGRDEP_001",
            message="No tiene permiso.",
            solution=(
                "Solicite al administrador el permiso correspondiente "
                "en Tipos de activo."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ReglaDepreciacionExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="REGRDEP_002",
            message="Tipo de activo existente.",
            solution="Ya existe un registro con este código.",
            field="codigo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ReglaDepreciacionNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="REGRDEP_003",
            message="Tipo de activo no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ReglaDepreciacionDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "codigo": "código",
            "descripcion": "descripción",
            "vida_util_meses": "vida útil (meses)",
            "coeficiente_anual": "coeficiente anual",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="REGRDEP_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ReglaDepreciacionDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="REGRDEP_005",
            message=message,
            solution="Revise los valores ingresados e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ReglaDepreciacionEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="REGRDEP_006",
            message="No se puede eliminar el tipo de activo.",
            solution="El tipo está en uso en activos fijos depreciables.",
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
