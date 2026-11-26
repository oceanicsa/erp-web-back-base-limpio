"""Views API extracto bancario CxC."""

from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.errors.errores_extracto_bancario import (
    ExtractoBancarioArchivoError,
    ExtractoBancarioLimiteEjecucionesError,
)
from ewoa.cxc.serializers.extracto_bancario_input import (
    parse_detalles_pago,
    parse_documento_cxc_id,
    parse_movimiento_ids,
    parse_selecciones,
)
from ewoa.cxc.services.extracto_bancario_aprobacion_service import (
    ExtractoBancarioAprobacionService,
)
from ewoa.cxc.services.extracto_bancario_service import ExtractoBancarioCxcService
from ewoa.utils.permissions import get_dynamic_permissions


class ExtractoBancarioLimiteView(APIView):
    permission_classes = [
        get_dynamic_permissions(["cxc.view_recibocaja"], methods=["GET"])
    ]

    def get(self, request):
        try:
            result = ExtractoBancarioCxcService.obtener_limite(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class ExtractoBancarioUploadView(APIView):
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [
        get_dynamic_permissions(["cxc.add_recibocaja"], methods=["POST"])
    ]

    def post(self, request):
        try:
            result = ExtractoBancarioCxcService.subir_extracto(
                request.user,
                archivo=request.FILES.get("archivo"),
                data=request.data,
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except ExtractoBancarioLimiteEjecucionesError as exc:
            return Response(exc.detail, status=exc.status_code)
        except ExtractoBancarioArchivoError as exc:
            return Response(exc.detail, status=exc.status_code)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class ExtractoBancarioEjecucionListView(APIView):
    permission_classes = [
        get_dynamic_permissions(["cxc.view_recibocaja"], methods=["GET"])
    ]

    def get(self, request):
        try:
            page = int(request.query_params.get("page", 1))
            limite = int(request.query_params.get("limite", 50))
            result = ExtractoBancarioCxcService.listar_ejecuciones(
                request.user,
                page=page,
                limite=limite,
            )
            return Response(result, status=status.HTTP_200_OK)
        except (TypeError, ValueError):
            return Response(
                {"message": "Parámetros de paginación inválidos."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class ExtractoBancarioEjecucionDetailView(APIView):
    permission_classes = ExtractoBancarioEjecucionListView.permission_classes

    def get(self, request, pk: int):
        try:
            result = ExtractoBancarioCxcService.detalle_ejecucion(
                request.user,
                ejecucion_id=pk,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class ExtractoBancarioAprobarView(APIView):
    permission_classes = [
        get_dynamic_permissions(["cxc.add_recibocaja"], methods=["POST"])
    ]

    def post(self, request, pk: int):
        try:
            movimiento_ids = parse_movimiento_ids(request.data.get("movimiento_ids"))
            selecciones = parse_selecciones(request.data.get("selecciones"))
            detalles_pago = parse_detalles_pago(request.data.get("detalles_pago"))
            result = ExtractoBancarioAprobacionService.aprobar(
                request.user,
                ejecucion_id=pk,
                movimiento_ids=movimiento_ids,
                selecciones=selecciones,
                detalles_pago=detalles_pago,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class ExtractoBancarioRechazarView(APIView):
    permission_classes = ExtractoBancarioAprobarView.permission_classes

    def post(self, request, pk: int):
        try:
            movimiento_ids = parse_movimiento_ids(request.data.get("movimiento_ids"))
            result = ExtractoBancarioAprobacionService.rechazar(
                request.user,
                ejecucion_id=pk,
                movimiento_ids=movimiento_ids,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)


class ExtractoBancarioAsignarView(APIView):
    permission_classes = ExtractoBancarioAprobarView.permission_classes

    def patch(self, request, pk: int):
        try:
            result = ExtractoBancarioAprobacionService.asignar_manual(
                request.user,
                movimiento_id=pk,
                documento_cxc_id=parse_documento_cxc_id(
                    request.data.get("documento_cxc_id")
                ),
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxcCatalogoError as exc:
            return Response(exc.detail, status=exc.status_code)
