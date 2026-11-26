from django.urls import path

from ewoa.facturacion_qr.views.facturacion_qr_public import (
    FacturacionQrPublicBootstrapView,
    FacturacionQrPublicCheckoutDatosView,
    FacturacionQrPublicCheckoutOpcionesView,
    FacturacionQrPublicMenuView,
    FacturacionQrPublicOrderView,
    FacturacionQrPublicPagoCallbackView,
    FacturacionQrPublicPagoEstadoView,
    FacturacionQrPublicPagoIniciarView,
    FacturacionQrPublicPagoReciboView,
    FacturacionQrPublicPagoResumenView,
    FacturacionQrPublicSessionView,
)

app_name = "facturacion_qr_public"

urlpatterns = [
    path("bootstrap/", FacturacionQrPublicBootstrapView.as_view(), name="bootstrap"),
    path(
        "session/<str:token>/",
        FacturacionQrPublicSessionView.as_view(),
        name="session",
    ),
    path("menu/<str:token>/", FacturacionQrPublicMenuView.as_view(), name="menu"),
    path("order/", FacturacionQrPublicOrderView.as_view(), name="order"),
    path(
        "checkout/datos/",
        FacturacionQrPublicCheckoutDatosView.as_view(),
        name="checkout-datos",
    ),
    path(
        "checkout/opciones/",
        FacturacionQrPublicCheckoutOpcionesView.as_view(),
        name="checkout-opciones",
    ),
    path(
        "pago/resumen/",
        FacturacionQrPublicPagoResumenView.as_view(),
        name="pago-resumen",
    ),
    path(
        "pago/iniciar/",
        FacturacionQrPublicPagoIniciarView.as_view(),
        name="pago-iniciar",
    ),
    path(
        "pago/estado/",
        FacturacionQrPublicPagoEstadoView.as_view(),
        name="pago-estado",
    ),
    path(
        "pago/recibo/",
        FacturacionQrPublicPagoReciboView.as_view(),
        name="pago-recibo",
    ),
    path(
        "pago/callback/",
        FacturacionQrPublicPagoCallbackView.as_view(),
        name="pago-callback",
    ),
]
