"""Errores — informe certificado de ReteICA."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class CertificadoReteicaPermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CERRETEICA_001",
            message="No tiene permiso.",
            solution=(
                "Solicite al administrador el permiso para generar el certificado "
                "de ReteICA."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class CertificadoReteicaDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        super().__init__(
            code="CERRETEICA_004",
            message="Dato requerido.",
            solution=f"Indique el campo «{field}».",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CertificadoReteicaDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, *, field: str = "datos") -> None:
        super().__init__(
            code="CERRETEICA_006",
            message=message,
            solution="Verifique los datos enviados e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
