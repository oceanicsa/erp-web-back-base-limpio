"""
API comprobante de egreso / nota crédito CxP.
"""

from django.http import FileResponse, HttpResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
)
from ewoa.contabilidad.services.contabilizar_egreso_cxp_manual_service import (
    ContabilizarEgresoCxpManualService,
)
from ewoa.contabilidad.services.revertir_contabilidad_egreso_cxp_manual_service import (
    RevertirContabilidadEgresoCxpManualService,
)
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.services.comprobante_egreso_cxp_service import ComprobanteEgresoCxpService
from ewoa.cxp.services.listado_comprobante_egreso_cxp_excel_service import (
    ListadoComprobanteEgresoCxpExcelService,
)
from ewoa.cxp.services.listado_comprobante_egreso_cxp_service import (
    ListadoComprobanteEgresoCxpService,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_bool_param


class ComprobanteEgresoCxpViewSet(viewsets.ViewSet):
    """
    POST crear; GET detalle (?export=excel|pdf, ?imprimir=1), DELETE y POST anular.
    """

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _parse_pk_or_raise(pk):
        try:
            return int(pk)
        except (TypeError, ValueError) as exc:
            raise CxpError(
                code="CXPEGR_006",
                message="El identificador del comprobante no es válido.",
                solution="Envía un número de comprobante válido en la URL.",
                field="id",
            ) from exc

    def create(self, request, *args, **kwargs):
        try:
            result = ComprobanteEgresoCxpService.crear(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def list(self, request, *args, **kwargs):
        try:
            fecha = request.query_params.get("fecha") or None
            tipo = request.query_params.get("tipo") or None
            search = request.query_params.get("search") or None
            anulado = parse_bool_param(request.query_params, "anulado")
            result = ComprobanteEgresoCxpService.listar(
                request.user,
                fecha=fecha,
                tipo=tipo,
                search=search,
                anulado=anulado,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None, *args, **kwargs):
        try:
            export = request.query_params.get("export")
            imprimir = (request.query_params.get("imprimir") or "").lower()
            ex = None
            if (export or "").lower() == "excel":
                ex = "excel"
            elif (export or "").lower() in ("pdf", "imprimir") or imprimir in (
                "1",
                "true",
                "si",
            ):
                ex = "pdf"
            result = ComprobanteEgresoCxpService.obtener(
                request.user, self._parse_pk_or_raise(pk), export=ex, request=request
            )
            if isinstance(result, (FileResponse, HttpResponse)):
                return result
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def destroy(self, request, pk=None, *args, **kwargs):
        try:
            result = ComprobanteEgresoCxpService.eliminar(
                request.user, self._parse_pk_or_raise(pk)
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def update(self, request, pk=None, *args, **kwargs):
        try:
            result = ComprobanteEgresoCxpService.actualizar(
                request.user, self._parse_pk_or_raise(pk), request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def partial_update(self, request, pk=None, *args, **kwargs):
        return self.update(request, pk=pk)

    @action(methods=["post"], detail=True, url_path="anular")
    def anular(self, request, pk=None):
        try:
            result = ComprobanteEgresoCxpService.anular(
                request.user, self._parse_pk_or_raise(pk)
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(methods=["get"], detail=True, url_path="imprimir")
    def imprimir(self, request, pk=None):
        try:
            result = ComprobanteEgresoCxpService.obtener(
                request.user, self._parse_pk_or_raise(pk), export="pdf", request=request
            )
            if isinstance(result, (FileResponse, HttpResponse)):
                return result
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(methods=["post"], detail=True, url_path="mail")
    def mail(self, request, pk=None):
        try:
            result = ComprobanteEgresoCxpService.enviar_comprobante_por_email(
                request.user,
                self._parse_pk_or_raise(pk),
                request.data,
                request=request,
            )
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        methods=["post"],
        detail=True,
        url_path="contabilizar",
        permission_classes=[
            get_dynamic_permissions(["cxp.change_egresopago"], methods=["POST"])
        ],
    )
    def contabilizar(self, request, pk=None):
        try:
            result = ContabilizarEgresoCxpManualService.ejecutar(
                request.user,
                self._parse_pk_or_raise(pk),
            )
        except ContabilizarDocumentoManualError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(result, status=status.HTTP_200_OK)

    @action(
        methods=["post"],
        detail=True,
        url_path="revertir-contabilidad",
        permission_classes=[
            get_dynamic_permissions(["cxp.change_egresopago"], methods=["POST"])
        ],
    )
    def revertir_contabilidad(self, request, pk=None):
        try:
            result = RevertirContabilidadEgresoCxpManualService.ejecutar(
                request.user,
                self._parse_pk_or_raise(pk),
            )
        except ContabilizarDocumentoManualError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(result, status=status.HTTP_200_OK)

    @action(methods=["get"], detail=False, url_path="listado")
    def listado(self, request):
        try:
            if parse_bool_param(request.query_params, "excel", default=False):
                return ListadoComprobanteEgresoCxpExcelService.export_excel(request)
            return ListadoComprobanteEgresoCxpService.generar_pdf(request)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(methods=["get"], detail=False, url_path="siguiente-numero")
    def siguiente_numero(self, request):
        """
        Siguiente número sugerido (peek; no reserva consecutivo).
        """
        try:
            tipo = request.query_params.get("tipo_documento")
            bodega = request.query_params.get("bodega")
            if tipo in (None, "") or bodega in (None, ""):
                raise CxpError(
                    code="CXPEGR_006",
                    message="Parámetros requeridos: tipo_documento, bodega.",
                    solution="Envía tipo_documento y bodega en la query.",
                    field="bodega",
                )
            numero = ComprobanteEgresoCxpService.obtener_numero_sugerido(
                request.user,
                tipo_documento=str(tipo),
                bodega_id=int(bodega),
            )
            return Response(
                {"message": "Número sugerido", "data": {"numero": numero}},
                status=status.HTTP_200_OK,
            )
        except (TypeError, ValueError) as exc:
            raise CxpError(
                code="CXPEGR_006",
                message="El parámetro bodega debe ser numérico.",
                solution="Envía un id de bodega válido.",
                field="bodega",
            ) from exc
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)
