"""Endpoint de autorización.

Exige PKCE con S256 y devuelve el parámetro ``iss`` en la redirección, como pide
RFC 9207. El código de autorización guarda la empresa elegida: el tenant queda
fijado en la concesión y no puede cambiarse después desde el cliente.
"""

from __future__ import annotations

import secrets
from urllib.parse import quote, urlencode

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import render

from ewoa.mcp.constants import (
    CATEGORIAS_FUNCIONES,
    ETIQUETAS_RESOURCES,
    ETIQUETAS_SCOPES,
    ETIQUETAS_TOOLS,
    SCOPES_SOPORTADOS,
)
from ewoa.mcp_oceanic.constants import (
    ETIQUETAS_SCOPES as ETIQUETAS_SCOPES_OCEANIC,
    SCOPES_SOPORTADOS as SCOPES_OCEANIC,
)
from ewoa.mcp.models import McpClient

PREFIJO_CACHE_CODIGO = "mcp:codigo:"
VIGENCIA_CODIGO_SEGUNDOS = 300


def _error(descripcion: str) -> JsonResponse:
    return JsonResponse(
        {"error": "invalid_request", "error_description": descripcion}, status=400
    )


def _validar_peticion(datos) -> tuple[McpClient, list[str]] | JsonResponse:
    client_id = datos.get("client_id")
    cliente = McpClient.objects.filter(client_id=client_id, activo=True).first()
    if cliente is None:
        return _error("El cliente no está registrado.")

    redirect_uri = datos.get("redirect_uri")
    if redirect_uri not in cliente.redirect_uris.split():
        return _error("La redirección no coincide con las registradas.")

    if datos.get("response_type") != "code":
        return _error("Solo se admite response_type=code.")

    if not datos.get("code_challenge"):
        return _error("PKCE es obligatorio: falta 'code_challenge'.")

    if datos.get("code_challenge_method") != "S256":
        return _error("El único 'code_challenge_method' admitido es S256.")

    scopes_validos = SCOPES_SOPORTADOS | SCOPES_OCEANIC
    solicitados = (datos.get("scope") or "").split()
    desconocidos = [s for s in solicitados if s not in scopes_validos]
    if not solicitados or desconocidos:
        return _error(
            f"Ámbitos no reconocidos: {', '.join(desconocidos) or 'ninguno'}."
        )

    return cliente, solicitados


def _empresas_del_usuario(usuario) -> list[dict]:
    """Empresas a las que el usuario puede conectar el asistente."""
    if usuario.empresa_id is None:
        return []
    try:
        nombre = str(usuario.empresa)
    except Exception:
        nombre = f"Empresa {usuario.empresa_id}"
    return [{"id": usuario.empresa_id, "nombre": nombre}]


def _permisos_para_plantilla(scopes: list[str]) -> list[dict]:
    filas = []
    etiquetas = {**ETIQUETAS_SCOPES, **ETIQUETAS_SCOPES_OCEANIC}
    for scope in scopes:
        meta = etiquetas.get(scope, {})
        filas.append(
            {
                "codigo": scope,
                "titulo": meta.get("titulo", scope),
                "resumen": meta.get("resumen", ""),
                "detalle": meta.get("detalle", ""),
                "ejemplos": meta.get("ejemplos", []),
                "areas": meta.get("areas", []),
            }
        )
    return filas


