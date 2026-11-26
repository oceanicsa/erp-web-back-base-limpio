from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
    DocumentoComandaPrintnodeError,
    DocumentoComandaValidacionError,
)
from ewoa.pos.services.documento_factura_impresion_printnode_service import (
    DocumentoFacturaImpresionPrintnodeService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoFacturaImpresionPrintnodeView(APIView):
    """
    POST /api/pos/documento/{id}/imprimir-printnode/

    Envía factura tirilla ESC/POS a impresión directa (mismo flujo que pagar).
    """

    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["POST"],
        )
    ]

    def post(self, request, pk, *args, **kwargs):
        try:
            data = DocumentoFacturaImpresionPrintnodeService.ejecutar(
                request.user,
                int(pk),
            )
            return Response(
                {
                    "message": "Factura enviada a la impresora",
                    "data": data,
                },
                status=status.HTTP_200_OK,
            )
        except (
            DocumentoPermissionError,
            DocumentoComandaPermissionError,
            DocumentoComandaNotFoundError,
            DocumentoComandaValidacionError,
            DocumentoComandaPrintnodeError,
        ) as e:
            return Response(e.detail, status=e.status_code)
