"""API — contabilización automática (Utilidades Contabilidad)."""

from __future__ import annotations

from typing import Any

from rest_framework import status, viewsets
from rest_framework.response import Response

from ewoa.contabilidad.errors.errores_contabilizacion_automatica import (
    ContabilizacionAutomaticaDatoRequeridoError,
    ContabilizacionAutomaticaDatosInvalidosError,
    ContabilizacionAutomaticaExistenteError,
    ContabilizacionAutomaticaNoEncontradaError,
    ContabilizacionAutomaticaPermissionError,
)
from ewoa.contabilidad.models.contabilizacion_automatica import (
    ContabilizacionAutomatica,
)
from ewoa.contabilidad.serializers.contabilizacion_automatica import (
    ContabilizacionAutomaticaSerializer,
)
from ewoa.contabilidad.services.contabilizacion_automatica_service import (
    ContabilizacionAutomaticaService,
)
from ewoa.core.utils.viewsets import CustomModelViewSet

_ERRORES = (
    ContabilizacionAutomaticaPermissionError,
    ContabilizacionAutomaticaDatoRequeridoError,
    ContabilizacionAutomaticaDatosInvalidosError,
    ContabilizacionAutomaticaExistenteError,
    ContabilizacionAutomaticaNoEncontradaError,
)


def _parse_pk(pk_raw: Any) -> int | None:
    try:
        return int(pk_raw)
    except (TypeError, ValueError):
        return None


class ContabilizacionAutomaticaViewSet(CustomModelViewSet, viewsets.ModelViewSet):
    serializer_class = ContabilizacionAutomaticaSerializer
    service_class = ContabilizacionAutomaticaService
    permission_error_class = ContabilizacionAutomaticaPermissionError
    queryset = ContabilizacionAutomatica.objects.all()
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]
    search_fields = ["concepto", "observaciones"]

    def list(self, request, *args, **kwargs):
        try:
            data = ContabilizacionAutomaticaService.listar(request.user)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Contabilización automática", "data": data},
            status=status.HTTP_200_OK,
        )

    def retrieve(self, request, *args, **kwargs):
        pk = _parse_pk(kwargs.get("pk"))
        if pk is None:
            return Response(
                {"detail": "Identificador inválido."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            data = ContabilizacionAutomaticaService.obtener(request.user, pk)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Contabilización automática", "data": data},
            status=status.HTTP_200_OK,
        )

    def create(self, request, *args, **kwargs):
        try:
            registro = ContabilizacionAutomaticaService.adicionar(
                request.user, request.data
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Contabilización automática creada",
                "data": ContabilizacionAutomaticaSerializer(registro).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        pk = _parse_pk(kwargs.get("pk"))
        if pk is None:
            return Response(
                {"detail": "Identificador inválido."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            registro = ContabilizacionAutomaticaService.modificar(
                request.user, pk, request.data
            )
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {
                "message": "Contabilización automática actualizada",
                "data": ContabilizacionAutomaticaSerializer(registro).data,
            },
            status=status.HTTP_200_OK,
        )

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        pk = _parse_pk(kwargs.get("pk"))
        if pk is None:
            return Response(
                {"detail": "Identificador inválido."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            ContabilizacionAutomaticaService.eliminar(request.user, pk)
        except _ERRORES as error:
            return Response(error.detail, status=error.status_code)
        return Response(
            {"message": "Contabilización automática eliminada"},
            status=status.HTTP_200_OK,
        )
