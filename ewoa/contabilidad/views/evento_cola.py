"""
API — histórico y reintento de eventos de cola contabilidad (F7).
"""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_evento_cola_contabilidad import (
    ContabilizacionMasivaConfirmarExclusionError,
    ContabilizacionMasivaPreguntaPreModuloError,
    EventoColaContabilidadEstadoInvalidoError,
    EventoColaContabilidadNoEncontradoError,
    EventoColaContabilidadPermissionError,
    EventoColaContabilidadSinEmpresaError,
)
from ewoa.contabilidad.serializers.contabilizacion_masiva import (
    ContabilizacionMasivaEjecutarSerializer,
    ContabilizacionMasivaFiltrosSerializer,
)
from ewoa.contabilidad.services.contabilizacion_masiva_filtros import (
    FiltrosContabilizacionMasiva,
)
from ewoa.contabilidad.serializers.evento_cola import EventoColaContabilidadSerializer
from ewoa.contabilidad.services.contabilizacion_masiva_service import (
    ContabilizacionMasivaService,
)
from ewoa.contabilidad.services.evento_cola_contabilidad_ia_service import (
    EventoColaContabilidadIaService,
)
from ewoa.contabilidad.services.evento_cola_contabilidad_service import (
    AYUDA_FILTROS_EVENTO_COLA,
    EventoColaContabilidadService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class EventoColaContabilidadViewSet(viewsets.ViewSet):
    """Consulta ``EventoCola`` del dominio contabilidad y reintentos manuales.

    - ``GET /eventos-cola/`` — listado filtrado.
    - ``GET /eventos-cola/{id}/`` — detalle.
    - ``POST /eventos-cola/{id}/reintentar-publicacion/`` — reenvío a Redis.
    - ``POST /eventos-cola/{id}/reintentar-procesamiento/`` — consumo síncrono.
    - ``GET .../contabilizacion-masiva/resumen/`` — pendientes estándar y pre-módulo
      (permiso ``view_documentoct``).
    - ``POST .../contabilizacion-masiva/ejecutar/`` — encola pendientes; body opcional
      ``incluir_pre_modulo``, ``confirmar_exclusion_pre_modulo`` (permiso ``change``).
    """

    def get_permissions(self):
        if self.action in (
            "reintentar_publicacion",
            "reintentar_procesamiento",
            "contabilizacion_masiva_ejecutar",
        ):
            return [
                get_dynamic_permissions(
                    ["contabilidad.change_documentoct"],
                    methods=["POST"],
                )()
            ]
        return [
            get_dynamic_permissions(
                ["contabilidad.view_documentoct"],
                methods=["GET"],
            )()
        ]

    def list(self, request):
        try:
            qs = list(
                EventoColaContabilidadService.listar(
                    request.user,
                    request.query_params,
                )
            )
            ia_map = EventoColaContabilidadIaService.resolver_mapa(qs)
            data = EventoColaContabilidadSerializer(
                qs,
                many=True,
                context={"ia_map": ia_map},
            ).data
            return Response(
                {
                    "message": "Eventos de cola contabilidad",
                    "data": data,
                    "ayuda_filtros": AYUDA_FILTROS_EVENTO_COLA,
                }
            )
        except (
            EventoColaContabilidadPermissionError,
            EventoColaContabilidadSinEmpresaError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            evento = EventoColaContabilidadService.obtener(request.user, int(pk))
            ia_map = EventoColaContabilidadIaService.resolver_mapa([evento])
            data = EventoColaContabilidadSerializer(
                evento,
                context={"ia_map": ia_map},
            ).data
            return Response(
                {
                    "message": "Evento de cola",
                    "data": data,
                    "ayuda_filtros": AYUDA_FILTROS_EVENTO_COLA,
                }
            )
        except (
            EventoColaContabilidadPermissionError,
            EventoColaContabilidadNoEncontradoError,
            EventoColaContabilidadSinEmpresaError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(detail=True, methods=["post"], url_path="reintentar-publicacion")
    def reintentar_publicacion(self, request, pk=None):
        try:
            out = EventoColaContabilidadService.reintentar_publicacion(
                request.user,
                int(pk),
            )
            return Response(out, status=status.HTTP_200_OK)
        except (
            EventoColaContabilidadPermissionError,
            EventoColaContabilidadNoEncontradoError,
            EventoColaContabilidadEstadoInvalidoError,
            EventoColaContabilidadSinEmpresaError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(detail=True, methods=["post"], url_path="reintentar-procesamiento")
    def reintentar_procesamiento(self, request, pk=None):
        try:
            out = EventoColaContabilidadService.reintentar_procesamiento(
                request.user,
                int(pk),
            )
            return Response(out, status=status.HTTP_200_OK)
        except (
            EventoColaContabilidadPermissionError,
            EventoColaContabilidadNoEncontradoError,
            EventoColaContabilidadEstadoInvalidoError,
            EventoColaContabilidadSinEmpresaError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(detail=False, methods=["get"], url_path="contabilizacion-masiva/resumen")
    def contabilizacion_masiva_resumen(self, request):
        filtros_ser = ContabilizacionMasivaFiltrosSerializer(
            data=request.query_params,
        )
        filtros_ser.is_valid(raise_exception=True)
        filtros = FiltrosContabilizacionMasiva.from_dict(
            filtros_ser.validated_data,
        )
        try:
            data = ContabilizacionMasivaService.resumen(
                request.user,
                filtros=filtros,
            )
            return Response(
                {
                    "message": "Resumen contabilización masiva",
                    "data": data,
                }
            )
        except (
            EventoColaContabilidadPermissionError,
            EventoColaContabilidadSinEmpresaError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="contabilizacion-masiva/consecutivos-pendientes",
    )
    def contabilizacion_masiva_consecutivos(self, request):
        filtros_ser = ContabilizacionMasivaFiltrosSerializer(
            data=request.query_params,
        )
        filtros_ser.is_valid(raise_exception=True)
        filtros = FiltrosContabilizacionMasiva.from_dict(
            filtros_ser.validated_data,
        )
        try:
            data = ContabilizacionMasivaService.consecutivos_pendientes(
                request.user,
                filtros=filtros,
            )
            return Response(
                {
                    "message": "Consecutivos pendientes contabilización masiva",
                    "data": data,
                }
            )
        except (
            EventoColaContabilidadPermissionError,
            EventoColaContabilidadSinEmpresaError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(detail=False, methods=["post"], url_path="contabilizacion-masiva/ejecutar")
    def contabilizacion_masiva_ejecutar(self, request):
        body = ContabilizacionMasivaEjecutarSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        validated = body.validated_data
        filtros = FiltrosContabilizacionMasiva.from_dict(validated)
        try:
            resultado = ContabilizacionMasivaService.ejecutar(
                request.user,
                incluir_pre_modulo=validated.get("incluir_pre_modulo"),
                confirmar_exclusion_pre_modulo=validated.get(
                    "confirmar_exclusion_pre_modulo",
                    False,
                ),
                filtros=filtros,
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            EventoColaContabilidadPermissionError,
            EventoColaContabilidadSinEmpresaError,
            ContabilizacionMasivaPreguntaPreModuloError,
            ContabilizacionMasivaConfirmarExclusionError,
            ContabilidadError,
        ) as exc:
            return Response(exc.detail, status=exc.status_code)
