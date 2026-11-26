"""Errores API — tipos de activo fijo / cuentas contables (HU-AF-05)."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "registrar": "guardar la configuración contable del tipo de activo fijo",
    "consultar": "consultar la configuración contable de tipos de activo fijo",
    "modificar": "modificar la configuración contable del tipo de activo fijo",
    "eliminar": "eliminar configuraciones contables de tipos de activo fijo",
}

_CAMPO_ETIQUETA = {
    "tipo_activo_fijo": "tipo de activo fijo",
    "cuenta_contable_activo": "cuenta contable del activo",
    "cuenta_contable_iva": "cuenta contable de IVA",
}


class TipoActivoFijoCuentaContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="TAFPUC_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne los permisos necesarios en Tipos de Activo Fijo / PUC."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class TipoActivoFijoCuentaContableExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TAFPUC_002",
            message=(
                "Ya existe una configuración contable para este tipo de activo fijo."
            ),
            solution=(
                "Busque el registro en la lista y actualícelo, o elija otro tipo."
            ),
            field="tipo_activo_fijo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoActivoFijoCuentaContableNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TAFPUC_003",
            message="No se encontró la configuración solicitada.",
            solution=(
                "Actualice la pantalla e intente nuevamente. Si el problema "
                "continúa, es posible que el registro haya sido eliminado."
            ),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class TipoActivoFijoCuentaContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, "información obligatoria")
        super().__init__(
            code="TAFPUC_004",
            message=f"Debe indicar {label}.",
            solution="Complete toda la información obligatoria antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoActivoFijoCuentaContableEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TAFPUC_005",
            message="Esta configuración está en uso y no puede eliminarse.",
            solution=(
                "Verifique que no existan movimientos o procesos que la estén "
                "utilizando e intente nuevamente."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoActivoFijoCuentaContableDatosInvalidosError(ContabilidadError):
    def __init__(
        self,
        message: str = "La información ingresada no es válida.",
        field: str = "tipo_activo_fijo",
        solution: str | None = None,
    ) -> None:
        super().__init__(
            code="TAFPUC_006",
            message=message,
            solution=solution or "Revise los datos seleccionados e intente de nuevo.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoActivoFijoNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TAFPUC_007",
            message="No se encontró el tipo de activo fijo.",
            solution="Seleccione un tipo de activo fijo válido de la lista.",
            field="tipo_activo_fijo",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class TipoActivoFijoInactivoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TAFPUC_008",
            message="El tipo de activo fijo seleccionado no está activo.",
            solution="Active el tipo de activo fijo o elija otro de la lista.",
            field="tipo_activo_fijo",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
