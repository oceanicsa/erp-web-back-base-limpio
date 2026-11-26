"""
API REST — maestro activos fijos (HU-AF-02).

Base: ``/api/contabilidad/activo-fijo/``

CRUD en tenant. Ubicación funcional UI: Datos de Facturación.
"""

from __future__ import annotations

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_activo_fijo import (
    ActivoFijoDatoRequeridoError,
    ActivoFijoDatosInvalidosError,
    ActivoFijoEnUsoError,
    ActivoFijoNoEncontradoError,
    ActivoFijoPermissionError,
    ActivoFijoTipoInactivoError,
)
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.serializers.activo_fijo import (
    ActivoFijoSerializer,
    ActivoFijoWriteSerializer,
)
from ewoa.contabilidad.services.activo_fijo_service import ActivoFijoService
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions

_ERRORES_ESCRITURA = (
    ActivoFijoPermissionError,
    ActivoFijoDatoRequeridoError,
    ActivoFijoDatosInvalidosError,
    ActivoFijoTipoInactivoError,
    ActivoFijoEnUsoError,
)


def _parse_bool_query(raw: str | None) -> bool | None:
    if raw is None or raw == "":
        return None
    val = str(raw).strip().lower()
    if val in ("1", "true", "t", "yes", "si", "sí"):
        return True
    if val in ("0", "false", "f", "no"):
        return False
    return None


class ActivoFijoViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = ActivoFijoSerializer
    queryset = ActivoFijo.objects.select_related("regla_depreciacion").all()
    permission_classes = [DjangoModelPermissions]
    service_class = ActivoFijoService
    permission_error_class = ActivoFijoPermissionError

    def get_queryset(self):
        queryset = ActivoFijo.objects.select_related("regla_depreciacion").all()
        request = getattr(self, "request", None)
        if request is not None and request.query_params.get("ordering"):
            return queryset
        return queryset.order_by("codigo")

    def list(self, request, *args, **kwargs):
        try:
            tipo_raw = request.query_params.get("regla_depreciacion_id")
            if tipo_raw in (None, ""):
                tipo_raw = request.query_params.get("tipo_activo_fijo_id")
            tipo_id = int(tipo_raw) if tipo_raw not in (None, "") else None
            activo = _parse_bool_query(request.query_params.get("activo"))
            solo_sel = _parse_bool_query(
                request.query_params.get("solo_seleccionables")
            )
            solo_dep = _parse_bool_query(
                request.query_params.get("solo_para_depreciar")
            )
            resultado = ActivoFijoService.listar(
                request.user,
                regla_depreciacion_id=tipo_id,
                activo=activo,
                solo_seleccionables=bool(solo_sel),
                solo_para_depreciar=bool(solo_dep),
            )
        except (TypeError, ValueError):
            error = ActivoFijoDatosInvalidosError(
                "Parámetros de filtro no válidos.",
                field="filtros",
            )
            return Response(error.detail, status=error.status_code)
        except ActivoFijoPermissionError as error:
            return Response(error.detail, status=error.status_code)
        return Response(resultado, status=status.HTTP_200_OK)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = ActivoFijoService.obtener_por_id(
                request.user, int(kwargs["pk"])
            )
        except (NotFound, Http404, ActivoFijoNoEncontradoError):
            error = ActivoFijoNoEncontradoError()
            return Response(error.detail, status=error.status_code)
        except ActivoFijoPermissionError as error:
            return Response(error.detail, status=error.status_code)
        except (TypeError, ValueError):
            error = ActivoFijoNoEncontradoError()
            return Response(error.detail, status=error.status_code)
        return Response(resultado, status=status.HTTP_200_OK)

    def create(self, request, *args, **kwargs):
        input_serializer = ActivoFijoWriteSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            registro = ActivoFijoService.adicionar(
                user=request.user,
                payload=input_serializer.validated_data,
            )
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Activo fijo registrado exitosamente",
                "data": ActivoFijoSerializer(registro).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        kwargs.pop("partial", False)
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = ActivoFijoNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        input_serializer = ActivoFijoWriteSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            registro = ActivoFijoService.modificar(
                user=request.user,
                registro=registro,
                payload=input_serializer.validated_data,
            )
        except _ERRORES_ESCRITURA as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Activo fijo actualizado exitosamente",
                "data": ActivoFijoSerializer(registro).data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = ActivoFijoNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        datos = ActivoFijoSerializer(registro).data
        try:
            ActivoFijoService.eliminar(user=request.user, registro=registro)
        except (ActivoFijoPermissionError, ActivoFijoEnUsoError) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Activo fijo eliminado exitosamente",
                "data": datos,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="inactivar")
    def inactivar(self, request, pk=None):
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = ActivoFijoNoEncontradoError()
            return Response(error.detail, status=error.status_code)
        try:
            registro = ActivoFijoService.inactivar(user=request.user, registro=registro)
        except ActivoFijoPermissionError as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Activo fijo inactivado exitosamente",
                "data": ActivoFijoSerializer(registro).data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.activo_fijo_export"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            ActivoFijo,
            order_by="codigo",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["contabilidad.activo_fijo_print"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request,
            ActivoFijo,
            order_by="codigo",
            tipo_export="pdf",
        )
