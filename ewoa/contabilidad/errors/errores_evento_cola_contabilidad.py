"""
Errores API — consulta y reintento de eventos de cola contabilidad (F7).
"""

from rest_framework import status

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError


class EventoColaContabilidadPermissionError(ContabilidadError):
    def __init__(self, action: str = "consultar") -> None:
        super().__init__(
            code="CONT_EVT_001",
            message=f"No tiene permiso para {action} eventos de contabilización.",
            solution="Solicite permisos de documentos contables al administrador.",
            field="permiso",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class EventoColaContabilidadNoEncontradoError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CONT_EVT_002",
            message="Evento de cola no encontrado.",
            solution="Verifique el identificador del evento.",
            field="id",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class EventoColaContabilidadSinEmpresaError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CONT_EVT_003",
            message="No se pudo resolver la empresa del usuario.",
            solution="Inicie sesión con un usuario asociado a una empresa.",
            field="empresa",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class EventoColaContabilidadEstadoInvalidoError(ContabilidadError):
    def __init__(self, mensaje: str, *, solution: str) -> None:
        super().__init__(
            code="CONT_EVT_004",
            message=mensaje,
            solution=solution,
            field="estado",
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ContabilizacionMasivaPreguntaPreModuloError(ContabilidadError):
    def __init__(self, cantidad_pre_modulo: int) -> None:
        super().__init__(
            code="CONT_EVT_010",
            message=(
                f"Hay {cantidad_pre_modulo} documento(s) anteriores al módulo de "
                "contabilidad sin encolar. Indique si desea incluirlos."
            ),
            solution=(
                "Envíe incluir_pre_modulo en true o false para confirmar la acción."
            ),
            field="incluir_pre_modulo",
            status_code=status.HTTP_409_CONFLICT,
        )


class ContabilizacionMasivaConfirmarExclusionError(ContabilidadError):
    def __init__(self) -> None:
        super().__init__(
            code="CONT_EVT_011",
            message=(
                "Debe confirmar que no desea contabilizar documentos anteriores "
                "al módulo de contabilidad."
            ),
            solution="Envíe confirmar_exclusion_pre_modulo en true para continuar.",
            field="confirmar_exclusion_pre_modulo",
            status_code=status.HTTP_409_CONFLICT,
        )
