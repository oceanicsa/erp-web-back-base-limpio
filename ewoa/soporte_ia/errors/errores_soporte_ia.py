"""Errores API agente de soporte IA."""

from django.utils.translation import gettext as _

from rest_framework import status

from ewoa.ia.errors.errores_ia import IaError


class SoporteIaCupoAgotadoError(IaError):
    def __init__(self) -> None:
        super().__init__(
            code="SOPORTE_IA_001",
            message=_(
                "Se agotaron las preguntas disponibles del agente para este mes."
            ),
            solution=_(
                "Podrá volver a usar el agente al iniciar el próximo período "
                "mensual o contacte a soporte para ampliar su cupo."
            ),
            field="cupo",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class SoporteIaNoHabilitadaError(IaError):
    def __init__(self) -> None:
        super().__init__(
            code="SOPORTE_IA_002",
            message=_("El agente de soporte no está habilitado para su empresa."),
            solution=_("Contacte a soporte comercial."),
            field="soporte_ia",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class SoporteIaConfigError(IaError):
    def __init__(self) -> None:
        super().__init__(
            code="SOPORTE_IA_003",
            message=_("El agente no está configurado. Intente más tarde."),
            solution=_("Si persiste, contacte a soporte."),
            field="config",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