def _capacidades_para_consentimiento(scopes: list[str]) -> dict[str, list[dict]]:
    """Tools y resources agrupados por categoría para la pantalla de consentimiento."""
    from ewoa.mcp.registry import resources as registro_resources
    from ewoa.mcp.registry import tools as registro_tools
    from ewoa.mcp_oceanic.registry import tools as registro_tools_oceanic

    scope_set = frozenset(scopes)
    tools = []
    vistos: set[str] = set()
    for tool in registro_tools.listar_para(scope_set):
        vistos.add(tool.nombre)
        meta = ETIQUETAS_TOOLS.get(tool.nombre, {})
        tools.append(
            {
                "nombre": tool.nombre,
                "titulo": meta.get("titulo", tool.nombre),
                "descripcion": meta.get("descripcion", tool.descripcion),
                "ejemplos": meta.get("ejemplos", []),
                "categoria": meta.get("categoria", "General"),
            }
        )
    for tool in registro_tools_oceanic.listar_para(scope_set):
        if tool.nombre in vistos:
            continue
        tools.append(
            {
                "nombre": tool.nombre,
                "titulo": tool.nombre.replace("_", " ").title(),
                "descripcion": tool.descripcion,
                "ejemplos": [],
                "categoria": "Oceanic IA",
            }
        )

    resources = []
    for recurso in registro_resources.listar_para(scope_set):
        meta = ETIQUETAS_RESOURCES.get(recurso.uri, {})
        resources.append(
            {
                "uri": recurso.uri,
                "titulo": meta.get("titulo", recurso.nombre),
                "descripcion": meta.get("descripcion", recurso.descripcion),
                "categoria": meta.get("categoria", "General"),
            }
        )

    return {"tools": tools, "resources": resources}


def _url_retorno_oauth(request: HttpRequest) -> str:
    """URL pública HTTPS del authorize (evita ``next`` con http cuando el front ocupa :80)."""
    path = request.get_full_path()
    base = settings.MCP_ISSUER_URL.rstrip("/")
    if not path.startswith("/"):
        path = f"/{path}"
    return f"{base}{path}"


def _url_login_con_retorno(request: HttpRequest) -> str:
    """Login del ERP web; tras autenticar vuelve al authorize en el API (sesión .pymesoftware.co)."""
    retorno = _url_retorno_oauth(request)
    base = settings.MCP_OAUTH_LOGIN_URL.rstrip("/")
    return f"{base}/login?next={quote(retorno, safe='')}"


def autorizar(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return HttpResponseRedirect(_url_login_con_retorno(request))

    datos = request.POST if request.method == "POST" else request.GET
    validacion = _validar_peticion(datos)
    if isinstance(validacion, JsonResponse):
        return validacion

    cliente, scopes = validacion
    redirect_uri = datos["redirect_uri"]
    state = datos.get("state", "")

    if request.method == "GET":
        return render(
            request,
            "mcp/consentimiento.html",
            {
                "cliente": cliente,
                "scopes": scopes,
                "permisos": _permisos_para_plantilla(scopes),
                "capacidades": _capacidades_para_consentimiento(scopes),
                "categorias_funciones": CATEGORIAS_FUNCIONES,
                "empresas": _empresas_del_usuario(request.user),
                "parametros": datos.dict(),
                "usuario": request.user,
            },
        )

    if datos.get("decision") != "aceptar":
        salida = {
            "error": "access_denied",
            "state": state,
            "iss": settings.MCP_ISSUER_URL,
        }
        return HttpResponseRedirect(f"{redirect_uri}?{urlencode(salida)}")

    permitidas = {e["id"] for e in _empresas_del_usuario(request.user)}
    if not permitidas:
        return _error("El usuario no tiene empresa para conectar.")

    try:
        empresa_id = int(datos.get("empresa_id") or request.user.empresa_id)
    except (TypeError, ValueError):
        return _error("empresa_id inválido.")

    if empresa_id not in permitidas:
        return _error("La empresa no pertenece al usuario.")

    codigo = secrets.token_urlsafe(32)
    cache.set(
        f"{PREFIJO_CACHE_CODIGO}{codigo}",
        {
            "usuario_id": request.user.id,
            "client_id": cliente.client_id,
            "empresa_id": empresa_id,
            "scopes": scopes,
            "code_challenge": datos["code_challenge"],
            "redirect_uri": redirect_uri,
            "resource": datos.get("resource"),
        },
        timeout=VIGENCIA_CODIGO_SEGUNDOS,
    )

    salida = {"code": codigo, "state": state, "iss": settings.MCP_ISSUER_URL}
    return HttpResponseRedirect(f"{redirect_uri}?{urlencode(salida)}")
