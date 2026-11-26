"""
Errores API — maestro activos fijos (HU-AF-02).

Códigos AF_001 … AF_006.
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ActivoFijoPermissionError(ContabilidadError):
    def __init__(self, action: str = "consultar") -> None:
        super().__init__(
            code="AF_001",
            message=f"No tiene permiso para {action} activos fijos.",
            solution="Solicite al administrador el permiso correspondiente.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ActivoFijoNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="AF_002",
            message="Activo fijo no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ActivoFijoDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "descripcion": "descripción",
            "regla_depreciacion_id": "tipo de activo",
            "tipo_activo_fijo_id": "tipo de activo",
            "tipo_activo_fijo": "tipo de activo",
            "vida_util": "vida útil",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="AF_003",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ActivoFijoDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(
            code="AF_004",
            message=message,
            solution="Revise los valores ingresados e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ActivoFijoTipoInactivoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="AF_005",
            message="El tipo de activo fijo no está activo.",
            solution="Seleccione un tipo activo del catálogo.",
            field="tipo_activo_fijo_id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ActivoFijoEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="AF_006",
            message="No se puede eliminar el activo fijo.",
            solution=(
                "El activo tiene movimientos de compra asociados. "
                "Inactívelo en lugar de eliminarlo."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
