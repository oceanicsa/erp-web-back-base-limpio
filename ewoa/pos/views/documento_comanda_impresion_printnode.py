from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
    DocumentoComandaPrintnodeError,
    DocumentoComandaValidacionError,
)
from ewoa.pos.services.documento_comanda_impresion_printnode_service import (
    DocumentoComandaImpresionPrintnodeService,
)
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoComandaImpresionPrintnodeView(APIView):
    """
    POST /api/pos/documento/{id}/comanda/imprimir-printnode/

    Agrupa ítems por sección KDS (vía grupo de producto) y envía un ticket ESC/POS
    por cada impresora PrintNode configurada en la sección.
    """

    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["POST"],
        )
    ]

    def post(self, request, pk, *args, **kwargs):
        try:
            mesa_nombre = request.data.get("mesa_nombre")
            if mesa_nombre is not None and not isinstance(mesa_nombre, str):
                mesa_nombre = str(mesa_nombre)

            data = DocumentoComandaImpresionPrintnodeService.ejecutar(
                request.user,
                int(pk),
                mesa_nombre_override=mesa_nombre,
            )
            return Response(
                {
                    "message": "Comandas enviadas a la impresora",
                    "data": data,
                },
                status=status.HTTP_200_OK,
            )
        except (
            DocumentoComandaPermissionError,
            DocumentoComandaNotFoundError,
            DocumentoComandaValidacionError,
            DocumentoComandaPrintnodeError,
        ) as e:
            return Response(e.detail, status=e.status_code)
