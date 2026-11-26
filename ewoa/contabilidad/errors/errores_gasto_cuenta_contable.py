"""
Errores API — gastos / cuentas contables (HU-04).
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "registrar": "guardar la configuración contable de gastos",
    "consultar": "consultar la configuración contable de gastos",
    "modificar": "modificar la configuración contable de gastos",
    "eliminar": "eliminar la configuración contable de gastos",
}

_CAMPO_ETIQUETA = {
    "gasto": "gasto",
    "cuenta_contable_gasto": "cuenta contable de gasto",
    "cuenta_contable_iva": "cuenta contable de IVA",
    "cuenta_contable": "cuenta contable de impuesto al consumo",
}


class GastoCuentaContablePermissionError(ContabilidadError):
    def __init__(self, action: str = "registrar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="GASPUC_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne los permisos necesarios en Contabilización automática → Gastos."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class GastoCuentaContableExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASPUC_002",
            message=("Ya existe una cuenta contable configurada para este gasto."),
            solution=(
                "Busque el registro en la lista y actualice las cuentas "
                "asignadas, o elija otro gasto."
            ),
            field="gasto",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class GastoCuentaContableNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASPUC_003",
            message="No se encontró la configuración de gasto solicitada.",
            solution=(
                "Actualice la pantalla e intente nuevamente. Si el problema "
                "continúa, es posible que el registro haya sido eliminado."
            ),
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class GastoCuentaContableDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        label = _CAMPO_ETIQUETA.get(field, "información obligatoria")
        super().__init__(
            code="GASPUC_004",
            message=f"Debe indicar la {label}.",
            solution="Complete toda la información obligatoria antes de guardar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class GastoCuentaContableEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASPUC_005",
            message="Esta configuración está en uso y no puede eliminarse.",
            solution=(
                "Verifique que no existan procesos que la estén utilizando "
                "e intente nuevamente."
            ),
            field="id",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class GastoCuentaContableDatosInvalidosError(ContabilidadError):
    def __init__(
        self,
        message: str = "La información ingresada no es válida.",
        field: str = "gasto",
        solution: str | None = None,
    ) -> None:
        super().__init__(
            code="GASPUC_006",
            message=message,
            solution=solution or "Revise los datos seleccionados e intente de nuevo.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class GastoImpuestoConsumoNoConfiguradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASPUC_007",
            message=(
                "No hay cuenta contable global configurada para el "
                "impuesto al consumo de gastos."
            ),
            solution=(
                "Configure la cuenta en Contabilidad → Contabilización "
                "automática → Gastos (impuesto al consumo)."
            ),
            field="cuenta_contable",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class GastoImpuestoIcuiNoConfiguradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASPUC_008",
            message=(
                "No hay cuenta contable global configurada para el " "ICUI en gastos."
            ),
            solution=(
                "Configure la cuenta en Contabilidad → Contabilización "
                "automática → Gastos (ICUI)."
            ),
            field="cuenta_contable",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class GastoImpuestoIbuaNoConfiguradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="GASPUC_009",
            message=(
                "No hay cuenta contable global configurada para el " "IBUA en gastos."
            ),
            solution=(
                "Configure la cuenta en Contabilidad → Contabilización "
                "automática → Gastos (IBUA)."
            ),
            field="cuenta_contable",
            status_code=status.HTTP_404_NOT_FOUND,
        )
