"""
API pública /api/integraciones/ (sistemas externos).
"""

from __future__ import annotations

import json
import uuid

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.integraciones.constants import SCOPE_DOCUMENTOS_CREAR, SCOPE_MENSAJES_LEER
from ewoa.integraciones.errors.errores_integracion import (
    IntegracionError,
    envelope_respuesta_integracion,
)
from ewoa.integraciones.services.autenticacion_service import (
    IntegracionAutenticacionService,
)
from ewoa.integraciones.services.mensaje_ingesta_service import (
    IntegracionMensajeIngestaService,
)

RUTA_DOCUMENTOS = "/api/integraciones/documentos/"


def autenticar_post_integracion(request, *, body_bytes: bytes, ruta: str, scope: str):
    client_id = (request.headers.get("X-Client-Id") or "").strip()
    if client_id:
        return IntegracionAutenticacionService.autenticar_firma_cliente(
            request,
            body_bytes=body_bytes,
            ruta_firma=ruta,
            scope_requerido=scope,
        )
    return IntegracionAutenticacionService.autenticar_sistext(
        request,
        body_bytes=body_bytes,
        ruta_firma=ruta,
        scope_requerido=scope,
        usar_firma2=False,
    )


def autenticar_get_integracion(request, *, ruta: str, scope: str):
    client_id = (request.headers.get("X-Client-Id") or "").strip()
    if client_id:
        return IntegracionAutenticacionService.autenticar_firma_cliente(
            request,
            body_bytes=b"",
            ruta_firma=ruta,
            scope_requerido=scope,
        )
    return IntegracionAutenticacionService.autenticar_sistext(
        request,
        body_bytes=b"",
        ruta_firma=ruta,
        scope_requerido=scope,
        usar_firma2=True,
    )


class IntegracionDocumentosCreateView(APIView):
    """
    POST /api/integraciones/documentos/ — lote sistext (202).
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        body_bytes = request.body or b""
        try:
            payload = json.loads(body_bytes.decode("utf-8") or "[]")
        except json.JSONDecodeError:
            return Response(
                {"code": "JSON_INVALIDO", "message": "JSON inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        llave = (
            request.headers.get("Idempotency-Key")
            or request.headers.get("X-Idempotency-Key")
            or ""
        )
        try:
            ctx = autenticar_post_integracion(
                request,
                body_bytes=body_bytes,
                ruta=RUTA_DOCUMENTOS,
                scope=SCOPE_DOCUMENTOS_CREAR,
            )
            data = IntegracionMensajeIngestaService.aceptar_documentos(
                ctx,
                payload,
                llave,
            )
        except IntegracionError as exc:
            return Response(
                envelope_respuesta_integracion(exc),
                status=exc.status_code,
            )

        http_status = (
            status.HTTP_202_ACCEPTED if data.get("creado") else status.HTTP_200_OK
        )
        return Response(data, status=http_status)


class IntegracionMensajeDetailView(APIView):
    """
    GET /api/integraciones/mensajes/{id}/
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, mensaje_id, *args, **kwargs):
        ruta = f"/api/integraciones/mensajes/{mensaje_id}/"
        try:
            mid = uuid.UUID(str(mensaje_id))
        except ValueError:
            return Response(
                {"code": "UUID_INVALIDO", "message": "mensaje_id inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            ctx = autenticar_get_integracion(
                request, ruta=ruta, scope=SCOPE_MENSAJES_LEER
            )
            data = IntegracionMensajeIngestaService.consultar_mensaje(ctx, mid)
        except IntegracionError as exc:
            return Response(
                envelope_respuesta_integracion(exc),
                status=exc.status_code,
            )
        return Response(data)
