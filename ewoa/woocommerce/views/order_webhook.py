"""Webhook entrante: pedido creado en WooCommerce."""

import json
import logging

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.woocommerce.models.sync_log import WooCommerceSyncEstado
from ewoa.woocommerce.order_trace import LOGGER, OrderWebhookTrace
from ewoa.woocommerce.services.order_webhook_service import OrderWebhookService

logger = LOGGER


@method_decorator(csrf_exempt, name="dispatch")
class WooCommerceOrderWebhookView(APIView):
    """
    POST /api/woocommerce/orders/webhook/?empresa={nit}

    WooCommerce envía el cuerpo firmado con X-WC-Webhook-Signature.
    """

    permission_classes = [AllowAny]
    # Sin parser DRF: validar HMAC sobre request.body crudo (Woo firma el payload exacto).
    parser_classes = []

    def _woo_headers(self, request) -> dict:
        keys = (
            "X-WC-Webhook-Signature",
            "X-WC-Webhook-Topic",
            "X-WC-Webhook-Resource",
            "X-WC-Webhook-ID",
            "X-WC-Webhook-Delivery-ID",
            "X-WC-Webhook-Source",
        )
        out = {}
        for key in keys:
            val = request.headers.get(key) or request.META.get(
                f"HTTP_{key.upper().replace('-', '_')}"
            )
            if val:
                out[key] = val
        return out

    def get(self, request):
        """Solo diagnóstico: el webhook real es POST desde WooCommerce."""
        empresa = request.query_params.get("empresa")
        logger.warning(
            "[WC_ORDER] GET rechazado en webhook (esperado POST desde Woo). empresa=%r path=%s",
            empresa,
            request.path,
        )
        return Response(
            {
                "ok": False,
                "message": "Este endpoint solo acepta POST desde WooCommerce (order.created).",
                "empresa": empresa,
            },
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def post(self, request):
        raw = request.body
        empresa = request.query_params.get("empresa")
        woo_headers = self._woo_headers(request)
        signature = woo_headers.get("X-WC-Webhook-Signature")

        trace = OrderWebhookTrace(empresa=empresa)
        trace.step(
            "POST webhook recibido",
            body_bytes=len(raw),
            topic=woo_headers.get("X-WC-Webhook-Topic"),
            delivery_id=woo_headers.get("X-WC-Webhook-Delivery-ID"),
            webhook_id=woo_headers.get("X-WC-Webhook-ID"),
        )

        # WooCommerce deliver_ping() envía "webhook_id=N" sin X-WC-Webhook-Signature.
        if not signature and raw.startswith(b"webhook_id="):
            trace.step(
                "Ping WooCommerce (conectividad)",
                body=raw.decode("utf-8", errors="replace"),
            )
            return Response({"ok": True, "ping": True}, status=status.HTTP_200_OK)

        if not signature:
            trace.warning("Falta encabezado X-WC-Webhook-Signature")
            OrderWebhookService.reject_invalid_signature(trace=trace)

        if not OrderWebhookService.validate_signature(raw, signature):
            trace.warning(
                "Firma HMAC no coincide",
                signature_len=len(signature),
                body_bytes=len(raw),
            )
            OrderWebhookService.reject_invalid_signature(trace=trace)

        trace.step("Firma HMAC válida")

        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            trace.warning("JSON inválido en webhook", error=str(exc))
            return Response(
                {"ok": False, "message": "Cuerpo JSON inválido"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Algunos flujos de Woo envían un objeto de error REST (p.ej. auto-draft),
        # firmado y con topic order.created, pero sin datos de pedido importables.
        if (
            isinstance(payload, dict)
            and payload.get("code")
            and payload.get("id") is None
        ):
            trace.warning(
                "Payload REST de Woo ignorado",
                rest_code=payload.get("code"),
                rest_message=payload.get("message"),
            )
            return Response(
                {
                    "ok": True,
                    "ignored": True,
                    "reason": "woo_rest_error_payload",
                    "rest_code": payload.get("code"),
                },
                status=status.HTTP_200_OK,
            )

        order_id = payload.get("id") if isinstance(payload, dict) else None
        trace.order_id = order_id
        line_count = (
            len(payload.get("line_items") or []) if isinstance(payload, dict) else 0
        )
        trace.step(
            "Payload parseado",
            order_id=order_id,
            order_number=payload.get("number") if isinstance(payload, dict) else None,
            line_items_count=line_count,
        )

        try:
            log = OrderWebhookService.procesar_pedido(
                payload,
                empresa=empresa,
                trace=trace,
                woo_headers=woo_headers,
            )
        except Exception as exc:
            detail = getattr(exc, "detail", {"message": str(exc)})
            trace.error("Procesamiento falló", exc_type=type(exc).__name__)
            logger.exception(
                "[WC_ORDER] Excepción procesando pedido empresa=%r order=%r",
                empresa,
                order_id,
            )
            return Response(
                {
                    "ok": False,
                    "detail": detail,
                    "trace": trace.as_list(),
                },
                status=getattr(exc, "status_code", status.HTTP_400_BAD_REQUEST),
            )

        trace.step(
            "Procesamiento finalizado",
            sync_log_id=log.id,
            estado=log.estado,
            documento_id=(log.respuesta or {}).get("documento_id"),
        )
        return Response(
            {
                "ok": log.estado == WooCommerceSyncEstado.COMPLETADO,
                "sync_log_id": log.id,
                "documento_id": (log.respuesta or {}).get("documento_id"),
                "trace": trace.as_list(),
            },
            status=status.HTTP_200_OK,
        )
