from django.urls import path

from ewoa.agenda.views.checkout_views import AgendaCheckoutOpcionesView
from ewoa.agenda.views.cita_views import (
    AgendaCitaCancelarView,
    AgendaCitaDetalleView,
    AgendaCitaLlegoView,
    AgendaCitaMarcarAtendidaView,
    AgendaCitaMarcarPagadaView,
    AgendaCitaNoAsistioView,
    AgendaCitaPayloadPosView,
    AgendaCitaReprogramarView,
    AgendaCitasResumenDiaView,
    AgendaCitasView,
    AgendaDisponibilidadFechasView,
    AgendaDisponibilidadSlotsView,
)
from ewoa.agenda.views.cliente_views import AgendaClientePorDocumentoView
from ewoa.agenda.views.config_views import (
    AgendaConfigLinkReservasView,
    AgendaConfigRegenerarTokenView,
    AgendaConfigView,
)
from ewoa.agenda.views.sede_views import (
    AgendaSedeDetalleView,
    AgendaSedeHorarioView,
    AgendaSedesView,
)
from ewoa.agenda.views.servicio_views import AgendaServiciosView

urlpatterns = [
    path("config/", AgendaConfigView.as_view(), name="agenda-config"),
    path("config/link-reservas/", AgendaConfigLinkReservasView.as_view()),
    path("config/regenerar-token/", AgendaConfigRegenerarTokenView.as_view()),
    path("bodegas/", AgendaSedesView.as_view()),
    path("bodegas/<int:pk>/", AgendaSedeDetalleView.as_view()),
    path("bodegas/<int:pk>/horario/", AgendaSedeHorarioView.as_view()),
    path("sedes/", AgendaSedesView.as_view()),
    path("sedes/<int:pk>/", AgendaSedeDetalleView.as_view()),
    path("sedes/<int:pk>/horario/", AgendaSedeHorarioView.as_view()),
    path("servicios/", AgendaServiciosView.as_view()),
    path("disponibilidad/fechas/", AgendaDisponibilidadFechasView.as_view()),
    path("disponibilidad/slots/", AgendaDisponibilidadSlotsView.as_view()),
    path("checkout-opciones/", AgendaCheckoutOpcionesView.as_view()),
    path("clientes/por-documento/", AgendaClientePorDocumentoView.as_view()),
    path("citas/", AgendaCitasView.as_view()),
    path("citas/resumen-dia/", AgendaCitasResumenDiaView.as_view()),
    path("citas/<int:pk>/", AgendaCitaDetalleView.as_view()),
    path("citas/<int:pk>/reprogramar/", AgendaCitaReprogramarView.as_view()),
    path("citas/<int:pk>/payload-pos/", AgendaCitaPayloadPosView.as_view()),
    path("citas/<int:pk>/llego/", AgendaCitaLlegoView.as_view()),
    path("citas/<int:pk>/no-asistio/", AgendaCitaNoAsistioView.as_view()),
    path("citas/<int:pk>/cancelar/", AgendaCitaCancelarView.as_view()),
    path("citas/<int:pk>/marcar-atendida/", AgendaCitaMarcarAtendidaView.as_view()),
    path("citas/<int:pk>/marcar-pagada/", AgendaCitaMarcarPagadaView.as_view()),
]
