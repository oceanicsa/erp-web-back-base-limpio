"""
Espera bloqueante de callback DIAN sobre ``DocumentoElectronico``.
"""

import logging
import time
from typing import Any, Dict, Optional

from django.conf import settings

from ewoa.inventory.models.documentos import DocumentoElectronico, EstadoEnvioChoices

logger = logging.getLogger(__name__)


def _cufe_listo(cufe: Optional[str]) -> bool:
    return bool((cufe or "").strip())


class DianRespuestaEsperaService:
    """
    Polling hasta CUFE, ENVIADO o ERROR (mismo tenant que el request activo).
    """

    @staticmethod
    def _qs(documento_id: int, using_db: Optional[str]):
        qs = DocumentoElectronico.objects.filter(documento_id=documento_id).order_by(
            "-created_at", "-id"
        )
        if using_db:
            return qs.using(using_db)
        return qs

    @staticmethod
    def esperar_respuesta_dian(
        documento_id: int,
        using_db: Optional[str] = None,
        *,
        poll_timeout: Optional[int] = None,
        poll_interval: Optional[int] = None,
    ) -> Dict[str, Any]:
        timeout = poll_timeout or getattr(
            settings, "POS_PAGO_DIAN_POLL_TIMEOUT_SECONDS", 20
        )
        interval = poll_interval or getattr(
            settings, "POS_PAGO_DIAN_POLL_INTERVAL_SECONDS", 1
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            de = DianRespuestaEsperaService._qs(documento_id, using_db).first()
            if de:
                if de.estado_envio == EstadoEnvioChoices.ERROR:
                    return DianRespuestaEsperaService._resultado_desde_de(
                        de, exito=False
                    )
                if de.estado_envio == EstadoEnvioChoices.ENVIADO or _cufe_listo(
                    de.cufe
                ):
                    return DianRespuestaEsperaService._resultado_desde_de(
                        de, exito=True
                    )
            time.sleep(interval)

        de = DianRespuestaEsperaService._qs(documento_id, using_db).first()
        if de and _cufe_listo(de.cufe):
            return DianRespuestaEsperaService._resultado_desde_de(de, exito=True)
        return {
            "exito": False,
            "mensaje": f"Tiempo de espera agotado ({timeout}s) sin respuesta DIAN.",
            "estado_envio": de.estado_envio if de else None,
            "cufe": (de.cufe or "") if de else "",
            "response_mensaje": (de.response_mensaje or "") if de else "",
        }

    @staticmethod
    def _resultado_desde_de(de: DocumentoElectronico, *, exito: bool) -> Dict[str, Any]:
        tiene_cufe = _cufe_listo(de.cufe)
        ok = exito and (de.estado_envio == EstadoEnvioChoices.ENVIADO or tiene_cufe)
        return {
            "exito": ok,
            "estado_envio": de.estado_envio,
            "estado_envio_desc": "Enviado" if ok else "Error",
            "cufe": de.cufe or "",
            "response_mensaje": de.response_mensaje or "",
            "mensaje": (
                de.response_mensaje or "DIAN devolvió error en el envío."
                if not ok
                else ""
            ),
        }
