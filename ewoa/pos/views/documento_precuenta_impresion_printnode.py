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
from ewoa.pos.services.documento_precuenta_impresion_printnode_service import (
    DocumentoPrecuentaImpresionPrintnodeService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoPrecuentaImpresionPrintnodeView(APIView):
    """
    POST /api/pos/documento/{id}/precuenta/imprimir-printnode/

    Envía la precuenta del documento a la impresora PrintNode de la bodega (ESC/POS).
    """

    permission_classes = [
        get_dynamic_permissions(
            ["inventory.change_documento"],
            methods=["POST"],
        )
    ]

    def post(self, request, pk, *args, **kwargs):
        try:
            data = DocumentoPrecuentaImpresionPrintnodeService.ejecutar(
                request.user,
                int(pk),
            )
            return Response(
                {
                    "message": "Precuenta enviada a PrintNode",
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
