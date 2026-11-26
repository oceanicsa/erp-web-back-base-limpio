"""
URLs para endpoints de notificaciones.
"""

from django.urls import path

from ewoa.core.views.notificaciones_test import enviar_notificacion_prueba

app_name = "notificaciones"

urlpatterns = [
    path("prueba/", enviar_notificacion_prueba, name="prueba"),
]
