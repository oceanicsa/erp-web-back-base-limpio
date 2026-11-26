"""
POST /api/integraciones/entrada/{entidad}/ — push canónico (spec §6).
"""

from __future__ import annotations

import json

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.integraciones.errors.errores_integracion import (
    IntegracionError,
    envelope_respuesta_integracion,
)
from ewoa.integraciones.registry.entidades import (
    entidad_a_scope_crear,
    es_entidad_entrada_valida,
)
from ewoa.integraciones.services.mensaje_ingesta_service import (
    IntegracionMensajeIngestaService,
)
from ewoa.integraciones.views.api_publica import autenticar_post_integracion


class IntegracionEntradaEntidadCreateView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, entidad: str, *args, **kwargs):
        if not es_entidad_entrada_valida(entidad):
            return Response(
                {"code": "ENTIDAD_INVALIDA", "message": "Entidad no soportada"},
                status=status.HTTP_404_NOT_FOUND,
            )

        body_bytes = request.body or b""
        try:
            payload = json.loads(body_bytes.decode("utf-8") or "[]")
        except json.JSONDecodeError:
            return Response(
                {"code": "JSON_INVALIDO", "message": "JSON inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ruta = f"/api/integraciones/entrada/{entidad}/"
        scope = entidad_a_scope_crear(entidad) or ""
        llave = (
            request.headers.get("Idempotency-Key")
            or request.headers.get("X-Idempotency-Key")
            or ""
        )
        try:
            ctx = autenticar_post_integracion(
                request,
                body_bytes=body_bytes,
                ruta=ruta,
                scope=scope,
            )
            data = IntegracionMensajeIngestaService.aceptar_entrada(
                ctx,
                entidad,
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
