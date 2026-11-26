"""
API — método IA y cola por revisar.
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadMetodoIaDatosInvalidosError,
    ContabilidadMetodoIaPermissionError,
)
from ewoa.contabilidad.services.contabilidad_ia_por_revisar_service import (
    ContabilidadIaPorRevisarService,
)
from ewoa.contabilidad.services.contabilidad_ia_probar_service import (
    ContabilidadIaProbarService,
)
from ewoa.contabilidad.services.contabilidad_metodo_ia_service import (
    ContabilidadMetodoIaService,
)

_ERRORES = (
    ContabilidadMetodoIaPermissionError,
    ContabilidadMetodoIaDatosInvalidosError,
    ContabilidadError,
)


class ContabilidadMetodoIaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            data = ContabilidadMetodoIaService.obtener(request.user)
        except _ERRORES as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(data, status=status.HTTP_200_OK)

    def put(self, request):
        try:
            data = ContabilidadMetodoIaService.guardar(
                request.user,
                request.data or {},
            )
        except _ERRORES as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(data, status=status.HTTP_200_OK)


class ContabilidadMetodoIaProbarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            data = ContabilidadIaProbarService.probar(request.user)
        except _ERRORES as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(data, status=status.HTTP_200_OK)


class ContabilidadIaPorRevisarView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            data = ContabilidadIaPorRevisarService.listar(request.user)
        except _ERRORES as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(data, status=status.HTTP_200_OK)
