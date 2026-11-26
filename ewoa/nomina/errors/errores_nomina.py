"""
Errores API del módulo nómina.
"""

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException


class NominaError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "NOM_000"
    default_detail = "Error de validación de nómina"

    def __init__(  # pylint: disable=too-many-arguments
        self,
        *,
        code: str,
        message: str,
        solution: str,
        field: str,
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
        self.code = code


class NominaPermissionError(NominaError):
    def __init__(self, message="No tiene permiso para nómina"):
        super().__init__(
            code="NOM_001",
            message=message,
            solution="Comuníquese con el administrador y solicite acceso a nómina",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class NominaDuplicateError(NominaError):
    def __init__(
        self,
        field="identificacion",
        message="Ya existe un empleado con esa identificación.",
    ):
        super().__init__(
            code="NOM_002",
            message=message,
            solution="Verifique el valor e intente con uno distinto",
            field=field,
        )


class NominaNotFoundError(NominaError):
    def __init__(
        self,
        message=None,
        field="id",
    ):
        super().__init__(
            code="NOM_003",
            message=message or _("Registro de nómina no encontrado"),
            solution=_("Verifique el identificador solicitado"),
            field=field,
            status_code=status.HTTP_404_NOT_FOUND,
        )


class NominaRequiredFieldError(NominaError):
    def __init__(self, field: str, message: str | None = None):
        super().__init__(
            code="NOM_004",
            message=message or f"El campo {field} es obligatorio",
            solution="Complete el campo e intente nuevamente",
            field=field,
        )


class NominaInUseError(NominaError):
    def __init__(self, message="El registro está en uso y no puede eliminarse"):
        super().__init__(
            code="NOM_005",
            message=message,
            solution="Retire las dependencias asociadas antes de eliminar",
            field="id",
        )


class NominaValidationError(NominaError):
    def __init__(
        self,
        message: str,
        field: str = "general",
        solution: str | None = None,
    ):
        super().__init__(
            code="NOM_006",
            message=message,
            solution=solution or "Corrija los datos e intente nuevamente",
            field=field,
        )


class NominaContratoActivoError(NominaError):
    def __init__(
        self,
        message="El empleado ya tiene un contrato activo",
    ):
        super().__init__(
            code="NOM_007",
            message=message,
            solution="Retire o suspenda el contrato activo antes de crear uno nuevo",
            field="estado_contrato",
        )


class NominaValorLeyFaltanteError(NominaError):
    def __init__(self, codigo: str, fecha):
        super().__init__(
            code="NOM_014",
            message=(
                f"Falta el parámetro {codigo} vigente a {fecha}. " "Contacte a soporte."
            ),
            solution="Contacte a soporte para registrar el parámetro de ley.",
            field="valores_ley",
        )


class NominaNoListoError(NominaError):
    def __init__(self, faltantes: list[str] | None = None):
        detalle = ", ".join(faltantes) if faltantes else "datos de seguridad social"
        super().__init__(
            code="NOM_015",
            message=f"El contrato no está listo para liquidar: falta {detalle}",
            solution="Complete EPS, AFP, CCF y riesgo ARL en el contrato activo",
            field="contrato",
        )


class NominaYaLiquidadaError(NominaError):
    def __init__(self):
        super().__init__(
            code="NOM_016",
            message=(
                "La nómina ya está liquidada. Devuélvala a borrador para reliquidar."
            ),
            solution="Use la acción devolver a borrador y vuelva a liquidar",
            field="estado",
        )


class NominaPeriodoError(NominaError):
    def __init__(self, message: str):
        super().__init__(
            code="NOM_017",
            message=message,
            solution="Ajuste las fechas al tipo de nómina (mensual 30 / quincenal 15)",
            field="fecha_fin",
        )


class NominaConceptoSistemaError(NominaError):
    def __init__(
        self,
        message=(
            "No puede editar el código o el comportamiento de un concepto de sistema"
        ),
    ):
        super().__init__(
            code="NOM_018",
            message=message,
            solution=(
                "Cree un concepto personalizado o solicite el cambio en administración"
            ),
            field="codigo",
        )


class PilaBaseFaltanteError(NominaError):
    def __init__(self, message: str):
        super().__init__(
            code="NOM_024",
            message=message,
            solution="Liquide todas las nóminas del mes antes de armar la PILA",
            field="nominas",
        )


class NominaConceptoClaseError(NominaError):
    def __init__(self):
        super().__init__(
            code="NOM_019",
            message="Los conceptos personalizados solo pueden ser de clase empleado",
            solution="Use clase=empleado",
            field="clase",
        )
