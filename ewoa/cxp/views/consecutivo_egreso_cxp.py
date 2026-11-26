from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import ConsecutivoEgresoCxp
from ewoa.cxp.serializers import ConsecutivoEgresoCxpSerializer
from ewoa.cxp.services.consecutivo_egreso_cxp_service import ConsecutivoEgresoCxpService
from ewoa.utils.permissions import get_dynamic_permissions


class ConsecutivoEgresoCxpViewSet(GenericViewSet):
    queryset = ConsecutivoEgresoCxp.objects.select_related("bodega").all()
    serializer_class = ConsecutivoEgresoCxpSerializer
    lookup_field = "pk"
    lookup_value_regex = "[0-9]+"

    def create(self, request):
        try:
            serializer = self.serializer_class(data=request.data)
            result = ConsecutivoEgresoCxpService.create(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def update(self, request, pk=None):
        try:
            instance = ConsecutivoEgresoCxp.objects.get(pk=pk)
            serializer = self.serializer_class(
                instance, data=request.data, partial=True
            )
            result = ConsecutivoEgresoCxpService.update(request.user, serializer)
            return Response(result, status=status.HTTP_200_OK)
        except ConsecutivoEgresoCxp.DoesNotExist:
            err = CxpError(
                code="CXPCONEG_003",
                message="Consecutivo no existe.",
                solution="Verifique el consecutivo solicitado.",
                field="consecutivo_egreso",
                status_code=404,
            )
            return Response(err.detail, status=404)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def partial_update(self, request, pk=None):
        return self.update(request, pk=pk)

    def destroy(self, request, pk=None):
        try:
            result = ConsecutivoEgresoCxpService.delete(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def list(self, request):
        try:
            result = ConsecutivoEgresoCxpService.list_all(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    def retrieve(self, request, pk=None):
        try:
            result = ConsecutivoEgresoCxpService.get_by_id(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["cxp.delete_consecutivoegresocxp"], methods=["POST"]
            )
        ],
        url_path="delete-all",
    )
    def delete_all(self, request):
        try:
            result = ConsecutivoEgresoCxpService.delete_all(request)
            return Response(result, status=status.HTTP_200_OK)
        except CxpError as exc:
            return Response(exc.detail, status=exc.status_code)
