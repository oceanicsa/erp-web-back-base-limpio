"""Endpoint HTTP del servidor MCP Oceanic IA."""

from __future__ import annotations

import json
from io import BytesIO
import logging
import time
from typing import Any

from django.conf import settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ewoa.mcp.oauth.jwt import TokenInvalido, verificar_access_token
from ewoa.mcp.oauth.util import url_metadata_recurso_protegido
from ewoa.mcp.protocol import headers as protocolo_headers
from ewoa.mcp.protocol.envelope import respuesta_error, respuesta_ok
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.protocol.versiones import negociar_version, version_declarada_en_meta
from ewoa.mcp.security.scopes import construir_contexto
from ewoa.mcp.security.throttling import (
    LIMITE_POR_EMPRESA,
    LIMITE_POR_TOKEN,
    VENTANA_SEGUNDOS,
    consumir_cupo,
)
from ewoa.mcp.services.auditoria_service import registrar_llamada
from ewoa.mcp_oceanic.oauth_metadata import _url_metadata_oceanic
from ewoa.mcp_oceanic.protocol.dispatcher import despachar

logger = logging.getLogger(__name__)


class _SinAutenticar(Exception):
    pass


class _ContextoAnonimo:
    scopes = frozenset()
    empresa_nombre = "Sin empresa"


def _estado_http(codigo_error: int) -> int:
    if codigo_error == CodigoError.PERMISO_DENEGADO:
        return 403
    if codigo_error == CodigoError.LIMITE_EXCEDIDO:
        return 429
    if codigo_error == CodigoError.ERROR_INTERNO:
        return 500
    if codigo_error == CodigoError.METODO_NO_ENCONTRADO:
        return 404
    return 400


def _verificar_token_oceanic(token: str) -> dict[str, Any]:
    return verificar_access_token(
        token, audience=settings.MCP_OCEANIC_RESOURCE_URL
    )


