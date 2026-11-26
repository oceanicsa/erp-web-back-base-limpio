"""Documentos de descubrimiento OAuth.

RFC 9728 le dice al cliente qué authorization server confía este recurso.
RFC 8414 le dice al cliente cómo hablar con ese authorization server.
``authorization_response_iss_parameter_supported`` anuncia el cumplimiento de
RFC 9207, que la revisión 2026-07-28 del protocolo MCP exige.
"""

from __future__ import annotations

from django.conf import settings
from django.http import JsonResponse

from ewoa.mcp.constants import SCOPES_SOPORTADOS
from ewoa.mcp_oceanic.constants import SCOPES_SOPORTADOS as SCOPES_OCEANIC
from ewoa.mcp.oauth.util import url_metadata_recurso_protegido


def recurso_protegido(_request) -> JsonResponse:
    return JsonResponse(
        {
            "resource": settings.MCP_RESOURCE_URL,
            "authorization_servers": [settings.MCP_ISSUER_URL],
            "scopes_supported": sorted(SCOPES_SOPORTADOS | SCOPES_OCEANIC),
            "bearer_methods_supported": ["header"],
            "resource_documentation": url_metadata_recurso_protegido(),
        }
    )


def authorization_server(_request) -> JsonResponse:
    emisor = settings.MCP_ISSUER_URL
    return JsonResponse(
        {
            "issuer": emisor,
            "authorization_endpoint": f"{emisor}/oauth/authorize",
            "token_endpoint": f"{emisor}/oauth/token",
            "registration_endpoint": f"{emisor}/oauth/register",
            "revocation_endpoint": f"{emisor}/oauth/revoke",
            "scopes_supported": sorted(SCOPES_SOPORTADOS | SCOPES_OCEANIC),
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
            "authorization_response_iss_parameter_supported": True,
        }
    )
