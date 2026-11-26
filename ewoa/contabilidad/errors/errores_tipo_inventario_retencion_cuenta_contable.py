"""Errores API — tipos inventario / retenciones / cuentas contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "registrar": "guardar la configuración de retenciones del grupo de producto",
    "consultar": "consultar las retenciones contables de grupos de producto",
    "modificar": "modificar la configuración de retenciones del grupo de producto",
    "eliminar": "eliminar configuraciones de retenciones de grupos de producto",
}

_CAMPO_ETIQUETA = {
    "grupo_producto": "grupo de producto",
    "concepto_retencion": "concepto de retención",
    "clase_documento": "tipo de documento",
    "grupos_producto": "grupos de producto",
}


class TipoInventarioRetencionCuentaContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="TINVRETE_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne los permisos necesarios."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class TipoInventarioRetencionCuentaContableExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TINVRETE_002",
            message=(
                "Ya existe una configuración de retenciones para este grupo de "
                "producto y este tipo de documento."
            ),
            solution=(
                "Busque el registro en la lista y actualícelo, o elija otra "
                "combinación."
            ),
            field="grupo_producto",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoInventarioRetencionCuentaContableNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TINVRETE_003",
            message="No se encontró la configuración solicitada.",
            solution=(
                "Actualice la pantalla e intente nuevamente. Si el problema "
                "continúa, es posible que el registro haya sido eliminado."
            ),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class TipoInventarioRetencionCuentaContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, "información obligatoria")
        super().__init__(
            code="TINVRETE_004",
            message=f"Debe indicar {label}.",
            solution="Complete toda la información obligatoria antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoInventarioRetencionCuentaContableEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TINVRETE_005",
            message="Esta configuración está en uso y no puede eliminarse.",
            solution=(
                "Verifique que no existan movimientos o procesos que la estén "
                "utilizando e intente nuevamente."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoInventarioRetencionCuentaContableDatosInvalidosError(ContabilidadError):
    def __init__(
        self,
        message: str = "La información ingresada no es válida.",
        field: str = "clase_documento",
        solution: str | None = None,
    ) -> None:
        super().__init__(
            code="TINVRETE_006",
            message=message,
            solution=solution or "Revise los datos seleccionados e intente de nuevo.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
