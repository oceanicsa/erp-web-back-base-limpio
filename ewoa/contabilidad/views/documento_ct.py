"""API — documentos contables."""

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtAnuladoError,
    DocumentoCtCerradoError,
    DocumentoCtDatoRequeridoError,
    DocumentoCtDatosInvalidosError,
    DocumentoCtDescuadradoError,
    DocumentoCtEnEdicionError,
    DocumentoCtExistenteError,
    DocumentoCtNoEncontradoError,
    DocumentoCtPermissionError,
    DocumentoCtSinItemsError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.serializers.documento_ct import (
    DocumentoCtCreateSerializer,
    DocumentoCtSerializer,
    DocumentoCtUpdateSerializer,
)
from ewoa.contabilidad.services.documento_ct_impresion_service import (
    DocumentoCtImpresionService,
)
from ewoa.contabilidad.services.documento_ct_listado_service import (
    DocumentoCtListadoService,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.users.models import LogEstadisticaFuncionalidad
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoCtViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = DocumentoCtSerializer
    queryset = DocumentoCt.objects.select_related(
        "tipo_comprobante",
        "tercero",
        "usuario",
    ).all()
    permission_classes = [DjangoModelPermissions]
    pagination_class = CustomPageNumberPagination
    service_class = DocumentoCtService
    permission_error_class = DocumentoCtPermissionError

    def list(self, request, *args, **kwargs):
        LogEstadisticaFuncionalidad.sumar_contador(request)
        try:
            queryset = DocumentoCtService.consultar(
                user=request.user,
                query_params=request.query_params,
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtDatoRequeridoError,
            DocumentoCtDatosInvalidosError,
            TipoComprobanteNoEncontradoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            paginated = self.get_paginated_response(serializer.data)
            paginated.data["message"] = "Documentos Contables"
            if "data" not in paginated.data:
                paginated.data["data"] = paginated.data.pop("results", serializer.data)
            return paginated

        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Documentos Contables",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def get_queryset(self):
        queryset = DocumentoCt.objects.select_related(
            "tipo_comprobante",
            "tercero",
            "usuario",
        )
        request = getattr(self, "request", None)
        if request is not None and request.query_params.get("ordering"):
            return queryset
        return queryset.order_by("-anio", "-mes", "-dia", "-id")

    def create(self, request, *args, **kwargs):
        input_serializer = DocumentoCtCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            documento = DocumentoCtService.adicionar(
                user=request.user,
                payload=input_serializer.validated_data,
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtDatoRequeridoError,
            DocumentoCtDatosInvalidosError,
            DocumentoCtExistenteError,
            TipoComprobanteNoEncontradoError,
            TipoComprobanteInactivoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
            ContabilidadError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        documento = (
            DocumentoCt.objects.select_related(
                "tipo_comprobante",
                "tercero",
                "usuario",
            )
            .filter(pk=documento.pk)
            .first()
        )
        output_serializer = DocumentoCtSerializer(documento)
        return Response(
            {
                "message": "Documento creado exitosamente",
                "data": output_serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        input_serializer = DocumentoCtUpdateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            documento = DocumentoCtService.modificar(
                user=request.user,
                documento_id=int(kwargs["pk"]),
                payload=input_serializer.validated_data,
                actualizar_tercero="tercero" in request.data,
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtDatoRequeridoError,
            DocumentoCtDatosInvalidosError,
            DocumentoCtExistenteError,
            DocumentoCtNoEncontradoError,
            DocumentoCtAnuladoError,
            DocumentoCtCerradoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
            ContabilidadError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        documento = (
            DocumentoCt.objects.select_related(
                "tipo_comprobante",
                "tercero",
                "usuario",
            )
            .filter(pk=documento.pk)
            .first()
        )
        output_serializer = DocumentoCtSerializer(documento)
        return Response(
            {
                "message": "Documento modificado exitosamente",
                "data": output_serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        try:
            documento = (
                DocumentoCt.objects.select_related(
                    "tipo_comprobante",
                    "tercero",
                    "usuario",
                )
                .filter(pk=kwargs["pk"])
                .first()
            )
            if documento is None:
                raise DocumentoCt.DoesNotExist
        except (NotFound, Http404, DocumentoCt.DoesNotExist):
            error = DocumentoCtNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = DocumentoCtSerializer(documento).data
        try:
            DocumentoCtService.eliminar(user=request.user, documento=documento)
        except (
            DocumentoCtPermissionError,
            DocumentoCtNoEncontradoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Documento eliminado exitosamente",
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            documento = DocumentoCtService.obtener(
                user=request.user,
                documento_id=int(kwargs["pk"]),
            )
        except DocumentoCtPermissionError as error:
            return Response(error.detail, status=error.status_code)
        except DocumentoCtNoEncontradoError as error:
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(documento)
        return Response(
            {
                "message": "Documento contable",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def _serializar_documento(self, documento: DocumentoCt) -> dict:
        documento = (
            DocumentoCt.objects.select_related(
                "tipo_comprobante",
                "tercero",
                "usuario",
            )
            .filter(pk=documento.pk)
            .first()
        )
        return DocumentoCtSerializer(documento).data

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.change_documentoct"], methods=["POST"]
            )
        ],
    )
    def anular(self, request, pk=None):
        try:
            documento = DocumentoCtService.anular(request.user, int(pk))
        except (
            DocumentoCtPermissionError,
            DocumentoCtNoEncontradoError,
            DocumentoCtAnuladoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Documento anulado exitosamente",
                "data": self._serializar_documento(documento),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="siguiente-numero",
        permission_classes=[
            get_dynamic_permissions(["contabilidad.add_documentoct"], methods=["GET"])
        ],
    )
    def siguiente_numero(self, request):
        """Siguiente número sugerido (peek; no reserva consecutivo)."""
        try:
            tipo = request.query_params.get("tipo_comprobante")
            bodega = request.query_params.get("bodega")
            if tipo in (None, "") or bodega in (None, ""):
                raise DocumentoCtDatoRequeridoError(field="bodega")
            numero = DocumentoCtService.obtener_numero_sugerido(
                request.user,
                tipo_comprobante_id=tipo,
                bodega_id=bodega,
            )
            return Response(
                {"message": "Número sugerido", "data": {"numero": numero}},
                status=status.HTTP_200_OK,
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtDatoRequeridoError,
            DocumentoCtDatosInvalidosError,
            TipoComprobanteNoEncontradoError,
            TipoComprobanteInactivoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.change_documentoct"], methods=["POST"]
            )
        ],
        url_path="cerrar_edicion",
    )
    def cerrar_edicion(self, request, pk=None):
        try:
            documento = DocumentoCtService.cerrar_edicion(request.user, int(pk))
        except (
            DocumentoCtPermissionError,
            DocumentoCtNoEncontradoError,
            DocumentoCtAnuladoError,
            DocumentoCtCerradoError,
            DocumentoCtSinItemsError,
            DocumentoCtDescuadradoError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Edición del documento cerrada exitosamente",
                "data": self._serializar_documento(documento),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.change_documentoct"], methods=["POST"]
            )
        ],
        url_path="abrir_edicion",
    )
    def abrir_edicion(self, request, pk=None):
        try:
            documento = DocumentoCtService.abrir_edicion(request.user, int(pk))
        except (
            DocumentoCtPermissionError,
            DocumentoCtNoEncontradoError,
            DocumentoCtAnuladoError,
            DocumentoCtEnEdicionError,
            PeriodoNotFoundError,
            PeriodoClosedError,
        ) as error:
            return Response(error.detail, status=error.status_code)

        return Response(
            {
                "message": "Edición del documento abierta exitosamente",
                "data": self._serializar_documento(documento),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["contabilidad.view_documentoct"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            DocumentoCt,
            order_by="prefijo,numero_documento",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["contabilidad.view_documentoct"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        try:
            return DocumentoCtListadoService.generar_pdf(request)
        except (
            DocumentoCtPermissionError,
            DocumentoCtDatoRequeridoError,
            DocumentoCtDatosInvalidosError,
            TipoComprobanteNoEncontradoError,
        ) as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=True,
        methods=["get"],
        url_path="imprimir",
        permission_classes=[
            get_dynamic_permissions(["contabilidad.view_documentoct"], methods=["GET"])
        ],
    )
    def imprimir_documento(self, request, pk=None):
        try:
            return DocumentoCtImpresionService.imprimir_documento(
                request.user, request, int(pk)
            )
        except (
            DocumentoCtPermissionError,
            DocumentoCtNoEncontradoError,
        ) as error:
            return Response(error.detail, status=error.status_code)
