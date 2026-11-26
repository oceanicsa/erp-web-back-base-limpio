from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import ConsecutivoNotaCreditoCxp
from ewoa.cxp.serializers import ConsecutivoNotaCreditoCxpSerializer
from ewoa.cxp.services.consecutivo_nota_credito_cxp_service import (
    ConsecutivoNotaCreditoCxpService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class ConsecutivoNotaCreditoCxpViewSet(GenericViewSet):
    queryset = ConsecutivoNotaCreditoCxp.objects.select_related("bodega").all()
    serializer_class = ConsecutivoNotaCreditoCxpSerializer
    lookup_field = "pk"
    lookup_value_regex = "[0-9]+"

    def create(self, request):
        try:
            serializer = self.serializer_class(data=request.data)
            result = ConsecutivoNotaCreditoCxpService.create(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def update(self, request, pk=None):
        try:
            instance = ConsecutivoNotaCreditoCxp.objects.get(pk=pk)
            serializer = self.serializer_class(
                instance, data=request.data, partial=True
            )
            result = ConsecutivoNotaCreditoCxpService.update(request.user, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except ConsecutivoNotaCreditoCxp.DoesNotExist:
            err = CxpError(
                code="CXPCONNC_003",
                message="Consecutivo no existe.",
                solution="Verifique el consecutivo solicitado.",
                field="consecutivo_nota_credito",
                status_code=404,
            )
            return Response(err.detail, status=404)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def partial_update(self, request, pk=None):
        return self.update(request, pk=pk)

    def destroy(self, request, pk=None):
        try:
            result = ConsecutivoNotaCreditoCxpService.delete(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def list(self, request):
        try:
            result = ConsecutivoNotaCreditoCxpService.list_all(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            result = ConsecutivoNotaCreditoCxpService.get_by_id(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["cxp.delete_consecutivonotacreditocxp"], methods=["POST"]
            )
        ],
        url_path="delete-all",
    )
    def delete_all(self, request):
        try:
            result = ConsecutivoNotaCreditoCxpService.delete_all(request)
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)
