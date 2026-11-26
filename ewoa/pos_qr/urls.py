from django.urls import path

from ewoa.pos_qr.views.pasarela_wompi import PasarelaWompiConfigView
from ewoa.pos_qr.views.pasarela_wompi_webhook import PasarelaWompiWebhookView
from ewoa.pos_qr.views.qr_public import (
    QrPublicBootstrapView,
    QrPublicMenuView,
    QrPublicOrderView,
    QrPublicSessionView,
)
from ewoa.pos_qr.views.qr_public_pago import (
    QrPublicPagoCallbackView,
    QrPublicPagoEstadoView,
    QrPublicPagoIniciarView,
    QrPublicPagoReciboView,
    QrPublicPagoResumenView,
)
from ewoa.pos_qr.views.qr_table_token import (
    QrTableTokenGenerateView,
    QrTableTokenLinkView,
    QrTableTokenRegenerateView,
    QrTableTokenValidateView,
)

app_name = "pos_qr"

urlpatterns = [
    path("generate/", QrTableTokenGenerateView.as_view(), name="qr-generate"),
    path("link/", QrTableTokenLinkView.as_view(), name="qr-link"),
    path("regenerate/", QrTableTokenRegenerateView.as_view(), name="qr-regenerate"),
    path(
        "pasarela-wompi/",
        PasarelaWompiConfigView.as_view(),
        name="qr-pasarela-wompi",
    ),
    path(
        "<str:token>/validate/",
        QrTableTokenValidateView.as_view(),
        name="qr-validate",
    ),
]

public_urlpatterns = [
    path(
        "bootstrap/",
        QrPublicBootstrapView.as_view(),
        name="qr-public-bootstrap",
    ),
    path(
        "session/<str:token>/",
        QrPublicSessionView.as_view(),
        name="qr-public-session",
    ),
    path(
        "menu/<str:token>/",
        QrPublicMenuView.as_view(),
        name="qr-public-menu",
    ),
    path(
        "order/",
        QrPublicOrderView.as_view(),
        name="qr-public-order",
    ),
    path(
        "pago/resumen/",
        QrPublicPagoResumenView.as_view(),
        name="qr-public-pago-resumen",
    ),
    path(
        "pago/iniciar/",
        QrPublicPagoIniciarView.as_view(),
        name="qr-public-pago-iniciar",
    ),
    path(
        "pago/estado/",
        QrPublicPagoEstadoView.as_view(),
        name="qr-public-pago-estado",
    ),
    path(
        "pago/callback/",
        QrPublicPagoCallbackView.as_view(),
        name="qr-public-pago-callback",
    ),
    path(
        "pago/recibo/",
        QrPublicPagoReciboView.as_view(),
        name="qr-public-pago-recibo",
    ),
    path(
        "wompi/webhook/<uuid:webhook_token>/",
        PasarelaWompiWebhookView.as_view(),
        name="qr-public-wompi-webhook",
    ),
]
