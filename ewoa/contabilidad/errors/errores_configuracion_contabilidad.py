"""Errores de configuración funcional contabilidad."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ConfiguracionContabilidadPermissionError(ContabilidadError):
    def __init__(self, action: str = "ver") -> None:
        super().__init__(
            code="CTCFG_001",
            message=f"No tiene permiso para {action} la configuración de contabilidad.",
            solution="Solicite al administrador el permiso correspondiente en Plan de Cuentas.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ConfiguracionContabilidadDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "firmas") -> None:
        super().__init__(
            code="CTCFG_002",
            message=message,
            solution="Revise los datos enviados e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
