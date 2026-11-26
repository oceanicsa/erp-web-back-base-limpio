"""Errores API — conceptos de venta / cuentas contables."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError

_PERMISO_ACCION_TEXTO = {
    "consultar": "consultar la configuración de conceptos de venta",
    "modificar": "modificar la configuración de conceptos de venta",
}


class ConfigConceptosVentaPermissionError(ContabilidadError):
    def __init__(self, action: str = "consultar") -> None:
        accion = _PERMISO_ACCION_TEXTO.get(action, "realizar esta operación")
        super().__init__(
            code="CONCVE_001",
            message=f"No tiene permiso para {accion}.",
            solution=(
                "Comuníquese con el administrador del sistema para que le "
                "asigne permisos en Contabilización automática."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ConfigConceptosVentaDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "payload") -> None:
        super().__init__(
            code="CONCVE_002",
            message=message,
            solution="Revise los datos enviados e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
