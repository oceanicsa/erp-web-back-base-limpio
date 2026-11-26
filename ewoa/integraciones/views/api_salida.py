"""
GET /api/integraciones/salida/{entidad}/ — lectura paginada (fase Salida sin OAuth).
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.integraciones.errors.errores_integracion import (
    IntegracionError,
    envelope_respuesta_integracion,
)
from ewoa.integraciones.registry.entidades import (
    entidad_a_scope_leer,
    es_entidad_salida_valida,
)
from ewoa.integraciones.services.integracion_salida_service import (
    IntegracionSalidaService,
)
from ewoa.integraciones.views.api_publica import autenticar_get_integracion


class IntegracionSalidaEntidadListView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, entidad: str, *args, **kwargs):
        if not es_entidad_salida_valida(entidad):
            return Response(
                {"code": "ENTIDAD_INVALIDA", "message": "Entidad no soportada"},
                status=status.HTTP_404_NOT_FOUND,
            )

        ruta = f"/api/integraciones/salida/{entidad}/"
        scope = entidad_a_scope_leer(entidad) or ""
        try:
            ctx = autenticar_get_integracion(request, ruta=ruta, scope=scope)
            # dict(QueryDict) deja listas por clave; int(["1"]) falla validación page.
            qp = request.query_params
            params = {key: qp.get(key) for key in qp}
            data = IntegracionSalidaService.listar(
                empresa=ctx.empresa,
                entidad=entidad,
                params=params,
            )
        except IntegracionError as exc:
            return Response(
                envelope_respuesta_integracion(exc),
                status=exc.status_code,
            )
        return Response(data)
