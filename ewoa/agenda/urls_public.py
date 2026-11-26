from django.urls import path

from ewoa.agenda.views.checkout_views import AgendaPublicCheckoutOpcionesView
from ewoa.agenda.views.public_views import (
    AgendaPublicCitaCancelarView,
    AgendaPublicCitaGestionView,
    AgendaPublicCitaReprogramarView,
    AgendaPublicCitasView,
    AgendaPublicClientePorDocumentoView,
    AgendaPublicDisponibilidadFechasView,
    AgendaPublicMetaView,
    AgendaPublicSedesView,
    AgendaPublicServiciosView,
    AgendaPublicSlotsView,
    AgendaPublicVendedoresView,
)

urlpatterns = [
    path("<str:token>/", AgendaPublicMetaView.as_view(), name="agenda-public-meta"),
    path(
        "<str:token>/checkout-opciones/",
        AgendaPublicCheckoutOpcionesView.as_view(),
    ),
    path("<str:token>/sedes/", AgendaPublicSedesView.as_view()),
    path("<str:token>/servicios/", AgendaPublicServiciosView.as_view()),
    path("<str:token>/vendedores/", AgendaPublicVendedoresView.as_view()),
    path(
        "<str:token>/clientes/por-documento/",
        AgendaPublicClientePorDocumentoView.as_view(),
    ),
    path(
        "<str:token>/disponibilidad/fechas/",
        AgendaPublicDisponibilidadFechasView.as_view(),
    ),
    path("<str:token>/disponibilidad/slots/", AgendaPublicSlotsView.as_view()),
    path("<str:token>/citas/", AgendaPublicCitasView.as_view()),
    path("<str:token>/citas/<str:codigo>/", AgendaPublicCitaGestionView.as_view()),
    path(
        "<str:token>/citas/<str:codigo>/cancelar/",
        AgendaPublicCitaCancelarView.as_view(),
    ),
    path(
        "<str:token>/citas/<str:codigo>/reprogramar/",
        AgendaPublicCitaReprogramarView.as_view(),
    ),
]
