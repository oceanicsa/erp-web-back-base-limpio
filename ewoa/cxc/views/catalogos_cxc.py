"""Views para consecutivos y catálogos CxC."""

from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import (
    BancoCaja,
    ConsecutivoNotaCreditoCxc,
    ConsecutivoReciboCxc,
    CuentaBancariaCaja,
)
from ewoa.cxc.serializers.catalogos_cxc import (
    BancoCajaSerializer,
    ConsecutivoNotaCreditoCxcSerializer,
    ConsecutivoReciboCxcSerializer,
    CuentaBancariaCajaSerializer,
)
from ewoa.cxc.services.catalogos_cxc_service import (
    BancoCajaService,
    ConsecutivoNotaCreditoCxcService,
    ConsecutivoReciboCxcService,
    CuentaBancariaCajaService,
)
from ewoa.importer.models.cxc import ImportarCxcBancoCaja, ImportarCxcCuentaBancariaCaja
from ewoa.utils.permissions import get_dynamic_permissions


class ConsecutivoReciboCxcViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = ConsecutivoReciboCxcSerializer
    queryset = ConsecutivoReciboCxc.objects.select_related("bodega").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["bodega__descripcion"]
    search_date_fields = ["created_at"]
    service_class = ConsecutivoReciboCxcService

    def create(self, request):
        try:
            serializer = self.serializer_class(data=request.data)
            result = ConsecutivoReciboCxcService.create(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def update(self, request, pk=None, partial=False):
        try:
            instance = ConsecutivoReciboCxc.objects.get(pk=pk)
            serializer = self.serializer_class(
                instance, data=request.data, partial=partial
            )
            result = ConsecutivoReciboCxcService.update(
                request.user, int(pk), serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except ConsecutivoReciboCxc.DoesNotExist:
            return Response(
                CxcCatalogoError(
                    code="CXCCONRC_003",
                    message="Consecutivo no existe.",
                    solution="Verifique el consecutivo solicitado.",
                    field="consecutivo_recibo",
                    status_code=404,
                ).detail,
                status=404,
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def destroy(self, request, pk=None):
        try:
            return Response(
                ConsecutivoReciboCxcService.delete(request.user, int(pk)),
                status=status.HTTP_200_OK,
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            return Response(
                ConsecutivoReciboCxcService.get_by_id(request.user, int(pk)),
                status=status.HTTP_200_OK,
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def list(self, request, *args, **kwargs):
        try:
            ConsecutivoReciboCxcService._validate_permissions(request.user, "view")
            return super().list(request, *args, **kwargs)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["cxc.delete_consecutivorecibocxc"], methods=["POST"]
            )
        ],
    )
    def delete_all(self, request):
        try:
            return Response(ConsecutivoReciboCxcService.delete_all(request), status=200)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_consecutivorecibocxc"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, ConsecutivoReciboCxc, tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_consecutivorecibocxc"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, ConsecutivoReciboCxc)


class ConsecutivoNotaCreditoCxcViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = ConsecutivoNotaCreditoCxcSerializer
    queryset = ConsecutivoNotaCreditoCxc.objects.select_related("bodega").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["bodega__descripcion"]
    search_date_fields = ["created_at"]
    service_class = ConsecutivoNotaCreditoCxcService

    def create(self, request):
        try:
            serializer = self.serializer_class(data=request.data)
            result = ConsecutivoNotaCreditoCxcService.create(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def update(self, request, pk=None, partial=False):
        try:
            instance = ConsecutivoNotaCreditoCxc.objects.get(pk=pk)
            serializer = self.serializer_class(
                instance, data=request.data, partial=partial
            )
            result = ConsecutivoNotaCreditoCxcService.update(
                request.user, int(pk), serializer
            )
            return Response(result, status=status.HTTP_200_OK)
        except ConsecutivoNotaCreditoCxc.DoesNotExist:
            return Response(
                CxcCatalogoError(
                    code="CXCCONNC_003",
                    message="Consecutivo no existe.",
                    solution="Verifique el consecutivo solicitado.",
                    field="consecutivo_nota_credito",
                    status_code=404,
                ).detail,
                status=404,
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def destroy(self, request, pk=None):
        try:
            return Response(
                ConsecutivoNotaCreditoCxcService.delete(request.user, int(pk)),
                status=status.HTTP_200_OK,
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            return Response(
                ConsecutivoNotaCreditoCxcService.get_by_id(request.user, int(pk)),
                status=status.HTTP_200_OK,
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def list(self, request, *args, **kwargs):
        try:
            ConsecutivoNotaCreditoCxcService._validate_permissions(request.user, "view")
            return super().list(request, *args, **kwargs)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["cxc.delete_consecutivonotacreditocxc"], methods=["POST"]
            )
        ],
    )
    def delete_all(self, request):
        try:
            return Response(
                ConsecutivoNotaCreditoCxcService.delete_all(request), status=200
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["cxc.view_consecutivonotacreditocxc"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, ConsecutivoNotaCreditoCxc, tipo_export="excel"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["cxc.view_consecutivonotacreditocxc"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, ConsecutivoNotaCreditoCxc)


class BancoCajaViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = BancoCajaSerializer
    queryset = BancoCaja.objects.all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["descripcion"]
    search_date_fields = ["created_at"]
    service_class = BancoCajaService
    import_model = ImportarCxcBancoCaja

    def create(self, request):
        try:
            serializer = self.serializer_class(data=request.data)
            return Response(
                BancoCajaService.create(request.user, serializer), status=201
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def update(self, request, pk=None, partial=False):
        try:
            instance = BancoCaja.objects.get(pk=pk)
            serializer = self.serializer_class(
                instance, data=request.data, partial=partial
            )
            return Response(
                BancoCajaService.update(request.user, serializer), status=200
            )
        except BancoCaja.DoesNotExist:
            err = CxcCatalogoError(
                code="BAN_003",
                message="Banco/Caja no existe.",
                solution="Verifique el registro solicitado.",
                field="banco",
                status_code=404,
            )
            return Response(err.detail, status=404)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def destroy(self, request, pk=None):
        try:
            return Response(BancoCajaService.delete(request.user, int(pk)), status=200)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            return Response(
                BancoCajaService.get_by_id(request.user, int(pk)), status=200
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def list(self, request, *args, **kwargs):
        try:
            BancoCajaService._validate_permissions(request.user, "view")
            return super().list(request, *args, **kwargs)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxc.delete_bancocaja"], methods=["POST"])
        ],
    )
    def delete_all(self, request):
        try:
            return Response(BancoCajaService.delete_all(request), status=200)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_bancocaja"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, BancoCaja, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_bancocaja"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, BancoCaja)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_bancocaja"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_bancocaja"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxc.add_bancocaja"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class CuentaBancariaCajaViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = CuentaBancariaCajaSerializer
    queryset = CuentaBancariaCaja.objects.select_related("banco_caja").all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["numero_cuenta", "banco_caja__descripcion"]
    search_date_fields = ["created_at"]
    service_class = CuentaBancariaCajaService
    import_model = ImportarCxcCuentaBancariaCaja

    def create(self, request):
        try:
            serializer = self.serializer_class(data=request.data)
            return Response(
                CuentaBancariaCajaService.create(request.user, serializer), status=201
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def update(self, request, pk=None, partial=False):
        try:
            instance = CuentaBancariaCaja.objects.get(pk=pk)
            serializer = self.serializer_class(
                instance, data=request.data, partial=partial
            )
            return Response(
                CuentaBancariaCajaService.update(request.user, serializer), status=200
            )
        except CuentaBancariaCaja.DoesNotExist:
            err = CxcCatalogoError(
                code="CTABAN_003",
                message="Cuenta bancaria no existe.",
                solution="Verifique el registro solicitado.",
                field="cuenta_bancaria",
                status_code=404,
            )
            return Response(err.detail, status=404)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def destroy(self, request, pk=None):
        try:
            return Response(
                CuentaBancariaCajaService.delete(request.user, int(pk)), status=200
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            return Response(
                CuentaBancariaCajaService.get_by_id(request.user, int(pk)), status=200
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    def list(self, request, *args, **kwargs):
        try:
            CuentaBancariaCajaService._validate_permissions(request.user, "view")
            return super().list(request, *args, **kwargs)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxc.delete_cuentabancariacaja"], methods=["POST"])
        ],
    )
    def delete_all(self, request):
        try:
            return Response(CuentaBancariaCajaService.delete_all(request), status=200)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_cuentabancariacaja"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, CuentaBancariaCaja, tipo_export="excel")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_cuentabancariacaja"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, CuentaBancariaCaja)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_cuentabancariacaja"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["cxc.view_cuentabancariacaja"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxc.add_cuentabancariacaja"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
