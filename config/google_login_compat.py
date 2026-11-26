"""
Ruta sin barra final para compatibilidad con clientes legacy (APPEND_SLASH).
"""

from django.urls import path

from ewoa.users.api.views import GoogleLoginView

urlpatterns = [
    path("auth/google-login", GoogleLoginView.as_view()),
]