@method_decorator(csrf_exempt, name="dispatch")
class McpOceanicEndpointView(View):
    http_method_names = ["post"]

    def post(self, request: HttpRequest) -> HttpResponse:
        try:
            protocolo_headers.validar_origin(
                request.headers.get("Origin"),
                permitidos=getattr(settings, "MCP_ORIGENES_PERMITIDOS", []),
            )
        except ErrorMcp as error:
            estado = 500 if error.codigo == CodigoError.ERROR_INTERNO else 403
            return JsonResponse(respuesta_error(None, error), status=estado)

        try:
            cuerpo = json.loads(request.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            error = ErrorMcp(CodigoError.PARSE_ERROR, "El cuerpo no es JSON válido.")
            return JsonResponse(respuesta_error(None, error), status=400)

        if not isinstance(cuerpo, dict):
            error = ErrorMcp(
                CodigoError.PETICION_INVALIDA,
                "El cuerpo debe ser un objeto JSON-RPC.",
            )
            return JsonResponse(respuesta_error(None, error), status=400)

        es_notificacion = "id" not in cuerpo
        peticion_id = cuerpo.get("id")
        metodo = cuerpo.get("method")

        if not isinstance(metodo, str):
            return self._fallo(
                es_notificacion,
                peticion_id,
                ErrorMcp(
                    CodigoError.PETICION_INVALIDA,
                    "La petición no declara un método válido.",
                ),
                400,
            )

        parametros: Any = cuerpo.get("params") or {}

        if not isinstance(parametros, dict):
            return self._fallo(
                es_notificacion,
                peticion_id,
                ErrorMcp(
                    CodigoError.PARAMETROS_INVALIDOS,
                    "Este servidor solo admite 'params' como objeto.",
                ),
                400,
            )

        nombre = parametros.get("name") or parametros.get("uri")

        try:
            declarada = version_declarada_en_meta(parametros)
            protocolo_headers.validar_headers(
                dict(request.headers),
                metodo=metodo,
                nombre=nombre,
                parametros=parametros,
            )
            if declarada is not None:
                negociar_version(declarada)

            contexto = self._construir_contexto(request)

            if not isinstance(contexto, _ContextoAnonimo):
                consumir_cupo(
                    f"token:{contexto.jti}",
                    limite=LIMITE_POR_TOKEN,
                    ventana_segundos=VENTANA_SEGUNDOS,
                )
                consumir_cupo(
                    f"empresa:{contexto.empresa_id}",
                    limite=LIMITE_POR_EMPRESA,
                    ventana_segundos=VENTANA_SEGUNDOS,
                )

            inicio = time.monotonic()
            try:
                resultado = despachar(metodo, parametros, contexto)
            except ErrorMcp as error:
                if metodo == "tools/call" and not isinstance(
                    contexto, _ContextoAnonimo
                ):
                    registrar_llamada(
                        usuario_id=contexto.usuario.id,
                        empresa_id=contexto.empresa_id,
                        client_id=contexto.client_id,
                        tool=f"oceanic:{parametros.get('name') or ''}",
                        argumentos=parametros.get("arguments") or {},
                        filas_devueltas=0,
                        duracion_ms=int((time.monotonic() - inicio) * 1000),
                        exitoso=False,
                        jti=contexto.jti,
                        mensaje_error=error.mensaje,
                    )
                raise

            if metodo == "tools/call" and not isinstance(contexto, _ContextoAnonimo):
                estructurado = resultado.get("structuredContent") or {}
                primera_lista = next(
                    (v for v in estructurado.values() if isinstance(v, list)), []
                )
                registrar_llamada(
                    usuario_id=contexto.usuario.id,
                    empresa_id=contexto.empresa_id,
                    client_id=contexto.client_id,
                    tool=f"oceanic:{parametros.get('name') or ''}",
                    argumentos=parametros.get("arguments") or {},
                    filas_devueltas=len(primera_lista),
                    duracion_ms=int((time.monotonic() - inicio) * 1000),
                    exitoso=True,
                    jti=contexto.jti,
                )
        except _SinAutenticar:
            respuesta = JsonResponse(
                respuesta_error(
                    peticion_id,
                    ErrorMcp(
                        CodigoError.PERMISO_DENEGADO,
                        "Se requiere un access token válido.",
                    ),
                ),
                status=401,
            )
            respuesta["WWW-Authenticate"] = (
                'Bearer realm="oceanic-erp-ia", '
                f'resource_metadata="{_url_metadata_oceanic()}"'
            )
            return respuesta
        except ErrorMcp as error:
            logger.warning(
                "MCP Oceanic rechazó %s (%s): %s",
                metodo,
                error.codigo,
                error.mensaje,
            )
            return self._fallo(
                es_notificacion, peticion_id, error, _estado_http(error.codigo)
            )
        except Exception:
            logger.exception(
                "Fallo MCP Oceanic %s (tool=%s)",
                metodo,
                parametros.get("name"),
            )
            return self._fallo(
                es_notificacion,
                peticion_id,
                ErrorMcp(
                    CodigoError.ERROR_INTERNO,
                    "Ocurrió un error interno atendiendo la solicitud.",
                ),
                500,
            )

        if es_notificacion:
            return HttpResponse(status=202)

        return JsonResponse(respuesta_ok(peticion_id, resultado))

    def _fallo(
        self,
        es_notificacion: bool,
        peticion_id: Any,
        error: ErrorMcp,
        estado: int,
    ) -> HttpResponse:
        if es_notificacion:
            logger.warning(
                "Notificación Oceanic descartada (%s): %s",
                error.codigo,
                error.mensaje,
            )
            return HttpResponse(status=202)

        respuesta = JsonResponse(respuesta_error(peticion_id, error), status=estado)

        if error.codigo == CodigoError.LIMITE_EXCEDIDO:
            respuesta["Retry-After"] = str(VENTANA_SEGUNDOS)

        return respuesta

    def _construir_contexto(self, request: HttpRequest) -> Any:
        cabecera = request.META.get("HTTP_AUTHORIZATION", "")

        if not cabecera[:7].lower() == "bearer ":
            if getattr(settings, "MCP_OCEANIC_PERMITIR_ANONIMO", False):
                return _ContextoAnonimo()
            raise _SinAutenticar()

        try:
            claims = _verificar_token_oceanic(cabecera[7:])
        except TokenInvalido as exc:
            logger.warning("Token MCP Oceanic rechazado: %s", exc)
            raise _SinAutenticar() from exc

        return construir_contexto(claims)


@method_decorator(csrf_exempt, name="dispatch")
class McpOceanicPdfDescargaView(View):
    """Descarga temporal de PDF generado por MCP (sin repetir OAuth)."""

    http_method_names = ["get"]

    def get(self, request: HttpRequest, token: str) -> HttpResponse:
        from ewoa.mcp_oceanic.services.pdf_cache_service import (
            obtener_pdf_cache,
            pdf_bytes_desde_cache,
        )

        registro = obtener_pdf_cache(token)
        if not registro:
            raise Http404("Enlace de PDF expirado o inválido.")
        contenido = pdf_bytes_desde_cache(registro)
        if not contenido:
            raise Http404("PDF no disponible.")
        resp = FileResponse(
            BytesIO(contenido),
            content_type=registro.get("content_type") or "application/pdf",
        )
        nombre = registro.get("filename") or "informe.pdf"
        resp["Content-Disposition"] = f'inline; filename="{nombre}"'
        return resp
