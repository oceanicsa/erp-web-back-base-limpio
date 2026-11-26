from django.conf import settings
from django.urls import path
from rest_framework.routers import DefaultRouter, SimpleRouter

from ewoa.soporte_ia.views.conversacion import (
    SoporteIaConversacionViewSet,
    SoporteIaCupoView,
)

app_name = "soporte_ia"

if settings.DEBUG:
    router = DefaultRouter()
else:
    router = SimpleRouter()

router.register("sesiones", SoporteIaConversacionViewSet, basename="soporte-ia-sesiones")

urlpatterns = [
    path("cupo/", SoporteIaCupoView.as_view(), name="soporte-ia-cupo"),
] + router.urls
