"""
API REST — depreciaciones (tenant).

Rutas (prefijo ``/api/contabilidad/``):

    GET  depreciaciones/reglas/
        Catálogo de tipos de activo (réplica admin, cache 24h).

    CRUD depreciaciones/activos-fijos/
        Alta y mantenimiento de activos depreciables.

    GET  depreciaciones/activos-fijos/{id}/historico/
        Cuotas mensuales guardadas/contabilizadas del activo.

    GET  depreciaciones/activos-fijos/{id}/progreso/
        Resumen de avance (RN-12).

    GET  depreciaciones/activos-fijos/{id}/proyectar/
        Tabla de proyección completa del activo (CA-01).

    POST depreciaciones/activos-fijos/proyectar/
        Simula proyección con parámetros del formulario (sin guardar).

    POST depreciaciones/periodo/calcular/
        Vista previa de cuotas del mes (sin guardar).

    POST depreciaciones/periodo/guardar/
        Persiste cuotas y actualiza valor en libros.

    POST depreciaciones/periodo/contabilizar/
        Genera documento DP y marca periodos como contabilizados.
"""

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_depreciacion import (
    DepreciacionActivoFinalizadoError,
    DepreciacionCentroCostoRequeridoError,
    DepreciacionConfigVigenteError,
    DepreciacionDatoRequeridoError,
    DepreciacionDatosInvalidosError,
    DepreciacionDocumentoPermissionError,
    DepreciacionMesCierreError,
    DepreciacionNoEncontradaError,
    DepreciacionPeriodoCerradoError,
    DepreciacionPeriodoDuplicadoError,
    DepreciacionPeriodoNoExisteError,
    DepreciacionPermissionError,
    DepreciacionSinCompraError,
    DepreciacionSinPeriodosPendientesError,
    DepreciacionTipoComprobanteError,
)
from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.serializers.depreciacion import (
    ActivoFijoDepreciacionSerializer,
    ActivoFijoDepreciacionWriteSerializer,
    DepreciacionContabilizarRequestSerializer,
    DepreciacionPeriodoRequestSerializer,
    DepreciacionProyectarSerializer,
)
from ewoa.contabilidad.services.depreciacion_catalogo_service import (
    listar_reglas_depreciacion,
)
from ewoa.contabilidad.services.depreciacion_contabilizar_service import (
    DepreciacionContabilizarService,
)
from ewoa.contabilidad.services.depreciacion_proyeccion_export_service import (
    DepreciacionProyeccionExportService,
)
from ewoa.contabilidad.services.depreciacion_service import (
    ActivoFijoDepreciacionService,
    DepreciacionPeriodoService,
    _validar_permiso_activo,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_queryset_desde_request
from ewoa.utils.permissions import get_dynamic_permissions


class ReglaDepreciacionCatalogoView(APIView):
    """GET catálogo de reglas (solo lectura, réplica admin)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        solo_activas = (
            request.query_params.get("solo_activas", "true").lower() != "false"
        )
        data = listar_reglas_depreciacion(solo_activas=solo_activas)
        return Response(
            {"message": "Reglas de depreciación", "data": data},
            status=status.HTTP_200_OK,
        )


class ActivoFijoDepreciacionViewSet(viewsets.ModelViewSet):
    """CRUD de activos fijos + histórico de depreciación por activo."""

    serializer_class = ActivoFijoDepreciacionSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def get_queryset(self):
        return ActivoFijoDepreciacionService.queryset_listado()

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {"message": "Activos fijos", "data": serializer.data},
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            activo = self.get_object()
        except (NotFound, Http404):
            error = DepreciacionNoEncontradaError(entidad="activo fijo")
            return Response(error.detail, status=error.status_code)
        serializer = self.get_serializer(activo)
        return Response(
            {"message": "Activo fijo", "data": serializer.data},
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        input_serializer = ActivoFijoDepreciacionWriteSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            activo = ActivoFijoDepreciacionService.crear(
                user=request.user,
                payload=input_serializer.validated_data,
            )
        except (
            DepreciacionPermissionError,
            DepreciacionDatoRequeridoError,
            DepreciacionDatosInvalidosError,
            DepreciacionNoEncontradaError,
            DepreciacionSinCompraError,
            DepreciacionConfigVigenteError,
            DepreciacionPeriodoCerradoError,
            DepreciacionPeriodoNoExisteError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Activo fijo registrado exitosamente",
                "data": ActivoFijoDepreciacionSerializer(activo).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            activo = self.get_object()
        except (NotFound, Http404):
            error = DepreciacionNoEncontradaError(entidad="activo fijo")
            return Response(error.detail, status=error.status_code)

        input_serializer = ActivoFijoDepreciacionWriteSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            activo = ActivoFijoDepreciacionService.modificar(
                user=request.user,
                activo=activo,
                payload=input_serializer.validated_data,
            )
        except (
            DepreciacionPermissionError,
            DepreciacionDatoRequeridoError,
            DepreciacionDatosInvalidosError,
            DepreciacionNoEncontradaError,
            DepreciacionActivoFinalizadoError,
            DepreciacionPeriodoCerradoError,
            DepreciacionPeriodoNoExisteError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Activo fijo actualizado exitosamente",
                "data": ActivoFijoDepreciacionSerializer(activo).data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            activo = self.get_object()
        except (NotFound, Http404):
            error = DepreciacionNoEncontradaError(entidad="activo fijo")
            return Response(error.detail, status=error.status_code)
        datos = ActivoFijoDepreciacionSerializer(activo).data
        try:
            ActivoFijoDepreciacionService.eliminar(user=request.user, activo=activo)
        except (DepreciacionPermissionError, DepreciacionDatosInvalidosError) as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Activo fijo eliminado exitosamente", "data": datos},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path="historico")
    def historico(self, request, pk=None):
        """Cuotas del activo ordenadas por año/mes descendente."""
        try:
            self.get_object()
        except (NotFound, Http404):
            error = DepreciacionNoEncontradaError(entidad="activo fijo")
            return Response(error.detail, status=error.status_code)
        data = DepreciacionPeriodoService.historico_activo(int(pk))
        return Response(
            {"message": "Histórico de depreciación", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path="progreso")
    def progreso(self, request, pk=None):
        try:
            data = ActivoFijoDepreciacionService.progreso_activo(int(pk))
        except DepreciacionNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Progreso de depreciación", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path="proyectar")
    def proyectar_activo(self, request, pk=None):
        try:
            self.get_object()
            data = DepreciacionPeriodoService.proyectar_activo(request.user, int(pk))
        except DepreciacionNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except (
            DepreciacionPermissionError,
            DepreciacionDatosInvalidosError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Proyección de depreciación", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], url_path="proyectar")
    def proyectar_parametros(self, request):
        input_serializer = DepreciacionProyectarSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            data = DepreciacionPeriodoService.proyectar_parametros(
                request.user,
                input_serializer.validated_data,
            )
        except (
            DepreciacionPermissionError,
            DepreciacionDatoRequeridoError,
            DepreciacionDatosInvalidosError,
            DepreciacionNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Proyección de depreciación", "data": data},
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["get"],
        url_path="exportar-proyeccion",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.activofijodepreciacion_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar_proyeccion(self, request, pk=None):
        _validar_permiso_activo(request.user, "view_activofijodepreciacion")
        try:
            return DepreciacionProyeccionExportService.exportar_activo(
                request.user, int(pk), "excel"
            )
        except DepreciacionNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except DepreciacionPermissionError as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=True,
        methods=["get"],
        url_path="imprimir-proyeccion",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.activofijodepreciacion_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir_proyeccion(self, request, pk=None):
        _validar_permiso_activo(request.user, "view_activofijodepreciacion")
        try:
            return DepreciacionProyeccionExportService.exportar_activo(
                request.user, int(pk), "pdf"
            )
        except DepreciacionNoEncontradaError as error:
            return Response(error.detail, status=error.status_code)
        except DepreciacionPermissionError as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["post"],
        url_path="proyectar-exportar",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.activofijodepreciacion_export"],
                methods=["POST"],
            )
        ],
    )
    def proyectar_exportar(self, request):
        _validar_permiso_activo(request.user, "view_activofijodepreciacion")
        input_serializer = DepreciacionProyectarSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            return DepreciacionProyeccionExportService.exportar_simulacion(
                request.user,
                input_serializer.validated_data,
                "excel",
            )
        except (
            DepreciacionPermissionError,
            DepreciacionDatoRequeridoError,
            DepreciacionDatosInvalidosError,
            DepreciacionNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["post"],
        url_path="proyectar-imprimir",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.activofijodepreciacion_print"],
                methods=["POST"],
            )
        ],
    )
    def proyectar_imprimir(self, request):
        _validar_permiso_activo(request.user, "view_activofijodepreciacion")
        input_serializer = DepreciacionProyectarSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            return DepreciacionProyeccionExportService.exportar_simulacion(
                request.user,
                input_serializer.validated_data,
                "pdf",
            )
        except (
            DepreciacionPermissionError,
            DepreciacionDatoRequeridoError,
            DepreciacionDatosInvalidosError,
            DepreciacionNoEncontradaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.activofijodepreciacion_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        _validar_permiso_activo(request.user, "view_activofijodepreciacion")
        queryset = ActivoFijoDepreciacionService.queryset_listado()
        return exportar_queryset_desde_request(
            request,
            queryset,
            ActivoFijoDepreciacion,
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.activofijodepreciacion_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        _validar_permiso_activo(request.user, "view_activofijodepreciacion")
        queryset = ActivoFijoDepreciacionService.queryset_listado()
        return exportar_queryset_desde_request(
            request,
            queryset,
            ActivoFijoDepreciacion,
            tipo_export="pdf",
        )


class DepreciacionPeriodoView(APIView):
    """
    Operaciones masivas por periodo (año + mes).

    ``accion``: ``calcular`` | ``guardar`` | ``contabilizar``.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request, accion: str):
        if accion == "contabilizar":
            input_serializer = DepreciacionContabilizarRequestSerializer(
                data=request.data
            )
        else:
            input_serializer = DepreciacionPeriodoRequestSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        payload = input_serializer.validated_data
        anio = payload["anio"]
        mes = payload["mes"]
        activo_ids = payload.get("activo_ids") or None

        try:
            if accion == "calcular":
                data = DepreciacionPeriodoService.calcular_preview(
                    request.user,
                    anio=anio,
                    mes=mes,
                    activo_ids=activo_ids,
                )
                message = "Cálculo de depreciación"
            elif accion == "guardar":
                data = DepreciacionPeriodoService.guardar_periodo(
                    request.user,
                    anio=anio,
                    mes=mes,
                    activo_ids=activo_ids,
                )
                message = "Depreciación guardada exitosamente"
            elif accion == "contabilizar":
                data = DepreciacionContabilizarService.contabilizar_periodo(
                    request.user,
                    anio=anio,
                    mes=mes,
                    prefijo=payload["prefijo"],
                    dia=payload.get("dia"),
                    activo_ids=activo_ids,
                    periodo_ids=payload.get("periodo_ids"),
                    observaciones=payload.get("observaciones") or None,
                )
                message = "Depreciación contabilizada exitosamente"
            else:
                error = DepreciacionDatosInvalidosError(
                    "Acción no válida.", field="accion"
                )
                return Response(error.detail, status=error.status_code)
        except (
            DepreciacionPermissionError,
            DepreciacionDatoRequeridoError,
            DepreciacionDatosInvalidosError,
            DepreciacionMesCierreError,
            DepreciacionPeriodoDuplicadoError,
            DepreciacionPeriodoNoExisteError,
            DepreciacionPeriodoCerradoError,
            DepreciacionDocumentoPermissionError,
            DepreciacionTipoComprobanteError,
            DepreciacionSinPeriodosPendientesError,
            DepreciacionCentroCostoRequeridoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response({"message": message, "data": data}, status=status.HTTP_200_OK)
