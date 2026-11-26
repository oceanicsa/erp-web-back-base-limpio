"""
Rutas del módulo de integración de conciliaciones.

Prefijo global: /api/conciliacion/
"""

from django.urls import path

from ewoa.conciliacion.views.auxiliar_view import ConciliacionAuxiliarView
from ewoa.conciliacion.views.documentos_electronicos_view import (
    ConciliacionDocumentosElectronicosView,
)
from ewoa.conciliacion.views.documentos_pendientes_view import (
    ConciliacionDocumentosPendientesView,
)

app_name = "conciliacion"

urlpatterns = [
    path(
        "auxiliar/",
        ConciliacionAuxiliarView.as_view(),
        name="conciliacion-auxiliar",
    ),
    path(
        "documentos-electronicos/",
        ConciliacionDocumentosElectronicosView.as_view(),
        name="conciliacion-documentos-electronicos",
    ),
    path(
        "documentos-pendientes/",
        ConciliacionDocumentosPendientesView.as_view(),
        name="conciliacion-documentos-pendientes",
    ),
]
