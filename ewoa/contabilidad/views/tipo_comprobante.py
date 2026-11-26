"""API — tipos de documento contabilidad."""

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteDatoRequeridoError,
    TipoComprobanteDatosInvalidosError,
    TipoComprobanteEnUsoError,
    TipoComprobanteExistenteError,
    TipoComprobanteNoEncontradoError,
    TipoComprobantePermissionError,
)
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.serializers.tipo_comprobante import (
    TipoComprobanteCreateSerializer,
    TipoComprobanteSerializer,
    TipoComprobanteUpdateSerializer,
)
from ewoa.contabilidad.services.tipo_comprobante_service import TipoComprobanteService
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.utils.permissions import get_dynamic_permissions


class TipoComprobanteViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = TipoComprobanteSerializer
    queryset = TipoComprobante.objects.all()
    service_class = TipoComprobanteService
    permission_error_class = TipoComprobantePermissionError
    search_fields = ["codigo", "descripcion"]

    def get_queryset(self):
        queryset = TipoComprobante.objects.select_related("tipo_de_documento")
        request = getattr(self, "request", None)
        if request is not None:
            tipo_documento = request.query_params.get("tipo_de_documento")
            if tipo_documento not in (None, ""):
                try:
                    queryset = queryset.filter(tipo_de_documento_id=int(tipo_documento))
                except (TypeError, ValueError):
                    queryset = queryset.none()
            flag_cxc = request.query_params.get("cxc_recibo_de_caja")
            if flag_cxc not in (None, ""):
                queryset = queryset.filter(
                    cxc_recibo_de_caja=str(flag_cxc).lower() in ("1", "true", "yes")
                )
            flag_cxp = request.query_params.get("cxp_comprobante_de_egreso")
            if flag_cxp not in (None, ""):
                queryset = queryset.filter(
                    cxp_comprobante_de_egreso=str(flag_cxp).lower()
                    in ("1", "true", "yes")
                )
            flag_pos_ing = request.query_params.get("pos_recibo_ingreso")
            if flag_pos_ing not in (None, ""):
                queryset = queryset.filter(
                    pos_recibo_ingreso=str(flag_pos_ing).lower()
                    in ("1", "true", "yes")
                )
            flag_pos_egr = request.query_params.get("pos_recibo_egreso")
            if flag_pos_egr not in (None, ""):
                queryset = queryset.filter(
                    pos_recibo_egreso=str(flag_pos_egr).lower()
                    in ("1", "true", "yes")
                )
            if request.query_params.get("ordering"):
                return queryset
        return queryset.order_by("codigo")

    def list(self, request, *args, **kwargs):
        try:
            TipoComprobanteService.validar_permiso_ver(user=request.user)
        except TipoComprobantePermissionError as error:
            return Response(error.detail, status=error.status_code)

        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        return Response(
            {
                "message": "Tipos de documento contabilidad",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        try:
            TipoComprobanteService.validar_permiso_ver(user=request.user)
        except TipoComprobantePermissionError as error:
            return Response(error.detail, status=error.status_code)

        try:
            tipo = self.get_object()
        except (NotFound, Http404):
            error = TipoComprobanteNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        serializer = self.get_serializer(tipo)
        return Response(
            {
                "message": "Tipo de documento contabilidad",
                "data": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        input_serializer = TipoComprobanteCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            tipo = TipoComprobanteService.adicionar(
                user=request.user,
                payload=input_serializer.validated_data,
            )
        except (
            TipoComprobantePermissionError,
            TipoComprobanteDatoRequeridoError,
            TipoComprobanteExistenteError,
            TipoComprobanteDatosInvalidosError,
        ) as e:
            return Response(e.detail, status=e.status_code)

        response_serializer = TipoComprobanteSerializer(tipo)
        return Response(
            {
                "message": "Tipo de documento contabilidad registrado exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        try:
            tipo = self.get_object()
        except (NotFound, Http404):
            error = TipoComprobanteNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        input_serializer = TipoComprobanteUpdateSerializer(
            data=request.data,
            partial=partial,
        )
        input_serializer.is_valid(raise_exception=True)
        try:
            tipo = TipoComprobanteService.modificar(
                user=request.user,
                tipo=tipo,
                payload=input_serializer.validated_data,
                partial=partial,
            )
        except (
            TipoComprobantePermissionError,
            TipoComprobanteDatoRequeridoError,
            TipoComprobanteExistenteError,
            TipoComprobanteDatosInvalidosError,
        ) as e:
            return Response(e.detail, status=e.status_code)

        response_serializer = TipoComprobanteSerializer(tipo)
        return Response(
            {
                "message": "Tipo de documento contabilidad actualizado exitosamente",
                "data": response_serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            tipo = self.get_object()
        except (NotFound, Http404):
            error = TipoComprobanteNoEncontradoError()
            return Response(error.detail, status=error.status_code)

        datos_respuesta = self.get_serializer(tipo).data
        try:
            TipoComprobanteService.eliminar(user=request.user, tipo=tipo)
        except (TipoComprobantePermissionError, TipoComprobanteEnUsoError) as e:
            return Response(e.detail, status=e.status_code)

        return Response(
            {
                "message": "Tipo de documento contabilidad eliminado exitosamente",
                "data": datos_respuesta,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="clases-documento",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_tipocomprobante"], methods=["GET"]
            )
        ],
    )
    def clases_documento(self, request):
        data = sorted(
            [
                {"value": choice.value, "text": str(choice.label)}
                for choice in ClaseDocumentoComprobanteChoices
                if choice != ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS
            ],
            key=lambda item: str(item["text"]).lower(),
        )
        return Response(
            {
                "message": "Clases de documento contabilidad",
                "data": data,
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="top-usados-submenu",
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_tipocomprobante"], methods=["GET"]
            )
        ],
    )
    def top_usados_submenu(self, request):
        """
        GET /api/contabilidad/tipos-comprobantes/top-usados-submenu/

        Top 3 (o ``?limite=N``) tipos de comprobante más usados por el usuario
        para el submenú Contabilidad → Transacciones.
        """
        try:
            limite = request.query_params.get("limite")
            result = TipoComprobanteService.obtener_top_usados_submenu(
                request.user,
                limite=limite,
            )
            return Response(result, status=status.HTTP_200_OK)
        except TipoComprobantePermissionError as error:
            return Response(error.detail, status=error.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_tipocomprobante"], methods=["GET"]
            )
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request,
            TipoComprobante,
            order_by="codigo",
            tipo_export="excel",
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(
                ["contabilidad.view_tipocomprobante"], methods=["GET"]
            )
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(
            request,
            TipoComprobante,
            order_by="codigo",
            tipo_export="pdf",
        )


TipoComprobanteViewSet.delete_all.url_path = "delete-all"
