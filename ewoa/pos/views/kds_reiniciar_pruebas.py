from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
)
from ewoa.pos.services.kds_reiniciar_pruebas_services import KdsReiniciarPruebasService
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoComandaReiniciarKdsPruebasView(APIView):
    """
    POST /api/pos/documento/{id}/comanda/reiniciar-pruebas
    Solo para pruebas: todas las líneas KDS del documento vuelven a pendiente.
    """

    permission_classes = [
        get_dynamic_permissions(
            [
                "inventory.view_documento",
                "pos.change_poskdsiteminfo",
            ],
            methods=["POST"],
        )
    ]

    def post(self, request, pk, *args, **kwargs):
        try:
            result = KdsReiniciarPruebasService.reiniciar_documento(
                request.user, int(pk)
            )
            return Response(
                {
                    "message": "KDS del documento reiniciado a pendiente",
                    "data": result,
                },
                status=status.HTTP_200_OK,
            )
        except (DocumentoComandaPermissionError, DocumentoComandaNotFoundError) as e:
            return Response(e.detail, status=e.status_code)
