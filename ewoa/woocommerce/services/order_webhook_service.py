"""Procesamiento de pedidos entrantes desde WooCommerce."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any, Dict, List, Optional

from rest_framework.exceptions import APIException

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.woocommerce.constants import WC_SIGNATURE_SECRET
from ewoa.woocommerce.errors import WooCommerceError
from ewoa.woocommerce.models.sync_log import (
    WooCommerceSyncEstado,
    WooCommerceSyncLog,
    WooCommerceSyncOperacion,
)
from ewoa.woocommerce.order_trace import OrderWebhookTrace
from ewoa.woocommerce.services.connection_service import ConnectionService
from ewoa.woocommerce.services.order_import_service import OrderImportService
from ewoa.woocommerce.services.wc_config_service import WooCommerceConfigService
from ewoa.woocommerce.utils.sync_error_messages import (
    humanize_api_exception_detail,
    humanize_sync_error,
)


class OrderWebhookService:
    """Valida firma HMAC e importa el pedido como documento de inventario."""

    @classmethod
    def _signature_matches(
        cls, raw_body: bytes, signature_header: str, secret: str
    ) -> bool:
        if not secret:
            return False
        digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
        expected = base64.b64encode(digest).decode("utf-8")
        return hmac.compare_digest(expected, signature_header)

    @classmethod
    def validate_signature(
        cls, raw_body: bytes, signature_header: Optional[str]
    ) -> bool:
        if not signature_header:
            return False
        signature_header = signature_header.strip()

        secrets: List[str] = []
        primary = WooCommerceConfigService.signature_secret()
        if primary:
            secrets.append(primary)
        legacy = (ConfiguracionGeneral.get_text(WC_SIGNATURE_SECRET) or "").strip()
        if legacy and legacy not in secrets:
            secrets.append(legacy)

        return any(
            cls._signature_matches(raw_body, signature_header, secret)
            for secret in secrets
        )

    @classmethod
    def procesar_pedido(
        cls,
        payload: Dict[str, Any],
        *,
        empresa: Optional[str] = None,
        usuario_username: Optional[str] = None,
        trace: Optional[OrderWebhookTrace] = None,
        woo_headers: Optional[Dict[str, Any]] = None,
    ) -> WooCommerceSyncLog:
        order_id = payload.get("id")
        trace = trace or OrderWebhookTrace(order_id=order_id, empresa=empresa)
        trace.order_id = order_id

        parametros: Dict[str, Any] = {
            "empresa": empresa,
            "order_id": order_id,
            "woo_headers": woo_headers or {},
        }
        parametros = trace.merge_into(parametros)

        log = WooCommerceSyncLog.objects.create(
            operacion=WooCommerceSyncOperacion.PEDIDO_WEBHOOK,
            estado=WooCommerceSyncEstado.PROCESANDO,
            parametros=parametros,
            respuesta={},
            usuario_username=usuario_username,
        )

        inicio = time.monotonic()

        try:
            trace.step("Validando conexión (sync_transacciones)")
            conn = ConnectionService.ensure_can_sync(transacciones=True)
            trace.step(
                "Conexión operativa",
                store_url=conn.store_url,
                pedido_tipo_documento_id=conn.pedido_tipo_documento_id,
                pedido_bodega_id=conn.pedido_bodega_id,
            )

            resultado = OrderImportService.importar_pedido(payload, conn, trace=trace)
            log.estado = WooCommerceSyncEstado.COMPLETADO
            log.respuesta = trace.merge_into(resultado)
            trace.step("Importación OK", documento_id=resultado.get("documento_id"))
        except APIException as exc:
            log.estado = WooCommerceSyncEstado.ERROR
            detalle = getattr(exc, "detail", str(exc))
            log.error_mensaje = humanize_api_exception_detail(detalle)
            if isinstance(detalle, dict):
                log.respuesta = trace.merge_into(detalle)
            else:
                log.respuesta = trace.merge_into({"message": log.error_mensaje})
            trace.error("APIException", detail=log.error_mensaje)
            raise
        except Exception as exc:
            log.estado = WooCommerceSyncEstado.ERROR
            log.error_mensaje = humanize_sync_error(exc)
            log.respuesta = trace.merge_into({"message": log.error_mensaje})
            trace.error("Excepción inesperada", error=log.error_mensaje)
            raise WooCommerceError(
                detail={
                    "message": log.error_mensaje,
                    "errors": [{"code": "WC_ORD_099", "detail": log.error_mensaje}],
                }
            ) from exc
        finally:
            log.duracion_ms = int((time.monotonic() - inicio) * 1000)
            log.parametros = trace.merge_into(log.parametros or {})
            log.save(
                update_fields=[
                    "estado",
                    "parametros",
                    "respuesta",
                    "error_mensaje",
                    "duracion_ms",
                    "updated_at",
                ]
            )

        return log

    @classmethod
    def reject_invalid_signature(
        cls, *, trace: Optional[OrderWebhookTrace] = None
    ) -> None:
        if trace:
            trace.error("Rechazado por firma inválida")
        raise WooCommerceError(
            detail={
                "message": "Firma de webhook WooCommerce inválida",
                "errors": [
                    {
                        "code": "WC_WH_001",
                        "message": "El encabezado X-WC-Webhook-Signature no coincide.",
                        "field": "signature",
                    }
                ],
                "trace": trace.as_list() if trace else [],
            }
        )
