"""API — cuentas con base (tenant)."""

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_cuenta_base import (
    CuentaBaseDatoRequeridoError,
    CuentaBaseDatosInvalidosError,
    CuentaBaseEnUsoError,
    CuentaBaseExistenteError,
    CuentaBaseNoEncontradaError,
    CuentaBasePermissionError,
)
from ewoa.contabilidad.models.cuenta_base_retencion import CuentaBaseRetencion
from ewoa.contabilidad.serializers.cuenta_base import (
    CuentaBaseRetencionCreateSerializer,
    CuentaBaseRetencionSerializer,
    CuentaBaseRetencionUpdateSerializer,
)
from ewoa.contabilidad.services.cuenta_base_service import CuentaBaseRetencionService
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions


class CuentaBaseRetencionViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = CuentaBaseRetencionSerializer
    queryset = CuentaBaseRetencion.objects.select_related("cuenta_contable").all()
    permission_classes = [DjangoModelPermissions]
    service_class = CuentaBaseRetencionService
    permission_error_class = CuentaBasePermissionError

    def get_queryset(self):
        queryset = CuentaBaseRetencion.objects.select_related("cuenta_contable")
        request = getattr(self, "request", None)
        if request is not None and request.query_params.get("ordering"):
            return queryset
        return queryset.order_by(
            "cuenta_contable__cuenta_contable",
            "tipo",
            "-fecha",
        )

    def list(self, request, *args, **kwargs):
        try:
            resultado = CuentaBaseRetencionService.listar(request.user)
            return Response(resultado, status=status.HTTP_200_OK)
        except CuentaBasePermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = CuentaBaseRetencionService.obtener_por_id(
                request.user,
                int(kwargs["pk"]),
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (CuentaBasePermissionError, CuentaBaseNoEncontradaError) as error:
            return Response(error.detail, status=error.status_code)

    def create(self, request, *args, **kwargs):
        input_serializer = CuentaBaseRetencionCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            registro = CuentaBaseRetencionService.adicionar(
                user=request.user,
                payload=input_serializer.validated_data,
            )
        except (
            CuentaBasePermissionError,
            CuentaBaseDatoRequeridoError,
            CuentaBaseExistenteError,
            CuentaBaseDatosInvalidosError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        response_serializer = CuentaBaseRetencionSerializer(registro)
        return Response(
            {
                "message": "Cuenta con base registrado exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        kwargs.pop("partial", False)
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = CuentaBaseNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        input_serializer = CuentaBaseRetencionUpdateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            registro = CuentaBaseRetencionService.modificar(
                user=request.user,
                registro=registro,
                payload=input_serializer.validated_data,
            )
        except (
            CuentaBasePermissionError,
            CuentaBaseDatoRequeridoError,
            CuentaBaseExistenteError,
            CuentaBaseDatosInvalidosError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            PlanDeCuentasTipoMovimientoRequeridaError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        response_serializer = CuentaBaseRetencionSerializer(registro)
        return Response(
            {
                "message": "Cuenta con base actualizado exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            registro = self.get_object()
        except (NotFound, Http404):
            error = CuentaBaseNoEncontradaError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(registro).data
        try:
            CuentaBaseRetencionService.eliminar(
                user=request.user,
                registro=registro,
            )
        except (CuentaBasePermissionError, CuentaBaseEnUsoError) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Cuenta con base eliminado exitosamente",
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.cuentabaseretencion_export"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        CuentaBaseRetencionService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            CuentaBaseRetencion,
            order_by="cuenta_contable__cuenta_contable",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.cuentabaseretencion_print"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        CuentaBaseRetencionService.validar_permiso_ver(request.user)
        return exportar_desde_request(
            request,
            CuentaBaseRetencion,
            order_by="cuenta_contable__cuenta_contable",
            tipo_export="pdf",
        )


CuentaBaseRetencionViewSet.delete_all.url_path = "delete-all"
