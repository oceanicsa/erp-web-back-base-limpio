"""Trazas de depuración para webhooks de pedidos WooCommerce → ERP."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

LOGGER = logging.getLogger("ewoa.woocommerce.order_webhook")


class OrderWebhookTrace:
    """Pasos acumulados para logs de consola y campo ``parametros`` del sync log."""

    def __init__(self, *, order_id: Any = None, empresa: Optional[str] = None) -> None:
        self.order_id = order_id
        self.empresa = empresa
        self._steps: List[Dict[str, Any]] = []

    def step(self, message: str, level: int = logging.INFO, **data: Any) -> None:
        entry: Dict[str, Any] = {"message": message}
        if data:
            entry.update(data)
        self._steps.append(entry)
        extra = " | ".join(f"{k}={v!r}" for k, v in data.items()) if data else ""
        prefix = f"[WC_ORDER empresa={self.empresa!r} order={self.order_id!r}]"
        if extra:
            LOGGER.log(level, "%s %s — %s", prefix, message, extra)
        else:
            LOGGER.log(level, "%s %s", prefix, message)

    def warning(self, message: str, **data: Any) -> None:
        self.step(message, level=logging.WARNING, **data)

    def error(self, message: str, **data: Any) -> None:
        self.step(message, level=logging.ERROR, **data)

    def as_list(self) -> List[Dict[str, Any]]:
        return list(self._steps)

    def merge_into(self, target: Dict[str, Any]) -> Dict[str, Any]:
        target = dict(target or {})
        target["trace"] = self.as_list()
        return target
