from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
    DocumentoComandaValidacionError,
)
from ewoa.pos.services.documento_comanda_services import DocumentoComandaService
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoComandaView(APIView):
    """
    POST /api/pos/documento/{id}/comanda
    Registra en KDS los DocumentoItem aún sin PosKdsItemInfo y asegura DocumentoKds.
    """

    permission_classes = [
        get_dynamic_permissions(
            [
                "inventory.view_documento",
                "pos.add_poskdsiteminfo",
            ],
            methods=["POST"],
        )
    ]

    def post(self, request, pk, *args, **kwargs):
        try:
            result = DocumentoComandaService.ejecutar_comanda(
                request.user, int(pk), request.data
            )
            return Response(
                {
                    "message": "Productos comandados exitosamente",
                    "data": result,
                },
                status=status.HTTP_200_OK,
            )
        except (
            DocumentoComandaPermissionError,
            DocumentoComandaNotFoundError,
            DocumentoComandaValidacionError,
        ) as e:
            return Response(e.detail, status=e.status_code)
