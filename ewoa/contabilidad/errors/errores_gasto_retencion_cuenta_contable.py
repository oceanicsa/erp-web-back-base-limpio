"""Errores API — gastos / retenciones / cuentas contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "registrar": "guardar la retención contable de gastos",
    "consultar": "consultar la retención contable de gastos",
    "modificar": "modificar la retención contable de gastos",
    "eliminar": "eliminar la retención contable de gastos",
}

_CAMPO_ETIQUETA = {
    "gasto": "gasto",
    "concepto_retencion": "concepto de retención",
    "cuenta_retefuente_declarante": "cuenta retefuente declarante",
    "cuenta_retefuente_no_declarante": "cuenta retefuente no declarante",
    "cuenta_reteica_declarante": "cuenta reteICA declarante",
    "cuenta_reteica_no_declarante": "cuenta reteICA no declarante",
}


class GastoRetencionCuentaContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="GASRETE_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne los permisos necesarios en Contabilización automática → Gastos."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class GastoRetencionCuentaContableExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASRETE_002",
            message="Ya existe una retención configurada para este gasto.",
            solution=(
                "Busque el registro en la lista y actualice el concepto "
                "o las cuentas, o elija otro gasto."
            ),
            field="gasto",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class GastoRetencionCuentaContableNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASRETE_003",
            message="No se encontró la configuración de retención del gasto.",
            solution=(
                "Actualice la pantalla e intente nuevamente. Si el problema "
                "continúa, es posible que el registro haya sido eliminado."
            ),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class GastoRetencionCuentaContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, "información obligatoria")
        super().__init__(
            code="GASRETE_004",
            message=f"Debe indicar la {label}.",
            solution="Complete concepto y cuentas contables antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class GastoRetencionCuentaContableEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASRETE_005",
            message="Esta configuración está en uso y no puede eliminarse.",
            solution=(
                "Verifique que no existan procesos que la estén utilizando "
                "e intente nuevamente."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class GastoRetencionCuentaContableDatosInvalidosError(ContabilidadError):
    def __init__(
        self,
        message: str = "La información ingresada no es válida.",
        field: str = "gasto",
        solution: str | None = None,
    ) -> None:
        super().__init__(
            code="GASRETE_006",
            message=message,
            solution=solution or "Revise los datos seleccionados e intente de nuevo.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
