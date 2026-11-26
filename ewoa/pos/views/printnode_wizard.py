"""
Configuración PrintNode para el asistente de Impresiones.

La API key vive en ``PRINTNODE_API_KEY`` (.env). Se expone al front solo a
usuarios autenticados (mismo modelo que antes con clave en configuración general).
"""

from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.services.printnode_client import (
    list_printnode_printers,
    resolve_printnode_api_key,
)

logger = logging.getLogger(__name__)


class PrintNodeConfigView(APIView):
    """Estado + API key efectiva (env o legacy en configuración general)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        api_key = resolve_printnode_api_key()
        return Response(
            {
                "configured": bool(api_key),
                "api_key": api_key,
                "source": "env_or_config",
            },
            status=status.HTTP_200_OK,
        )


class PrintNodePrintersView(APIView):
    """Lista impresoras PrintNode usando la API key del servidor."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            printers = list_printnode_printers()
        except ValueError as exc:
            return Response(
                {
                    "message": str(exc),
                    "errors": [
                        {
                            "code": "PRINTNODE_CONFIG",
                            "message": str(exc),
                            "field": "printnode_api_key",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except RuntimeError as exc:
            logger.warning("PrintNode printers error: %s", exc)
            return Response(
                {
                    "message": str(exc),
                    "errors": [
                        {
                            "code": "PRINTNODE_HTTP",
                            "message": str(exc),
                            "field": "printnode",
                        }
                    ],
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response({"data": printers}, status=status.HTTP_200_OK)
