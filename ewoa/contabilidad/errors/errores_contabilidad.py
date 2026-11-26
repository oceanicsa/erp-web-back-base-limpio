"""
Errores API uniformes para el módulo de contabilidad.
"""

from rest_framework import status
from rest_framework.exceptions import APIException


class ContabilidadError(APIException):
    """
    Error API reutilizable (mismo formato que CxC, IA y otros módulos).
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "CONT_000"

    def __init__(  # pylint: disable=too-many-arguments
        self,
        *,
        code: str,
        message: str,
        solution: str,
        field: str | None = None,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ):
        self.status_code = status_code
        super().__init__(
            detail={
                "message": message,
                "errors": [
                    {
                        "code": code,
                        "message": message,
                        "solution": solution,
                        "field": field,
                    }
                ],
            },
            code=code,
        )


class PlanDeCuentasPermissionError(ContabilidadError):
    def __init__(self, action: str = "adicionar") -> None:
        super().__init__(
            code="PUC_001",
            message=f"No tiene permiso para {action} cuentas contables.",
            solution=(
                "Solicite al administrador el permiso correspondiente en "
                "Plan de Cuentas."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class PlanDeCuentasCuentaExistenteError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="PUC_002",
            message="Cuenta contable existente.",
            solution="Use un código de cuenta contable que no exista.",
            field="cuenta_contable",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class PlanDeCuentasDatosRequeridosError(ContabilidadError):
    def __init__(self, field: str) -> None:
        labels = {
            "cuenta_contable": "cuenta contable",
            "descripcion": "descripción",
            "descripcion_detalle": "descripción de la cuenta detalle",
            "tipo_cuenta": "tipo de cuenta",
            "naturaleza": "naturaleza",
            "requiere_nit": "requiere NIT",
            "requiere_centro_costo": "requiere centro de costo",
            "cuenta_padre_id": "cuenta padre",
        }
        label = labels.get(field, field.replace("_", " "))
        super().__init__(
            code="PUC_004",
            message=f"El campo {label} es obligatorio.",
            solution="Complete los datos obligatorios para poder guardar la cuenta.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class PlanDeCuentasEnUsoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="PUC_005",
            message="Cuenta contable en uso.",
            solution=("Verifique los movimientos asociados e intente nuevamente."),
            field="cuenta_contable",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class PlanDeCuentasDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "cuenta_contable") -> None:
        super().__init__(
            code="PUC_006",
            message=message,
            solution="Corrija los datos y vuelva a intentar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class PlanDeCuentasInactivaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="PUC_007",
            message=(
                "La cuenta contable está inactiva. No se permite registrar "
                "movimientos en cuentas inactivas."
            ),
            solution=("Active la cuenta en el Plan de Cuentas antes de utilizarla."),
            field="cuenta_contable",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class PlanDeCuentasNoEncontradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="PUC_003",
            message="Cuenta contable no existe.",
            solution="Verifique el identificador e intente nuevamente.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class PlanDeCuentasTipoMovimientoRequeridaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="PUC_020",
            message=(
                "La cuenta es de tipo mayor y no se permite registrar movimientos. "
                "Solo se pueden usar cuentas de tipo detalle."
            ),
            solution=(
                "Seleccione una cuenta de tipo detalle (movimiento) en el "
                "Plan de Cuentas."
            ),
            field="cuenta_contable",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
