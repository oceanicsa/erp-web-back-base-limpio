"""Webhook público Wompi — confirma pago QR y envía el pedido al Touch."""

from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos_qr.errors.errores_qr_pago import QrPagoError, QrPagoFirmaInvalidaError
from ewoa.pos_qr.models.pasarela_wompi_config import PasarelaWompiConfig
from ewoa.pos_qr.models.pasarela_wompi_webhook_index import PasarelaWompiWebhookIndex
from ewoa.pos_qr.services.qr_pago_wompi_service import QrPagoWompiService
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa

logger = logging.getLogger(__name__)


class PasarelaWompiWebhookView(APIView):
    """POST /api/public/qr/wompi/webhook/<webhook_token>/"""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, webhook_token, *args, **kwargs):
        index = (
            PasarelaWompiWebhookIndex.objects.using("default")
            .filter(webhook_token=webhook_token)
            .select_related("empresa")
            .first()
        )
        if index is None:
            return Response({"message": "Webhook desconocido"}, status=404)

        bind_tenant_context_for_empresa(index.empresa)
        config = PasarelaWompiConfig.objects.filter(webhook_token=webhook_token).first()
        if config is None:
            return Response({"message": "Configuración no encontrada"}, status=404)

        event = request.data if isinstance(request.data, dict) else {}
        try:
            result = QrPagoWompiService.procesar_webhook(config, event)
        except QrPagoFirmaInvalidaError as exc:
            logger.warning(
                "[PasarelaWompi webhook] firma inválida empresa=%s",
                index.empresa_id,
            )
            return Response(exc.detail, status=exc.status_code)
        except QrPagoError as exc:
            # 4xx de negocio (validación): no reintentar a ciegas.
            # 5xx de config: sí reintentar.
            code = getattr(exc, "status_code", 400) or 400
            logger.warning(
                "[PasarelaWompi webhook] error empresa=%s status=%s: %s",
                index.empresa_id,
                code,
                exc.detail,
            )
            if code >= 500:
                return Response(
                    {"message": "Error temporal procesando webhook"},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            return Response(exc.detail, status=code)
        except Exception:
            logger.exception(
                "[PasarelaWompi webhook] inesperado empresa=%s", index.empresa_id
            )
            return Response(
                {"message": "Error interno"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(result)
