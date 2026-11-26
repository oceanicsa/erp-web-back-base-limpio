"""API — definición de cierres contables."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.contabilidad.errors.errores_cierre_contable import (
    CierreContableCuentaCierreConflictoError,
    CierreContableDatoRequeridoError,
    CierreContableDatosInvalidosError,
    CierreContableEnUsoError,
    CierreContableExistenteError,
    CierreContableNoEncontradoError,
    CierreContablePermissionError,
    CierreContableTipoComprobanteNoDefinidoError,
    CierreContableTipoComprobanteNoPermitidoError,
)
from ewoa.contabilidad.errors.errores_contabilidad import (
    ContabilidadError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.cierre_contable import CierreContable
from ewoa.contabilidad.serializers.cierre_contable import CierreContableSerializer
from ewoa.contabilidad.services.cierre_contable_export_query import (
    resolver_filtros_export_cierre_contable,
)
from ewoa.contabilidad.services.cierre_contable_informe_service import (
    CierreContableInformeService,
)
from ewoa.contabilidad.services.cierre_contable_service import CierreContableService
from ewoa.core.utils.exporter_excel_pdf import ExportarFormato, exportar_generico
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions


class CierreContableDefinirViewSet(CustomModelViewSet, viewsets.GenericViewSet):
    serializer_class = CierreContableSerializer
    queryset = CierreContable.objects.all()
    service_class = CierreContableService
    permission_error_class = CierreContablePermissionError
    http_method_names = ["get", "post", "put", "delete", "head", "options"]

    def _manejar_errores(self, error):
        return Response(error.detail, status=error.status_code)

    def list(self, request, *args, **kwargs):
        try:
            datos = CierreContableService.listar(user=request.user)
        except CierreContablePermissionError as error:
            return self._manejar_errores(error)

        return Response(
            {
                "message": "Cierres contables",
                "data": datos,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            datos = CierreContableService.obtener(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except (
            CierreContablePermissionError,
            CierreContableNoEncontradoError,
        ) as error:
            return self._manejar_errores(error)

        return Response(
            {
                "message": "Cierre contable",
                "data": datos,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            cierre = CierreContableService.adicionar(
                user=request.user,
                payload=request.data,
            )
        except (
            CierreContablePermissionError,
            CierreContableDatoRequeridoError,
            CierreContableExistenteError,
            CierreContableDatosInvalidosError,
            CierreContableCuentaCierreConflictoError,
            CierreContableTipoComprobanteNoDefinidoError,
            CierreContableTipoComprobanteNoPermitidoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            TipoComprobanteNoEncontradoError,
            TipoComprobanteInactivoError,
            CentroCostoNotFoundError,
            ContabilidadError,
        ) as error:
            return self._manejar_errores(error)

        serializer = self.get_serializer(cierre)
        return Response(
            {
                "message": "Cierre contable registrado exitosamente",
                "data": serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        try:
            cierre = CierreContableService.modificar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
                payload=request.data,
            )
        except (
            CierreContablePermissionError,
            CierreContableNoEncontradoError,
            CierreContableDatoRequeridoError,
            CierreContableExistenteError,
            CierreContableDatosInvalidosError,
            CierreContableCuentaCierreConflictoError,
            CierreContableTipoComprobanteNoDefinidoError,
            CierreContableTipoComprobanteNoPermitidoError,
            PlanDeCuentasNoEncontradaError,
            PlanDeCuentasInactivaError,
            TipoComprobanteNoEncontradoError,
            TipoComprobanteInactivoError,
            CentroCostoNotFoundError,
            ContabilidadError,
        ) as error:
            return self._manejar_errores(error)

        serializer = self.get_serializer(cierre)
        return Response(
            {
                "message": "Cierre contable actualizado exitosamente",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            datos = CierreContableService.eliminar(
                user=request.user,
                registro_id=int(kwargs["pk"]),
            )
        except (
            CierreContablePermissionError,
            CierreContableNoEncontradoError,
            CierreContableEnUsoError,
        ) as error:
            return self._manejar_errores(error)

        return Response(
            {
                "message": "Cierre contable eliminado exitosamente",
                "data": datos,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_cierrecontable"],
                methods=["GET"],
            )
        ],
    )
    def exportar(self, request):
        try:
            CierreContableService.validar_permiso_ver(user=request.user)
        except CierreContablePermissionError as error:
            return self._manejar_errores(error)

        filtros, order_by = resolver_filtros_export_cierre_contable(
            request, order_by="descripcion"
        )
        return exportar_generico(
            request=request,
            formato=ExportarFormato.EXCEL,
            modelo=CierreContable,
            columnas=CierreContable.obtener_columnas_exportar(),
            order_by=order_by,
            **filtros,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_cierrecontable"],
                methods=["GET"],
            )
        ],
    )
    def imprimir(self, request):
        try:
            CierreContableService.validar_permiso_ver(user=request.user)
        except CierreContablePermissionError as error:
            return self._manejar_errores(error)

        return CierreContableInformeService.generar_pdf(request)


CierreContableDefinirViewSet.delete_all.url_path = "delete-all"
