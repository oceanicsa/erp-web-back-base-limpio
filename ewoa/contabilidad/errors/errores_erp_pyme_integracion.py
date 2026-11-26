"""
Errores integración ERP Pyme.
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class ErpPymeIntegracionPermissionError(ContabilidadError):
    def __init__(self, action: str = "ver") -> None:
        super().__init__(
            code="ERPPYME_001",
            message=f"No tiene permiso para {action} la integración ERP Pyme.",
            solution="Solicite permiso de Plan de Cuentas al administrador.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ErpPymeIntegracionDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, field: str = "config") -> None:
        super().__init__(
            code="ERPPYME_002",
            message=message,
            solution="Revise la configuración e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ErpPymeIntegracionNoConfiguradaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="ERPPYME_003",
            message="La integración ERP Pyme no está configurada o está inactiva.",
            solution=(
                "Configure token, URL API y active la integración en Contabilidad."
            ),
            field="config",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ErpPymeEnvioNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="ERPPYME_004",
            message="Registro de envío ERP Pyme no encontrado.",
            solution="Verifique el identificador del historial.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ErpPymePayloadInvalidoError(ValueError):
    """
    Payload no enviable con mensaje legible para el usuario.
    """

    def __init__(self, message: str, *, solution: str = "") -> None:
        super().__init__(message)
        self.solution = (solution or "").strip()
