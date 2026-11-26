"""Errores — informe certificado de retención en la fuente."""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class CertificadoRetefuentePermissionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CERRETEF_001",
            message="No tiene permiso.",
            solution=(
                "Solicite al administrador el permiso para generar el certificado "
                "de retención en la fuente."
            ),
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class CertificadoRetefuenteDatoRequeridoError(ContabilidadError):
    def __init__(self, field: str) -> None:
        super().__init__(
            code="CERRETEF_004",
            message="Dato requerido.",
            solution=f"Indique el campo «{field}».",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CertificadoRetefuenteDatosInvalidosError(ContabilidadError):
    def __init__(self, message: str, *, field: str = "datos") -> None:
        super().__init__(
            code="CERRETEF_006",
            message=message,
            solution="Verifique los datos enviados e intente nuevamente.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class CertificadoRetefuenteEmailError(ContabilidadError):
    def __init__(
        self, message: str = "No fue posible enviar el correo electrónico."
    ) -> None:
        super().__init__(
            code="CERRETEF_007",
            message=message,
            solution="Verifique el correo del tercero o intente sin envío por email.",
            field="enviar_por_email",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )
