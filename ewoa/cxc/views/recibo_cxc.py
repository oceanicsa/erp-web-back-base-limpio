"""
Views de recibo CxC.
"""

from django.db.models import Q, Sum
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
)
from ewoa.contabilidad.services.contabilizar_recibo_cxc_manual_service import (
    ContabilizarReciboCxcManualService,
)
from ewoa.contabilidad.services.revertir_contabilidad_recibo_cxc_manual_service import (
    RevertirContabilidadReciboCxcManualService,
)
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import ReciboCaja
from ewoa.cxc.serializers.recibo_cxc import ReciboCajaReadSerializer
from ewoa.cxc.services.listado_recibos_cxc_excel_service import (
    ListadoRecibosCxcExcelService,
)
from ewoa.cxc.services.listado_recibos_cxc_service import ListadoRecibosCxcService
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.cxc.utils.estado_historial_recibo import (
    anotar_metricas_estado_historial,
    filtrar_recibos_por_estado_historial,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class ReciboCxcViewSet(viewsets.ModelViewSet):
    """
    API de recibos CxC.
    """

    serializer_class = ReciboCajaReadSerializer
    queryset = (
        ReciboCaja.objects.select_related("bodega", "tercero", "usuario")
        .prefetch_related(
            "cuentas_bancarias",
            "facturas_pagadas__documento",
        )
        .all()
    )
    permission_classes = [DjangoModelPermissions]
    pagination_class = CustomPageNumberPagination

    def get_service(self) -> ReciboCxcService:
        return ReciboCxcService()

    def create(self, request, *args, **kwargs):
        try:
            result = self.get_service().create_recibo(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        bodega_id = request.query_params.get("bodega")
        tercero_id = request.query_params.get("tercero")
        numero = request.query_params.get("numero")
        fecha_inicial = request.query_params.get("fecha_inicial")
        fecha_final = request.query_params.get("fecha_final")
        anulado_raw = request.query_params.get("anulado")
        tipo_documento = request.query_params.get("tipo_documento")
        search = request.query_params.get("search", "").strip()
        estado_historial = request.query_params.get("estado_historial")
        if bodega_id not in (None, ""):
            queryset = queryset.filter(bodega_id=bodega_id)
        if tercero_id not in (None, ""):
            queryset = queryset.filter(tercero_id=tercero_id)
        if numero not in (None, ""):
            queryset = queryset.filter(numero_recibo=numero)
        if fecha_inicial not in (None, ""):
            queryset = queryset.filter(fecha__gte=fecha_inicial)
        if fecha_final not in (None, ""):
            queryset = queryset.filter(fecha__lte=fecha_final)
        if anulado_raw not in (None, ""):
            queryset = queryset.filter(
                anulado=str(anulado_raw).lower() in ("1", "true", "si")
            )
        if tipo_documento not in (None, ""):
            queryset = queryset.filter(tipo_documento_recibo=tipo_documento)
        if search:
            filtro = Q(tercero__descripcion__icontains=search) | Q(
                descripcion__icontains=search
            )
            if search.isdigit():
                filtro |= Q(numero_recibo=int(search))
            queryset = queryset.filter(filtro)
        if estado_historial not in (None, ""):
            try:
                queryset = filtrar_recibos_por_estado_historial(
                    queryset, estado_historial
                )
            except CxcCatalogoError as error:
                return Response(error.detail, status=error.status_code)
        else:
            queryset = anotar_metricas_estado_historial(queryset)
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(queryset, many=True)
        return Response({"message": "Recibos de Ingreso", "data": serializer.data})

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response(
            {"message": "Información del Recibo de Ingreso", "data": serializer.data}
        )

    def update(self, request, *args, **kwargs):
        try:
            result = self.get_service().update_recibo(
                request.user,
                int(kwargs["pk"]),
                request.data,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            result = self.get_service().delete_recibo(request.user, int(kwargs["pk"]))
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    @action(methods=["delete"], detail=False, url_path="delete-all")
    def delete_all(self, request):
        self.check_permissions(request)
        service = self.get_service()
        recibos = list(self.get_queryset().values_list("id", flat=True))
        eliminados = 0
        no_eliminados = 0
        for recibo_id in recibos:
            try:
                service.delete_recibo(request.user, recibo_id)
                eliminados += 1
            except Exception:  # noqa: BLE001
                no_eliminados += 1
        return Response(
            {
                "message": "Recibos eliminados exitosamente",
                "data": {"eliminados": eliminados, "no_eliminados": no_eliminados},
            },
            status=status.HTTP_200_OK,
        )

    @action(methods=["post"], detail=True, url_path="anular")
    def anular(self, request, pk=None):
        try:
            result = self.get_service().anular_recibo(
                request.user,
                int(pk),
                request.data.get("motivo") or request.data.get("observaciones") or "",
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    @action(methods=["get"], detail=False, url_path="totales")
    def totales(self, request):
        queryset = self.filter_queryset(self.get_queryset().filter(anulado=False))
        total = (
            queryset.aggregate(total=Sum("cuentas_bancarias__valor_recibido"))["total"]
            or 0
        )
        return Response(
            {"message": "Consulta exitosa", "data": {"valor_total_recibido": total}}
        )

    @action(
        methods=["get"],
        detail=False,
        url_path="siguiente-numero",
        permission_classes=[
            get_dynamic_permissions(["cxc.add_recibocaja"], methods=["GET"])
        ],
    )
    def siguiente_numero(self, request):
        """
        Siguiente número sugerido (peek; no reserva consecutivo).
        """
        try:
            tipo = request.query_params.get("tipo_documento")
            bodega = request.query_params.get("bodega")
            if tipo in (None, "") or bodega in (None, ""):
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="Parámetros requeridos: tipo_documento, bodega.",
                    solution="Envíe tipo_documento y bodega en la query.",
                    field="bodega",
                )
            numero = self.get_service().obtener_numero_sugerido(
                request.user,
                tipo_documento=str(tipo),
                bodega_id=int(bodega),
            )
            return Response(
                {"message": "Número sugerido", "data": {"numero": numero}},
                status=status.HTTP_200_OK,
            )
        except (TypeError, ValueError):
            return Response(
                CxcCatalogoError(
                    code="CXCREC_006",
                    message="El parámetro bodega debe ser numérico.",
                    solution="Envíe un id de bodega válido.",
                    field="bodega",
                ).detail,
                status=status.HTTP_400_BAD_REQUEST,
            )
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    @action(
        methods=["get"],
        detail=False,
        url_path="listado",
        permission_classes=[
            get_dynamic_permissions(["cxc.view_recibocaja"], methods=["GET"])
        ],
    )
    def listado(self, request):
        """Listado de recibos (carta): presentacion=relacion|pagos|total-tercero.

        Con excel=true devuelve .xlsx.
        """
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return ListadoRecibosCxcExcelService.export_excel(request)
            return ListadoRecibosCxcService.generar_pdf(request)
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    @action(methods=["get"], detail=False, url_path="exportar")
    def exportar(self, request):
        return exportar_desde_request(request, ReciboCaja, tipo_export="excel")

    @action(methods=["get"], detail=False, url_path="imprimir")
    def imprimir(self, request):
        try:
            recibo_id = request.query_params.get("id")
            if recibo_id in (None, ""):
                raise CxcCatalogoError(
                    code="CXCREC_006",
                    message="El parámetro id es requerido para imprimir el recibo.",
                    solution="Envíe ?id=<id_recibo> en la URL.",
                    field="id",
                )
            return self.get_service().imprimir_recibo(
                request.user, request, int(recibo_id)
            )
        except ValueError:
            return Response(
                CxcCatalogoError(
                    code="CXCREC_006",
                    message="El parámetro id debe ser numérico.",
                    solution="Envíe un id de recibo válido.",
                    field="id",
                ).detail,
                status=status.HTTP_400_BAD_REQUEST,
            )
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    @action(methods=["get"], detail=True, url_path="imprimir")
    def imprimir_detalle(self, request, pk=None):
        """
        Ruta REST por recurso individual: /recibos/{id}/imprimir/.
        """
        try:
            return self.get_service().imprimir_recibo(request.user, request, int(pk))
        except ValueError:
            return Response(
                CxcCatalogoError(
                    code="CXCREC_006",
                    message="El parámetro id debe ser numérico.",
                    solution="Envíe un id de recibo válido.",
                    field="id",
                ).detail,
                status=status.HTTP_400_BAD_REQUEST,
            )
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    @action(
        methods=["post"],
        detail=True,
        url_path="mail",
        permission_classes=[
            get_dynamic_permissions(["cxc.view_recibocaja"], methods=["POST"])
        ],
    )
    def mail(self, request, pk=None):
        try:
            result = self.get_service().enviar_recibo_por_email(
                request.user, int(pk), request, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxc.change_recibocaja"], methods=["POST"])
        ],
        url_path="contabilizar",
    )
    def contabilizar(self, request, pk=None):
        try:
            result = ContabilizarReciboCxcManualService.ejecutar(
                request.user,
                int(pk),
            )
        except ContabilizarDocumentoManualError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(result, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["cxc.change_recibocaja"], methods=["POST"])
        ],
        url_path="revertir-contabilidad",
    )
    def revertir_contabilidad(self, request, pk=None):
        try:
            result = RevertirContabilidadReciboCxcManualService.ejecutar(
                request.user,
                int(pk),
            )
        except ContabilizarDocumentoManualError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(result, status=status.HTTP_200_OK)
