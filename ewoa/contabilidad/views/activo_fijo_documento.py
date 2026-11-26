"""
API REST — líneas de activo fijo en Factura de Compra (HU-AF-03).

Base: ``/api/contabilidad/activo-fijo-documento/``
"""

from __future__ import annotations

from django.http import Http404
from rest_framework import status, viewsets
from rest_framework.exceptions import NotFound
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_activo_fijo_documento import (
    ActivoFijoDocumentoDatoRequeridoError,
    ActivoFijoDocumentoDatosInvalidosError,
    ActivoFijoDocumentoDescuentosExcluyentesError,
    ActivoFijoDocumentoDocumentoNoEditableError,
    ActivoFijoDocumentoNoEncontradoError,
    ActivoFijoDocumentoPermissionError,
    ActivoFijoDocumentoYaCompradoError,
    ActivoFijoInactivoOEliminadoError,
)
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.serializers.activo_fijo_documento import (
    ActivoFijoDocumentoSerializer,
    ActivoFijoDocumentoWriteSerializer,
)
from ewoa.contabilidad.services.activo_fijo_documento_service import (
    ActivoFijoDocumentoService,
)
from ewoa.core.utils.viewsets import CustomModelViewSet

_ERRORES = (
    ActivoFijoDocumentoPermissionError,
    ActivoFijoDocumentoDatoRequeridoError,
    ActivoFijoDocumentoDatosInvalidosError,
    ActivoFijoDocumentoDescuentosExcluyentesError,
    ActivoFijoDocumentoDocumentoNoEditableError,
    ActivoFijoDocumentoNoEncontradoError,
    ActivoFijoDocumentoYaCompradoError,
    ActivoFijoInactivoOEliminadoError,
)


class ActivoFijoDocumentoViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = ActivoFijoDocumentoSerializer
    queryset = ActivoFijoDocumento.objects.select_related(
        "activo_fijo", "bodega", "documento"
    ).all()
    permission_classes = [DjangoModelPermissions]
    service_class = ActivoFijoDocumentoService
    permission_error_class = ActivoFijoDocumentoPermissionError
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def list(self, request, *args, **kwargs):
        try:
            documento_raw = request.query_params.get("documento_id")
            documento_id = (
                int(documento_raw) if documento_raw not in (None, "") else None
            )
            resultado = ActivoFijoDocumentoService.listar(
                request.user, documento_id=documento_id
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        except (TypeError, ValueError):
            return Response(
                ActivoFijoDocumentoDatosInvalidosError(
                    "documento_id no es válido.",
                    field="documento_id",
                ).detail,
                status=status.HTTP_400_BAD_REQUEST,
            )

    def retrieve(self, request, *args, **kwargs):
        try:
            resultado = ActivoFijoDocumentoService.obtener(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except (
            ActivoFijoDocumentoNoEncontradoError,
            ActivoFijoDocumentoPermissionError,
        ) as error:
            return Response(error.detail, status=error.status_code)
        except (Http404, NotFound):
            return Response(
                ActivoFijoDocumentoNoEncontradoError().detail,
                status=status.HTTP_404_NOT_FOUND,
            )

    @staticmethod
    def _payload_escritura_desde_request(request) -> dict:
        """Extrae campos de escritura; incluye tarifa IVA por id (como el front)."""
        write = ActivoFijoDocumentoWriteSerializer(data=request.data)
        write.is_valid(raise_exception=False)
        if write.is_valid():
            return dict(write.validated_data)

        return {
            k: request.data.get(k)
            for k in (
                "documento_id",
                "activo_fijo_id",
                "bodega_id",
                "cantidad",
                "valor_unitario",
                "impuesto_iva_id",
                "impuesto_iva",
                "porcentaje_iva",
                "descuento_porcentaje",
                "descuento_valor",
            )
            if k in request.data
        }

    def create(self, request, *args, **kwargs):
        try:
            payload = self._payload_escritura_desde_request(request)
            resultado = ActivoFijoDocumentoService.adicionar(request.user, payload)
            return Response(resultado, status=status.HTTP_201_CREATED)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)

    def update(self, request, *args, **kwargs):
        try:
            payload = self._payload_escritura_desde_request(request)
            resultado = ActivoFijoDocumentoService.modificar(
                request.user, int(kwargs["pk"]), payload
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            resultado = ActivoFijoDocumentoService.eliminar(
                request.user, int(kwargs["pk"])
            )
            return Response(resultado, status=status.HTTP_200_OK)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
