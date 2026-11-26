"""Errores API uniformes para el módulo de consultas IA."""

import logging

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.exceptions import APIException

logger = logging.getLogger(__name__)

MENSAJE_ANALISIS_SIN_DATOS = (
    "No se encontraron datos para analizar con los filtros elegidos. "
    "Revise el periodo e intente de nuevo."
)
MENSAJE_ANALISIS_MOTOR = (
    "No se pudo completar el análisis. Intente de nuevo en unos minutos."
)


class IaError(APIException):
    """Error API reutilizable (mismo formato que CxC y otros módulos)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "IA_000"

    def __init__(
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


class IaFuncionalidadNoHabilitadaError(IaError):
    """HU-008: plan o empresa sin IA activa."""

    def __init__(self) -> None:
        from django.conf import settings

        telefono = getattr(settings, "IA_CONTACTO_COMERCIAL", "3173669047")
        super().__init__(
            code="IA_001",
            message=(
                "Esta funcionalidad de IA no está habilitada en tu plan actual. "
                f"Por favor contacta a tu asesor comercial para activarla {telefono}."
            ),
            solution=(
                "Contacte a comercial o soporte para activar OceanicIA "
                "en su empresa."
            ),
            field="ia_habilitado",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class IaPermisoDenegadoError(IaError):
    """HU-007 / HU-008: usuario sin acceso al asistente."""

    def __init__(self) -> None:
        super().__init__(
            code="IA_002",
            message="No tiene permiso para usar el asistente de IA.",
            solution=(
                "Solicite al administrador de la empresa que habilite "
                "su usuario en OceanicIA."
            ),
            field="usuario",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class IaCupoAgotadoError(IaError):
    """OP-004: límite mensual alcanzado."""

    def __init__(self) -> None:
        super().__init__(
            code="IA_003",
            message=_(
                "Ha excedido el límite de preguntas permitido este mes. "
                "Si desea continuar la conversación, por favor contacte a comercial."
            ),
            solution=_(
                "Contacte a comercial para ampliar el cupo de consultas IA."
            ),
            field="cupo",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class IaVigenciaVencidaError(IaError):
    """Periodo de consultas IA vencido."""

    def __init__(self) -> None:
        super().__init__(
            code="IA_015",
            message=_(
                "El periodo de consultas IA ha vencido. "
                "Contacte a comercial o soporte para renovar su cupo."
            ),
            solution=_(
                "Contacte a comercial o soporte para renovar la vigencia "
                "de OceanicIA."
            ),
            field="vigencia",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class IaPreguntaVaciaError(IaError):
    def __init__(self) -> None:
        super().__init__(
            code="IA_008",
            message="La pregunta no puede estar vacía.",
            solution="Escriba su consulta en lenguaje natural.",
            field="pregunta",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IaSqlNoSeguraError(IaError):
    def __init__(self, *, motivo: str) -> None:
        super().__init__(
            code="IA_004",
            message=f"La consulta generada no es válida: {motivo}",
            solution="Reformule la pregunta o confirme los filtros con el asistente.",
            field="sql",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IaMicroservicioError(IaError):
    def __init__(self, *, motivo: str) -> None:
        logger.warning("IA_005: %s", motivo)
        super().__init__(
            code="IA_005",
            message=MENSAJE_ANALISIS_MOTOR,
            solution="Intente de nuevo en unos minutos.",
            field="microservicio",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )


class IaContratoMicroservicioError(IaError):
    def __init__(self, *, motivo: str) -> None:
        super().__init__(
            code="IA_009",
            message=(
                "La respuesta del microservicio no cumple el contrato "
                f"esperado: {motivo}"
            ),
            solution="Revise el payload devuelto por el microservicio IA.",
            field="microservicio",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )


class IaAccionNoRegistradaError(IaError):
    def __init__(self, *, action_name: str) -> None:
        super().__init__(
            code="IA_010",
            message=(
                f"La acción '{action_name}' no está registrada "
                "en el catálogo del ERP."
            ),
            solution=(
                "Agregue la acción al catálogo de reportes o solicite "
                "una acción soportada."
            ),
            field="action_name",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IaAccionNoEjecutableError(IaError):
    def __init__(self, *, motivo: str) -> None:
        self.motivo = motivo
        super().__init__(
            code="IA_011",
            message=motivo,
            solution=(
                "Verifique la configuración del catálogo y los "
                "parámetros enviados."
            ),
            field="action",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IaConfirmacionSqlInvalidaError(IaError):
    def __init__(self, *, motivo: str) -> None:
        self.motivo = motivo
        super().__init__(
            code="IA_012",
            message=motivo,
            solution=(
                "Confirme unicamente la ultima consulta propuesta por el asistente "
                "o solicite una nueva consulta."
            ),
            field="sql_propuesto",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IaConfirmacionAccionInvalidaError(IaError):
    def __init__(self, *, motivo: str) -> None:
        self.motivo = motivo
        super().__init__(
            code="IA_014",
            message=motivo,
            solution=(
                "Confirme únicamente la última acción propuesta por el asistente "
                "o solicite una nueva creación."
            ),
            field="accion_propuesta",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IaConfiguracionInvalidaError(IaError):
    def __init__(self, *, motivo: str, field: str | None = None) -> None:
        super().__init__(
            code="IA_013",
            message=f"La configuración de OceanicIA no es válida: {motivo}",
            solution="Revise los campos enviados y vuelva a intentar.",
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class IaInformeIaCupoAgotadoError(IaError):
    def __init__(self) -> None:
        super().__init__(
            code="IA_017",
            message=(
                "Ha alcanzado el límite de análisis IA sobre informes este mes. "
                "El cupo se renueva el primer día del mes siguiente."
            ),
            solution="Espere la renovación mensual o contacte a comercial.",
            field="cupo_informe_ia",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class IaInformeIaNoHabilitadoError(IaError):
    def __init__(self) -> None:
        super().__init__(
            code="IA_018",
            message=(
                "El análisis IA sobre informes no está habilitado "
                "para su empresa."
            ),
            solution="Contacte a su asesor comercial para activar el servicio.",
            field="informe_ia_activo",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class IaInformeAnalisisInvalidoError(IaError):
    def __init__(
        self,
        *,
        motivo: str,
        field: str | None = None,
        mensaje_usuario: str | None = None,
    ) -> None:
        if mensaje_usuario:
            logger.info("IA_016: %s", motivo)
        super().__init__(
            code="IA_016",
            message=mensaje_usuario
            or f"No se puede analizar el informe: {motivo}",
            solution=(
                "Revise los filtros del informe e intente de nuevo. "
                "Si el PDF muestra datos, vuelva a generar el análisis."
            ),
            field=field,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
