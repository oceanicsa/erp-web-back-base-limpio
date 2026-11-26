from django.urls import path

from . import health_views

app_name = "health"

urlpatterns = [
    # Vista de salud completa
    path("health/", health_views.health_check, name="health_check"),
    # Vista de prueba
    path("test/", health_views.api_test, name="api_test"),
]
