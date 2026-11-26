"""Errores API — cuentas bancarias / caja / cuentas contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "registrar": "guardar la configuración de cuentas bancarias / caja",
    "consultar": "consultar la configuración de cuentas bancarias / caja",
    "modificar": "modificar la configuración de cuentas bancarias / caja",
    "eliminar": "eliminar configuraciones de cuentas bancarias / caja",
}

_CAMPO_ETIQUETA = {
    "cuenta_bancaria_caja": "cuenta bancaria / caja",
    "cuenta_contable": "cuenta contable",
}


class CuentaBancariaCajaCuentaContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="CBCCU_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne los permisos necesarios en Cuentas Bancarias / Caja."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class CuentaBancariaCajaCuentaContableExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CBCCU_002",
            message=(
                "Ya existe una cuenta contable configurada para esta "
                "cuenta bancaria / caja."
            ),
            solution=(
                "Busque el registro en la lista y actualice la cuenta contable "
                "asignada, o elija otra cuenta bancaria / caja."
            ),
            field="cuenta_bancaria_caja",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CuentaBancariaCajaCuentaContableNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CBCCU_003",
            message="No se encontró la configuración solicitada.",
            solution=(
                "Actualice la pantalla e intente nuevamente. Si el problema "
                "continúa, es posible que el registro haya sido eliminado."
            ),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class CuentaBancariaCajaCuentaContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, "información obligatoria")
        super().__init__(
            code="CBCCU_004",
            message=f"Debe indicar la {label}.",
            solution="Complete toda la información obligatoria antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CuentaBancariaCajaCuentaContableEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CBCCU_005",
            message="Esta configuración está en uso y no puede eliminarse.",
            solution=(
                "Verifique que no existan movimientos o procesos que la estén "
                "utilizando e intente nuevamente."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CuentaBancariaCajaNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CBCCU_007",
            message="No se encontró la cuenta bancaria / caja indicada.",
            solution="Seleccione una cuenta bancaria / caja válida de la lista.",
            field="cuenta_bancaria_caja",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class CuentaBancariaCajaInactivaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CBCCU_008",
            message="La cuenta bancaria / caja indicada no está activa.",
            solution="Seleccione una cuenta bancaria / caja activa.",
            field="cuenta_bancaria_caja",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
