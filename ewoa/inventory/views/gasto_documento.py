"""Views — líneas de gasto en Factura de Compra (HU-02)."""

from rest_framework import status, viewsets
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.inventory.errors.errores_gasto_documento import GastoDocumentoError
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.serializers.gasto_documento import GastoDocumentoSerializer
from ewoa.inventory.services.gasto_documento_services import GastoDocumentoService


class GastoDocumentoViewSet(viewsets.ViewSet):
    """
    CRUD de líneas de gasto en FC.

    ``GET /?documento_id=`` — listar por documento
    """

    permission_classes = [DjangoModelPermissions]
    queryset = GastoDocumento.objects.all()
    serializer_class = GastoDocumentoSerializer

    def list(self, request):
        try:
            documento_id = request.query_params.get("documento_id")
            doc_id = int(documento_id) if documento_id not in (None, "") else None
            result = GastoDocumentoService.listar(request.user, doc_id)
            return Response(result, status=status.HTTP_200_OK)
        except GastoDocumentoError as e:
            return Response(e.detail, status=e.status_code)
        except (TypeError, ValueError):
            return Response(
                {
                    "message": "documento_id inválido",
                    "errors": [
                        {
                            "code": "GASDOC_004",
                            "message": "documento_id inválido",
                            "solution": "Envíe un número entero.",
                            "field": "documento_id",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    def retrieve(self, request, pk=None):
        try:
            return Response(
                GastoDocumentoService.obtener(request.user, int(pk)),
                status=status.HTTP_200_OK,
            )
        except GastoDocumentoError as e:
            return Response(e.detail, status=e.status_code)

    def create(self, request):
        try:
            result = GastoDocumentoService.adicionar(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except GastoDocumentoError as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None):
        try:
            result = GastoDocumentoService.modificar(
                request.user, int(pk), request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except GastoDocumentoError as e:
            return Response(e.detail, status=e.status_code)

    def partial_update(self, request, pk=None):
        return self.update(request, pk=pk)

    def destroy(self, request, pk=None):
        try:
            result = GastoDocumentoService.eliminar(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except GastoDocumentoError as e:
            return Response(e.detail, status=e.status_code)
