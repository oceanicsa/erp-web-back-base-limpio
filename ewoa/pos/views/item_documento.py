from rest_framework import status
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.inventory.errors.errores_documento import (
    DocumentoCreateError,
    DocumentoInvalidDataError,
)
from ewoa.inventory.errors.errores_documento_item import (
    DocumentoItemCreateError,
    DocumentoItemPermissionError,
    DocumentoItemRequiredFieldError,
)
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaDatoInvalidoError,
    PosSeccionMesaInactivaError,
    PosSeccionMesaNotFoundError,
)
from ewoa.pos.permissions import PosFacturacionWritePlanMixin
from ewoa.pos.services.item_documento_services import PosItemDocumentoService


class PosItemDocumentoViewSet(PosFacturacionWritePlanMixin, ViewSet):
    def create(self, request, *_args, **_kwargs):
        try:
            result = PosItemDocumentoService.create_item_documento(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            DocumentoItemPermissionError,
            DocumentoItemRequiredFieldError,
            DocumentoItemCreateError,
            DocumentoCreateError,
            DocumentoInvalidDataError,
            PosSeccionMesaDatoInvalidoError,
            PosSeccionMesaInactivaError,
            PosSeccionMesaNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, *_args, **_kwargs):
        try:
            result = PosItemDocumentoService.update_item_documento(
                request.user, pk, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoItemPermissionError,
            DocumentoItemRequiredFieldError,
            DocumentoItemCreateError,
            DocumentoInvalidDataError,
            PosSeccionMesaDatoInvalidoError,
            PosSeccionMesaInactivaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *_args, **_kwargs):
        try:
            result = PosItemDocumentoService.get_grupos_productos(request.user)
            return Response(result, status=status.HTTP_200_OK)
        except DocumentoItemPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None, *_args, **_kwargs):
        try:
            result = PosItemDocumentoService.delete_item_documento(
                request.user, pk, request.data.get("motivo")
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoItemPermissionError,
            DocumentoItemCreateError,
            DocumentoInvalidDataError,
            PosSeccionMesaDatoInvalidoError,
        ) as e:
            return Response(e.detail, status=e.status_code)
