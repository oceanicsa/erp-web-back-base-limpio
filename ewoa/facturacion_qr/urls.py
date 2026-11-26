from django.urls import path

from ewoa.facturacion_qr.views.facturacion_qr_config import (
    FacturacionQrAccesoRegenerarView,
    FacturacionQrAccesoView,
    FacturacionQrConfigView,
)

app_name = "facturacion_qr"

urlpatterns = [
    path("config/", FacturacionQrConfigView.as_view(), name="config"),
    path("acceso/", FacturacionQrAccesoView.as_view(), name="acceso"),
    path(
        "acceso/regenerar/",
        FacturacionQrAccesoRegenerarView.as_view(),
        name="acceso-regenerar",
    ),
]
