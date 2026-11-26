"""Rutas del servidor MCP Oceanic IA."""

from __future__ import annotations

from urllib.parse import urlparse

from django.conf import settings
from django.urls import path, re_path

from ewoa.mcp_oceanic.oauth_metadata import recurso_protegido_oceanic
from ewoa.mcp_oceanic.views import (
    McpOceanicEndpointView,
    McpOceanicPdfDescargaView,
)

app_name = "mcp_oceanic"

_sufijo = urlparse(settings.MCP_OCEANIC_RESOURCE_URL).path.strip("/")

urlpatterns = [
    re_path(r"^mcp-oceanic/?$", McpOceanicEndpointView.as_view(), name="endpoint"),
    path(
        "mcp-oceanic/pdf/<str:token>/",
        McpOceanicPdfDescargaView.as_view(),
        name="pdf-descarga",
    ),
    path(
        ".well-known/oauth-protected-resource-oceanic",
        recurso_protegido_oceanic,
        name="metadata-recurso-oceanic",
    ),
    path(
        ".well-known/oauth-protected-resource/mcp-oceanic",
        recurso_protegido_oceanic,
        name="metadata-recurso-oceanic-rfc",
    ),
]

if _sufijo and _sufijo != "mcp-oceanic":
    urlpatterns.append(
        path(
            f".well-known/oauth-protected-resource/{_sufijo}",
            recurso_protegido_oceanic,
            name="metadata-recurso-oceanic-ruta",
        ),
    )
