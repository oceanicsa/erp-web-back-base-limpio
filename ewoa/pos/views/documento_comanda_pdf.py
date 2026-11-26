from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
    DocumentoComandaValidacionError,
)
from ewoa.pos.services.documento_comanda_pdf_service import DocumentoComandaPdfService
from ewoa.utils.permissions import get_dynamic_permissions


class DocumentoComandaPdfView(APIView):
    """
    GET /api/pos/documento/{id}/comanda/pdf/

    Genera comanda POS en PDF (tirilla 80mm) para impresión manual.
    """

    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_documento"],
            methods=["GET"],
        )
    ]

    def get(self, request, pk, *args, **kwargs):
        try:
            mesa_nombre = request.query_params.get("mesa_nombre")
            if mesa_nombre is not None and not isinstance(mesa_nombre, str):
                mesa_nombre = str(mesa_nombre)

            return DocumentoComandaPdfService.generar_pdf(
                request.user,
                int(pk),
                mesa_nombre_override=mesa_nombre,
            )
        except (
            DocumentoComandaPermissionError,
            DocumentoComandaNotFoundError,
            DocumentoComandaValidacionError,
        ) as e:
            return Response(e.detail, status=e.status_code)
