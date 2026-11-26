"""Errores API — config ReteICA."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "registrar": "guardar la configuración de ReteICA",
    "consultar": "consultar la configuración de ReteICA",
    "modificar": "modificar la configuración de ReteICA",
    "eliminar": "eliminar la configuración de ReteICA",
}

_CAMPO_ETIQUETA = {
    "tipo": "tipo (gasto o tipo_inventario)",
    "referencia_id": "referencia",
    "pct_ica": "porcentaje ICA",
}


class ConfigReteIcaPermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="ICA_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne los permisos de Contabilización automática → ReteICA."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ConfigReteIcaExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="ICA_002",
            message="Ya existe un % ICA configurado para esta referencia.",
            solution="Actualice el registro existente o elija otra referencia.",
            field="referencia_id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ConfigReteIcaNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="ICA_003",
            message="No se encontró la configuración de ReteICA solicitada.",
            solution="Actualice la pantalla e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ConfigReteIcaDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, "información obligatoria")
        super().__init__(
            code="ICA_004",
            message=f"Debe indicar {label}.",
            solution="Complete los campos obligatorios antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ConfigReteIcaDatosInvalidosError(ContabilidadError):
    def __init__(
        self,
        message: str = "La información ingresada no es válida.",
        field: str = "pct_ica",
        solution: str | None = None,
    ) -> None:
        super().__init__(
            code="ICA_006",
            message=message,
            solution=solution or "Revise los datos e intente de nuevo.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
