"""Errores API — formas de pago / cuentas contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "registrar": "guardar la configuración de formas de pago",
    "consultar": "consultar la configuración de formas de pago",
    "modificar": "modificar la configuración de formas de pago",
    "eliminar": "eliminar configuraciones de formas de pago",
}

_CAMPO_ETIQUETA = {
    "forma_pago": "forma de pago",
    "clase_documento": "tipo de documento",
    "cuenta_contable": "cuenta contable",
}


class FormaPagoCuentaContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="FPPUC_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne los permisos necesarios en Formas de Pago."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class FormaPagoCuentaContableExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="FPPUC_002",
            message=(
                "Ya existe una cuenta contable configurada para esta forma de "
                "pago y este tipo de documento."
            ),
            solution=(
                "Busque el registro en la lista y actualice la cuenta contable "
                "asignada, o elija otra combinación."
            ),
            field="forma_pago",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class FormaPagoCuentaContableNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="FPPUC_003",
            message="No se encontró la configuración solicitada.",
            solution=(
                "Actualice la pantalla e intente nuevamente. Si el problema "
                "continúa, es posible que el registro haya sido eliminado."
            ),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class FormaPagoCuentaContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, "información obligatoria")
        super().__init__(
            code="FPPUC_004",
            message=f"Debe indicar la {label}.",
            solution="Complete toda la información obligatoria antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class FormaPagoCuentaContableEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="FPPUC_005",
            message="Esta configuración está en uso y no puede eliminarse.",
            solution=(
                "Verifique que no existan movimientos o procesos que la estén "
                "utilizando e intente nuevamente."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class FormaPagoCuentaContableDatosInvalidosError(ContabilidadError):
    def __init__(
        self,
        message: str = "La información ingresada no es válida.",
        field: str = "clase_documento",
        solution: str | None = None,
    ) -> None:
        super().__init__(
            code="FPPUC_006",
            message=message,
            solution=solution or "Revise los datos seleccionados e intente de nuevo.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
