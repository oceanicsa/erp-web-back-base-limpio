"""Errores API — tipos inventario / cuentas contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "registrar": "guardar la configuración contable del tipo de inventario",
    "consultar": "consultar la configuración contable de tipos de inventario",
    "modificar": "modificar la configuración contable del tipo de inventario",
    "eliminar": "eliminar configuraciones contables de tipos de inventario",
}

_CAMPO_ETIQUETA = {
    "tipo_inventario": "tipo de inventario",
    "clase_documento": "tipo de documento",
    "cuenta_contable_proceso": "cuenta contable de proceso",
    "cuenta_contable_devoluciones_descuentos": ("cuenta contable de devoluciones"),
    "cuenta_contable_descuentos": "cuenta contable de descuentos",
    "cuenta_contable_inventario": "cuenta contable de inventario",
    "cuenta_contable_costo": "cuenta contable de costo",
    "tarifa_iva": "tarifa de IVA",
    "tarifa_inc": "tarifa de INC",
    "cuenta_contable_iva": "cuenta contable de IVA",
    "cuenta_contable": "cuenta contable",
    "tarifas_iva": "cuentas contables por tarifa de IVA",
    "tarifas_inc": "cuentas contables por tarifa de INC",
}


class TipoInventarioCuentaContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="TINVPUC_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne los permisos necesarios en Tipos de Inventario."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class TipoInventarioCuentaContableExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TINVPUC_002",
            message=(
                "Ya existe una configuración contable para este tipo de "
                "inventario y este tipo de documento."
            ),
            solution=(
                "Busque el registro en la lista y actualícelo, o elija otra "
                "combinación."
            ),
            field="tipo_inventario",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoInventarioCuentaContableNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TINVPUC_003",
            message="No se encontró la configuración solicitada.",
            solution=(
                "Actualice la pantalla e intente nuevamente. Si el problema "
                "continúa, es posible que el registro haya sido eliminado."
            ),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class TipoInventarioCuentaContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, "información obligatoria")
        super().__init__(
            code="TINVPUC_004",
            message=f"Debe indicar {label}.",
            solution="Complete toda la información obligatoria antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoInventarioCuentaContableEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="TINVPUC_005",
            message="Esta configuración está en uso y no puede eliminarse.",
            solution=(
                "Verifique que no existan movimientos o procesos que la estén "
                "utilizando e intente nuevamente."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class TipoInventarioCuentaContableDatosInvalidosError(ContabilidadError):
    def __init__(
        self,
        message: str = "La información ingresada no es válida.",
        field: str = "clase_documento",
        solution: str | None = None,
    ) -> None:
        super().__init__(
            code="TINVPUC_006",
            message=message,
            solution=solution or "Revise los datos seleccionados e intente de nuevo.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
