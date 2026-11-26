from __future__ import annotations

from urllib.parse import urlparse

from django.conf import settings
from django.urls import path, re_path

from ewoa.mcp.oauth import autorizacion, metadata, registro
from ewoa.mcp.oauth import token as oauth_token
from ewoa.mcp.oauth.revoke import revocar_token
from ewoa.mcp.views import McpEndpointView

app_name = "mcp"

_sufijo_metadata_recurso = urlparse(settings.MCP_RESOURCE_URL).path.strip("/")

# La barra final es opcional: APPEND_SLASH solo añade la barra, nunca la quita, así
# que sin esto '/mcp/' devolvería la página HTML de 404 en vez de un sobre JSON-RPC.
urlpatterns = [
    re_path(r"^mcp/?$", McpEndpointView.as_view(), name="endpoint"),
    path(
        ".well-known/oauth-protected-resource",
        metadata.recurso_protegido,
        name="metadata-recurso",
    ),
    path(
        ".well-known/oauth-authorization-server",
        metadata.authorization_server,
        name="metadata-as",
    ),
    path(
        ".well-known/openid-configuration",
        metadata.authorization_server,
        name="metadata-openid",
    ),
    path("oauth/register", registro.registrar_cliente, name="oauth-register"),
    path("oauth/authorize", autorizacion.autorizar, name="oauth-authorize"),
    path("oauth/token", oauth_token.emitir_token, name="oauth-token"),
    path("oauth/revoke", revocar_token, name="oauth-revoke"),
]

if _sufijo_metadata_recurso:
    urlpatterns.insert(
        2,
        path(
            f".well-known/oauth-protected-resource/{_sufijo_metadata_recurso}",
            metadata.recurso_protegido,
            name="metadata-recurso-ruta",
        ),
    )
    urlpatterns.insert(
        3,
        path(
            f".well-known/oauth-authorization-server/{_sufijo_metadata_recurso}",
            metadata.authorization_server,
            name="metadata-as-ruta",
        ),
    )
