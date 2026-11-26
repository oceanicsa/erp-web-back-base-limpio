"""
URLs para la API de subdominios
"""

from django.urls import path

from . import subdomain_views

app_name = "subdominios"

urlpatterns = [
    # Endpoints con autenticación
    path("", subdomain_views.listar_subdominios_view, name="listar"),
    path("crear/", subdomain_views.crear_subdominio_view, name="crear"),
    path("<str:subdominio>/", subdomain_views.obtener_subdominio_view, name="obtener"),
    path(
        "<str:subdominio>/actualizar/",
        subdomain_views.actualizar_subdominio_view,
        name="actualizar",
    ),
    path(
        "<str:subdominio>/eliminar/",
        subdomain_views.eliminar_subdominio_view,
        name="eliminar",
    ),
    path(
        "<str:subdominio>/verificar/",
        subdomain_views.verificar_subdominio_view,
        name="verificar",
    ),
    # Endpoints públicos para pruebas (solo en desarrollo)
    path(
        "public/", subdomain_views.listar_subdominios_public_view, name="listar_public"
    ),
    path(
        "<str:subdominio>/verificar/public/",
        subdomain_views.verificar_subdominio_public_view,
        name="verificar_public",
    ),
]
