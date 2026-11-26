from django.conf import settings
from django.urls import path
from rest_framework.routers import DefaultRouter, SimpleRouter

from ewoa.ia.views import (
    IaConfiguracionView,
    IaConversacionViewSet,
    IaInformeAnalisisView,
    IaInformeCupoView,
    IaInformeInsightHistorialView,
    IaQuotaView,
    IaSugerenciasView,
)
from ewoa.ia.views.pdf_publico import IaPdfPublicoView

app_name = "ia"

if settings.DEBUG:
    router = DefaultRouter()
else:
    router = SimpleRouter()

router.register("sesiones", IaConversacionViewSet, basename="ia-sesiones")

urlpatterns = [
    path("cupo/", IaQuotaView.as_view(), name="ia-cupo"),
    path("configuracion/", IaConfiguracionView.as_view(), name="ia-configuracion"),
    path("sugerencias/", IaSugerenciasView.as_view(), name="ia-sugerencias"),
    path(
        "informes/cupo/",
        IaInformeCupoView.as_view(),
        name="ia-informes-cupo",
    ),
    path(
        "informes/analisis/",
        IaInformeAnalisisView.as_view(),
        name="ia-informes-analisis",
    ),
    path(
        "informes/insights/",
        IaInformeInsightHistorialView.as_view(),
        name="ia-informes-insights",
    ),
    path(
        "pdf/<str:token>/",
        IaPdfPublicoView.as_view(),
        name="ia-pdf-publico",
    ),
] + router.urls
