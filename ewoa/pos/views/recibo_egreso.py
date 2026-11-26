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
from ewoa.pos.errors.errores_recibo_egreso import (
    PosReciboEgresoAnuladoNoEditableError,
    PosReciboEgresoNotFoundError,
    PosReciboEgresoNumeroDuplicadoError,
    PosReciboEgresoPermissionError,
    PosReciboEgresoRequiredFieldError,
    PosReciboEgresoSinConsecutivoError,
    PosReciboEgresoValorInvalidoError,
)
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.filters.recibo_egreso import PosReciboEgresoFilter
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso
from ewoa.pos.serializers.recibo_egreso import PosReciboEgresoReadSerializer
from ewoa.pos.services.recibo_egreso_services import PosReciboEgresoService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class PosReciboEgresoViewSet(SearchableMixin, ModelViewSet):
    """Recibos de egreso POS (mismo criterio de listado que recibo ingreso)."""

    serializer_class = PosReciboEgresoReadSerializer
    permission_classes = [DjangoModelPermissions]
    pagination_class = CustomPageNumberPagination
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = PosReciboEgresoFilter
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

    queryset = PosReciboEgreso.objects.select_related(
        "bodega",
        "tercero",
        "vendedor",
        "forma_de_pago",
        "usuario",
    )

    def create(self, request, *args, **kwargs):
        try:
            resultado = PosReciboEgresoService.create_recibo(request.user, request.data)
            return Response(resultado, status=status.HTTP_201_CREATED)
        except (
            PosReciboEgresoPermissionError,
            PosReciboEgresoRequiredFieldError,
            PosReciboEgresoValorInvalidoError,
            PosReciboEgresoSinConsecutivoError,
            PosReciboEgresoNumeroDuplicadoError,
            PosReciboEgresoAnuladoNoEditableError,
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
            resultado = PosReciboEgresoService.update_recibo(
                request.user, int(kwargs["pk"]), request.data
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosReciboEgresoPermissionError,
            PosReciboEgresoRequiredFieldError,
            PosReciboEgresoValorInvalidoError,
            PosReciboEgresoNotFoundError,
            PosReciboEgresoAnuladoNoEditableError,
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
            resultado = PosReciboEgresoService.delete_recibo(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosReciboEgresoPermissionError,
            PosReciboEgresoNotFoundError,
            DocumentoInvalidDataError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    def list(self, request, *args, **kwargs):
        try:
            PosReciboEgresoService.validate_permissions(request.user, "read")
            return super().list(request, *args, **kwargs)
        except PosReciboEgresoPermissionError as error:
            return Response(error.detail, status=error.status_code)

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = PosReciboEgresoService.get_recibo(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosReciboEgresoPermissionError,
            PosReciboEgresoNotFoundError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=True,
        methods=["post"],
        url_path="contabilizar",
        permission_classes=[
            get_dynamic_permissions(["pos.change_posreciboegreso"], methods=["POST"])
        ],
    )
    def contabilizar(self, request, pk=None, **kwargs):
        try:
            result = ContabilizarPosReciboManualService.ejecutar_egreso(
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
            get_dynamic_permissions(["pos.change_posreciboegreso"], methods=["POST"])
        ],
    )
    def revertir_contabilidad(self, request, pk=None, **kwargs):
        try:
            result = RevertirContabilidadPosReciboManualService.ejecutar_egreso(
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
            get_dynamic_permissions(["pos.change_posreciboegreso"], methods=["POST"])
        ],
    )
    def anular(self, request, pk=None, **kwargs):
        try:
            resultado = PosReciboEgresoService.anular_recibo(
                request.user, int(pk), request.data
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            PosReciboEgresoPermissionError,
            PosReciboEgresoRequiredFieldError,
            PosReciboEgresoNotFoundError,
            PosReciboEgresoAnuladoNoEditableError,
            DocumentoInvalidDataError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="siguiente-numero",
        permission_classes=[
            get_dynamic_permissions(["pos.add_posreciboegreso"], methods=["GET"])
        ],
    )
    def siguiente_numero(self, request):
        """Siguiente número sugerido (peek; no reserva consecutivo)."""
        try:
            bodega = request.query_params.get("bodega")
            if bodega in (None, ""):
                raise PosReciboEgresoRequiredFieldError("bodega")
            numero = PosReciboEgresoService.obtener_numero_sugerido(
                request.user, int(bodega)
            )
            return Response(
                {"message": "Número sugerido", "data": {"numero": numero}},
                status=status.HTTP_200_OK,
            )
        except (
            PosReciboEgresoPermissionError,
            PosReciboEgresoRequiredFieldError,
            BodegaNotFoundError,
            PosSeccionBodegaBodegaInactivaError,
            DocumentoInvalidDataError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        except (TypeError, ValueError):
            return Response(
                PosReciboEgresoRequiredFieldError("bodega").detail,
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_posreciboegreso"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            PosReciboEgreso,
            order_by="fecha",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["pos.view_posreciboegreso"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        if parse_bool_param(request.query_params, "imprimir", default=False):
            try:
                return PosReciboEgresoService.pdf_tirilla_desde_peticion(
                    request.user, request
                )
            except (
                PosReciboEgresoPermissionError,
                PosReciboEgresoRequiredFieldError,
                PosReciboEgresoNotFoundError,
            ) as error:
                return Response(error.detail, status=error.status_code)
        tipo_ex = (request.query_params.get("tipo_export") or "pdf").strip().lower()
        if tipo_ex == "excel":
            return exportar_desde_request(
                request, PosReciboEgreso, order_by="fecha", tipo_export="excel"
            )
        try:
            return PosReciboEgresoService.pdf_listado_carta_desde_peticion(
                request.user, request
            )
        except PosReciboEgresoPermissionError as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        url_path="ultima-forma-pago",
        permission_classes=[
            get_dynamic_permissions(["pos.view_posreciboegreso"], methods=["GET"])
        ],
    )
    def ultima_forma_pago(self, request):
        """Retorna la forma de pago del último recibo de egreso del usuario."""
        ultimo = (
            PosReciboEgreso.objects.filter(usuario=request.user, anulado=False)
            .order_by("-created_at")
            .values_list("forma_de_pago_id", flat=True)
            .first()
        )
        return Response({"forma_de_pago": ultimo})
