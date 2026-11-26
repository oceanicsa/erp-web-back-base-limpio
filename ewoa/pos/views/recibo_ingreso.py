from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from ewoa.common.errors.errores_tercero import (
    TerceroInactiveError,
    TerceroNotFoundError,
)
from ewoa.common.errors.errores_vendedor import (
    VendedorInactiveError,
    VendedorNotFoundError,
)
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
)
from ewoa.contabilidad.services.pos_recibo_contabilidad_manual_service import (
    ContabilizarPosReciboManualService,
    RevertirContabilidadPosReciboManualService,
)
from ewoa.pos.errors.errores_recibo_ingreso import (
    PosReciboIngresoAnuladoNoEditableError,
    PosReciboIngresoNotFoundError,
    PosReciboIngresoNumeroDuplicadoError,
    PosReciboIngresoPermissionError,
    PosReciboIngresoRequiredFieldError,
    PosReciboIngresoSinConsecutivoError,
    PosReciboIngresoValorInvalidoError,
)
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.filters.recibo_ingreso import PosReciboIngresoFilter
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboIngreso
from ewoa.pos.serializers.recibo_ingreso import PosReciboIngresoReadSerializer
from ewoa.pos.services.recibo_ingreso_services import PosReciboIngresoService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class PosReciboIngresoViewSet(SearchableMixin, ModelViewSet):
    """
    Recibos de ingreso POS.
    Listado: mismo criterio que `PaisViewSet` (paginación, búsqueda `search`, filtros, orden).
    """

    serializer_class = PosReciboIngresoReadSerializer
    permission_classes = [DjangoModelPermissions]
    pagination_class = CustomPageNumberPagination
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = PosReciboIngresoFilter
    ordering_fields = ("id", "fecha", "numero", "valor", "created_at", "updated_at")
    ordering = ("-fecha", "-numero")

    search_fields = [
        "observaciones",
        "numero",
        "bodega__descripcion",
        "tercero__nombre_1",
        "tercero__identificacion",
        "vendedor__nombre",
        "forma_de_pago__descripcion",
    ]
    search_date_fields = ["fecha", "created_at"]

    queryset = PosReciboIngreso.objects.select_related(
        "bodega",
        "tercero",
        "vendedor",
        "forma_de_pago",
        "usuario",
    )

    def create(self, request, *args, **kwargs):
        try:
            resultado = PosReciboIngresoService.create_recibo(
                request.user, request.data
            )
            return Response(resultado, status=status.HTTP_201_CREATED)
        except (
            PosReciboIngresoPermissionError,
            PosReciboIngresoRequiredFieldError,
            PosReciboIngresoValorInvalidoError,
            PosReciboIngresoSinConsecutivoError,
            PosReciboIngresoNumeroDuplicadoError,
            PosReciboIngresoAnuladoNoEditableError,
            BodegaNotFoundError,
            PosSeccionBodegaBodegaInactivaError,
            TerceroNotFoundError,
            TerceroInactiveError,
            VendedorNotFoundError,
            VendedorInactiveError,
            FormaPagoNotFoundError,
            FormaPagoInactiveError,
            DocumentoInvalidDataError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def update(self, request, *args, **kwargs):
        try:
            resultado = PosReciboIngresoService.update_recibo(
                request.user, int(kwargs["pk"]), request.data
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosReciboIngresoPermissionError,
            PosReciboIngresoRequiredFieldError,
            PosReciboIngresoValorInvalidoError,
            PosReciboIngresoNotFoundError,
            PosReciboIngresoAnuladoNoEditableError,
            BodegaNotFoundError,
            PosSeccionBodegaBodegaInactivaError,
            TerceroNotFoundError,
            TerceroInactiveError,
            VendedorNotFoundError,
            VendedorInactiveError,
            FormaPagoNotFoundError,
            FormaPagoInactiveError,
            DocumentoInvalidDataError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            resultado = PosReciboIngresoService.delete_recibo(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosReciboIngresoPermissionError,
            PosReciboIngresoNotFoundError,
            DocumentoInvalidDataError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def list(self, request, *args, **kwargs):
        try:
            PosReciboIngresoService.validate_permissions(request.user, "read")
            return super().list(request, *args, **kwargs)
        except PosReciboIngresoPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = PosReciboIngresoService.get_recibo(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosReciboIngresoPermissionError,
            PosReciboIngresoNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=True,
        methods=["post"],
        url_path="contabilizar",
        permission_classes=[
            get_dynamic_permissions(["pos.change_posreciboingreso"], methods=["POST"])
        ],
    )
    def contabilizar(self, request, pk=None, **kwargs):
        try:
            result = ContabilizarPosReciboManualService.ejecutar_ingreso(
                request.user,
                int(pk),
            )
        except ContabilizarDocumentoManualError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(result, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        url_path="revertir-contabilidad",
        permission_classes=[
            get_dynamic_permissions(["pos.change_posreciboingreso"], methods=["POST"])
        ],
    )
    def revertir_contabilidad(self, request, pk=None, **kwargs):
        try:
            result = RevertirContabilidadPosReciboManualService.ejecutar_ingreso(
                request.user,
                int(pk),
            )
        except ContabilizarDocumentoManualError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(result, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        url_path="anular",
        permission_classes=[
            get_dynamic_permissions(["pos.change_posreciboingreso"], methods=["POST"])
        ],
    )
    def anular(self, request, pk=None, **kwargs):
        try:
            resultado = PosReciboIngresoService.anular_recibo(
                request.user, int(pk), request.data
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosReciboIngresoPermissionError,
            PosReciboIngresoRequiredFieldError,
            PosReciboIngresoNotFoundError,
            PosReciboIngresoAnuladoNoEditableError,
            DocumentoInvalidDataError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="siguiente-numero",
        permission_classes=[
            get_dynamic_permissions(["pos.add_posreciboingreso"], methods=["GET"])
        ],
    )
    def siguiente_numero(self, request):
        """Siguiente número sugerido (peek; no reserva consecutivo)."""
        try:
            bodega = request.query_params.get("bodega")
            if bodega in (None, ""):
                raise PosReciboIngresoRequiredFieldError("bodega")
            numero = PosReciboIngresoService.obtener_numero_sugerido(
                request.user, int(bodega)
            )
            return Response(
                {"message": "Número sugerido", "data": {"numero": numero}},
                status=status.HTTP_200_OK,
            )
        except (
            PosReciboIngresoPermissionError,
            PosReciboIngresoRequiredFieldError,
            BodegaNotFoundError,
            PosSeccionBodegaBodegaInactivaError,
            DocumentoInvalidDataError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        except (TypeError, ValueError):
            return Response(
                PosReciboIngresoRequiredFieldError("bodega").detail,
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_posreciboingreso"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            PosReciboIngreso,
            order_by="fecha",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_posreciboingreso"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        if parse_bool_param(request.query_params, "imprimir", default=False):
            try:
                return PosReciboIngresoService.pdf_tirilla_desde_peticion(
                    request.user, request
                )
            except (
                PosReciboIngresoPermissionError,
                PosReciboIngresoRequiredFieldError,
                PosReciboIngresoNotFoundError,
            ) as error:
                return Response(error.detail, status=error.status_code)
        tipo_ex = (request.query_params.get("tipo_export") or "pdf").strip().lower()
        if tipo_ex == "excel":
            return exportar_desde_request(
                request, PosReciboIngreso, order_by="fecha", tipo_export="excel"
            )
        try:
            return PosReciboIngresoService.pdf_listado_carta_desde_peticion(
                request.user, request
            )
        except PosReciboIngresoPermissionError as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="ultima-forma-pago",
        permission_classes=[
            get_dynamic_permissions(["pos.view_posreciboingreso"], methods=["GET"])
        ],
    )
    def ultima_forma_pago(self, request):
        """Retorna la forma de pago del último recibo de ingreso del usuario."""
        ultimo = (
            PosReciboIngreso.objects.filter(usuario=request.user, anulado=False)
            .order_by("-created_at")
            .values_list("forma_de_pago_id", flat=True)
            .first()
        )
        return Response({"forma_de_pago": ultimo})
