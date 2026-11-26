"""Creación y cierre de registros ``WooCommerceSyncLog``."""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Dict, Generator, Optional

from ewoa.woocommerce.models.sync_log import (
    WooCommerceSyncEstado,
    WooCommerceSyncLog,
    WooCommerceSyncOperacion,
)
from ewoa.woocommerce.utils.sync_error_messages import humanize_sync_error


class SyncLogService:
    @staticmethod
    @contextmanager
    def track(
        operacion: WooCommerceSyncOperacion,
        parametros: Optional[Dict[str, Any]] = None,
        usuario_username: Optional[str] = None,
    ) -> Generator[WooCommerceSyncLog, None, None]:
        log = WooCommerceSyncLog.objects.create(
            operacion=operacion,
            estado=WooCommerceSyncEstado.PROCESANDO,
            parametros=parametros or {},
            usuario_username=usuario_username,
        )
        started = time.perf_counter()
        try:
            yield log
            log.estado = WooCommerceSyncEstado.COMPLETADO
        except Exception as exc:
            log.estado = WooCommerceSyncEstado.ERROR
            log.error_mensaje = humanize_sync_error(exc)
            raise
        finally:
            log.duracion_ms = int((time.perf_counter() - started) * 1000)
            log.save(
                update_fields=[
                    "estado",
                    "respuesta",
                    "error_mensaje",
                    "duracion_ms",
                    "updated_at",
                ]
            )
