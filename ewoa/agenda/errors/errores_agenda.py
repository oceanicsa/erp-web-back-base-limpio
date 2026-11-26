from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import APIException


class AgendaError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = _("Error en agenda")
    default_code = "AGD_000"


class AgendaSlotNoDisponibleError(AgendaError):
    status_code = status.HTTP_409_CONFLICT

    def __init__(self):
        super().__init__(
            detail={
                "message": _("El horario no está disponible"),
                "errors": [
                    {
                        "code": "AGD_001",
                        "message": _("El horario no está disponible"),
                        "solution": _("Elija otro horario o profesional"),
                        "field": "inicio",
                    }
                ],
            }
        )


class AgendaConflictoConcurrenciaError(AgendaError):
    status_code = status.HTTP_409_CONFLICT

    def __init__(self):
        super().__init__(
            detail={
                "message": _("Ese horario acaba de ser reservado"),
                "errors": [
                    {
                        "code": "AGD_008",
                        "message": _("Ese horario acaba de ser reservado"),
                        "solution": _("Elija otro horario"),
                        "field": "inicio",
                    }
                ],
            }
        )


class AgendaServicioNoAgendableError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("El servicio no está disponible para agendar"),
                "errors": [
                    {
                        "code": "AGD_002",
                        "message": _("Servicio no agendable o sin duración"),
                        "solution": _("Configure el servicio en Agenda"),
                        "field": "producto_id",
                    }
                ],
            }
        )


class AgendaAntelacionError(AgendaError):
    def __init__(self, accion: str = "reservar"):
        super().__init__(
            detail={
                "message": _("No cumple la antelación mínima"),
                "errors": [
                    {
                        "code": "AGD_004",
                        "message": _("Antelación mínima no cumplida"),
                        "solution": _("Reintente con más horas de anticipación"),
                        "field": "inicio",
                    }
                ],
            }
        )


class AgendaCitaTerminalError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("La cita no se puede modificar"),
                "errors": [
                    {
                        "code": "AGD_005",
                        "message": _("Estado terminal"),
                        "solution": _("Consulte otra cita"),
                        "field": "estado",
                    }
                ],
            }
        )


class AgendaProfesionalRequeridoError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("Debe elegir un profesional"),
                "errors": [
                    {
                        "code": "AGD_006",
                        "message": _("Profesional obligatorio"),
                        "solution": _("Seleccione un vendedor"),
                        "field": "vendedor_id",
                    }
                ],
            }
        )


class AgendaFueraHorarioError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("Fuera del horario de atención"),
                "errors": [
                    {
                        "code": "AGD_003",
                        "message": _("Fuera de horario o cruza descanso"),
                        "solution": _("Elija un horario disponible"),
                        "field": "inicio",
                    }
                ],
            }
        )


class AgendaProfesionalSedeInvalidoError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("Profesional no válido para la sede"),
                "errors": [
                    {
                        "code": "AGD_014",
                        "message": _("Profesional no asignado a la sede"),
                        "solution": _("Seleccione otro vendedor"),
                        "field": "vendedor_id",
                    }
                ],
            }
        )


class AgendaTokenInvalidoError(AgendaError):
    status_code = status.HTTP_404_NOT_FOUND

    def __init__(self):
        super().__init__(
            detail={
                "message": _("Link de reservas no válido"),
                "errors": [
                    {
                        "code": "AGD_007",
                        "message": _("Token inválido"),
                        "solution": _("Solicite un nuevo enlace"),
                        "field": "token",
                    }
                ],
            }
        )


class AgendaFacturacionInactivaError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("Facturación desde agenda inactiva"),
                "errors": [
                    {
                        "code": "AGD_009",
                        "message": _("Facturación desde agenda inactiva"),
                        "solution": _("Active la opción en Configuración › Agenda"),
                        "field": "facturar_desde_agenda",
                    }
                ],
            }
        )


class AgendaNoAsistioAntesInicioError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("Aún no puede marcarse como no asistió"),
                "errors": [
                    {
                        "code": "AGD_011",
                        "message": _("Solo después del inicio de la cita"),
                        "solution": _("Espere a que pase la hora programada"),
                        "field": "estado",
                    }
                ],
            }
        )


class AgendaGestionTokenInvalidoError(AgendaError):
    status_code = status.HTTP_403_FORBIDDEN

    def __init__(self):
        super().__init__(
            detail={
                "message": _("No autorizado para gestionar esta cita"),
                "errors": [
                    {
                        "code": "AGD_012",
                        "message": _("Token de gestión inválido"),
                        "solution": _("Use el enlace de su confirmación"),
                        "field": "gestion_token",
                    }
                ],
            }
        )


class AgendaCitaNoEncontradaError(AgendaError):
    status_code = status.HTTP_404_NOT_FOUND

    def __init__(self):
        super().__init__(
            detail={
                "message": _("Cita no encontrada"),
                "errors": [
                    {
                        "code": "AGD_015",
                        "message": _("No existe la cita solicitada"),
                        "solution": _("Verifique el identificador"),
                        "field": "cita_id",
                    }
                ],
            }
        )


class AgendaBodegaConCitasError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("No se puede quitar la bodega de agenda"),
                "errors": [
                    {
                        "code": "AGD_013",
                        "message": _("Hay citas asociadas a esta bodega"),
                        "solution": _("Cancele o mueva las citas antes de desvincular"),
                        "field": "bodega_id",
                    }
                ],
            }
        )


class AgendaBodegaDuplicadaError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("La bodega ya está en agenda"),
                "errors": [
                    {
                        "code": "AGD_016",
                        "message": _("Bodega ya habilitada para agendar"),
                        "solution": _("Edite el horario existente"),
                        "field": "bodega_id",
                    }
                ],
            }
        )


AgendaSedeConCitasError = AgendaBodegaConCitasError


class AgendaAceptaDatosRequeridoError(AgendaError):
    def __init__(self):
        super().__init__(
            detail={
                "message": _("Debe aceptar el tratamiento de datos personales"),
                "errors": [
                    {
                        "code": "AGD_010",
                        "message": _("Aceptación de datos obligatoria"),
                        "solution": _("Marque la casilla para continuar"),
                        "field": "acepta_datos",
                    }
                ],
            }
        )


class AgendaConfigVendedoresBodegaError(AgendaError):
    def __init__(self, *, bodega_nombre: str, bodega_id: int):
        super().__init__(
            detail={
                "message": _("Falta profesional en cobro y cupos"),
                "errors": [
                    {
                        "code": "AGD_020",
                        "message": _("Agrega al menos un profesional en «%(bodega)s».")
                        % {"bodega": bodega_nombre},
                        "solution": _(
                            "Pestaña Cobro y cupos: seleccione uno o más profesionales."
                        ),
                        "field": "vendedores_por_bodega",
                        "tab": "cobro_cupos",
                        "bodega_id": bodega_id,
                    }
                ],
            }
        )


class AgendaHorarioDiaInvalidoError(AgendaError):
    def __init__(self, *, dia_semana: int):
        super().__init__(
            detail={
                "message": _("Horario de atención incompleto"),
                "errors": [
                    {
                        "code": "AGD_021",
                        "message": _(
                            "Indique apertura y cierre o marque el día como cerrado."
                        ),
                        "solution": _("Pestaña Puntos y horario: revise el día."),
                        "field": "dia_semana",
                        "tab": "puntos_horario",
                        "dia_semana": dia_semana,
                    }
                ],
            }
        )
