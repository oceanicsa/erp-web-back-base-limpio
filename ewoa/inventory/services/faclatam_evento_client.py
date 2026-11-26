"""
Cliente HTTP síncrono para enviar eventos a la API Faclatam.
Usado para envío secuencial de eventos (no SQS).
"""

import logging
import time
from typing import Any, Dict, Optional

import requests
from django.conf import settings
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)


class FaclatamEventoError(Exception):
    """Error al enviar evento a Faclatam."""

    def __init__(self, message: str, response_data: Optional[Dict] = None):
        self.message = message
        self.response_data = response_data or {}
        super().__init__(message)


class FaclatamEventoClient:
    """
    Cliente para enviar eventos DIAN vía API Faclatam.
    Endpoints: send-event-data (con CUFE) o send-event (con XML base64).
    """

    def __init__(self):
        self.base_url = (getattr(settings, "FACLATAM_API_URL", "") or "").rstrip("/")
        self.api_key = getattr(settings, "FACLATAM_API_KEY", "") or ""
        self.base_path = (
            getattr(settings, "FACLATAM_API_BASE_PATH", "/api/ubl2.1") or "/api/ubl2.1"
        ).strip()
        if not self.base_path.startswith("/"):
            self.base_path = "/" + self.base_path
        self.timeout = int(getattr(settings, "FACLATAM_TIMEOUT_SECONDS", "60"))

    def _build_url(self, endpoint_suffix: str) -> str:
        path = f"{self.base_path.rstrip('/')}/{endpoint_suffix}"
        return f"{self.base_url}{path}"

    def _headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": "ERP-Faclatam-Evento/1.0",
        }

    def enviar_evento_con_cufe(
        self,
        event_id: int,
        cufe: str,
        type_rejection_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Envía evento usando CUFE (send-event-data).
        """
        if not self.base_url or not self.api_key:
            raise ValueError(
                "FACLATAM_API_URL y FACLATAM_API_KEY deben estar configurados"
            )

        payload = {
            "event_id": event_id,
            "document_reference": {"cufe": cufe},
        }
        if type_rejection_id is not None:
            payload["type_rejection_id"] = type_rejection_id

        url = self._build_url("send-event-data")
        logger.info(
            "Enviando evento con CUFE: event_id=%s documento_electr_id=%s",
            event_id,
            getattr(self, "_doc_elec_id", "?"),
        )

        start = time.time()
        try:
            response = requests.post(
                url,
                json=payload,
                headers=self._headers(),
                timeout=self.timeout,
            )
        except requests.exceptions.Timeout as e:
            elapsed = time.time() - start
            logger.warning(
                "Timeout enviando evento CUFE: event_id=%s elapsed=%.2fs",
                event_id,
                elapsed,
            )
            raise FaclatamEventoError(
                f"Timeout al conectar con Faclatam ({self.timeout}s)"
            )
        except requests.exceptions.RequestException as e:
            logger.warning(
                "Error HTTP enviando evento CUFE: event_id=%s error=%s",
                event_id,
                str(e),
            )
            raise FaclatamEventoError(f"Error de conexión: {str(e)}")

        elapsed = time.time() - start
        try:
            data = response.json()
        except ValueError:
            data = {}

        if not response.ok:
            msg = data.get(
                "message", data.get("error", response.text or response.reason)
            )
            logger.warning(
                "Faclatam rechazó evento: event_id=%s status=%s msg=%s elapsed=%.2fs",
                event_id,
                response.status_code,
                msg,
                elapsed,
            )
            raise FaclatamEventoError(
                msg or f"HTTP {response.status_code}", response_data=data
            )

        if data.get("success") is False:
            msg = data.get("message", data.get("error", "API devolvió success=false"))
            logger.warning("Faclatam success=false: event_id=%s msg=%s", event_id, msg)
            raise FaclatamEventoError(msg, response_data=data)

        logger.info(
            "Evento CUFE enviado OK: event_id=%s elapsed=%.2fs", event_id, elapsed
        )
        return data

    def enviar_evento_con_xml(
        self,
        event_id: int,
        base64_xml: str,
        nombre_archivo: str = "archivo.xml",
        sendmail: bool = True,
        type_rejection_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Envía evento usando XML en base64 (send-event).
        """
        if not self.base_url or not self.api_key:
            raise ValueError(
                "FACLATAM_API_URL y FACLATAM_API_KEY deben estar configurados"
            )

        payload = {
            "event_id": event_id,
            "base64_attacheddocument_name": nombre_archivo,
            "base64_attacheddocument": base64_xml,
            "sendmail": sendmail,
        }
        if type_rejection_id is not None:
            payload["type_rejection_id"] = type_rejection_id

        url = self._build_url("send-event")
        logger.info(
            "Enviando evento con XML: event_id=%s documento_electr_id=%s",
            event_id,
            getattr(self, "_doc_elec_id", "?"),
        )

        start = time.time()
        try:
            response = requests.post(
                url,
                json=payload,
                headers=self._headers(),
                timeout=self.timeout,
            )
        except requests.exceptions.Timeout:
            elapsed = time.time() - start
            logger.warning(
                "Timeout enviando evento XML: event_id=%s elapsed=%.2fs",
                event_id,
                elapsed,
            )
            raise FaclatamEventoError(
                f"Timeout al conectar con Faclatam ({self.timeout}s)"
            )
        except requests.exceptions.RequestException as e:
            logger.warning(
                "Error HTTP enviando evento XML: event_id=%s error=%s", event_id, str(e)
            )
            raise FaclatamEventoError(f"Error de conexión: {str(e)}")

        elapsed = time.time() - start
        try:
            data = response.json()
        except ValueError:
            data = {}

        if not response.ok:
            msg = data.get(
                "message", data.get("error", response.text or response.reason)
            )
            logger.warning(
                "Faclatam rechazó evento XML: event_id=%s status=%s msg=%s",
                event_id,
                response.status_code,
                msg,
            )
            raise FaclatamEventoError(
                msg or f"HTTP {response.status_code}", response_data=data
            )

        if data.get("success") is False:
            msg = data.get("message", data.get("error", "API devolvió success=false"))
            logger.warning(
                "Faclatam success=false (XML): event_id=%s msg=%s", event_id, msg
            )
            raise FaclatamEventoError(msg, response_data=data)

        logger.info(
            "Evento XML enviado OK: event_id=%s elapsed=%.2fs", event_id, elapsed
        )
        return data

    def consultar_eventos_cufe(self, cufe: str) -> Dict[str, Any]:
        """
        Consulta los eventos registrados en DIAN para un documento por CUFE.
        Endpoint: status/events-document/{cufe}

        Returns:
            Dict con 'events' (lista de eventos) o 'success': False, 'message': 'Sin eventos!' si no hay.
        """
        if not self.base_url or not self.api_key:
            raise ValueError(
                "FACLATAM_API_URL y FACLATAM_API_KEY deben estar configurados"
            )

        cufe = (cufe or "").strip()
        if not cufe:
            raise ValueError(_("CUFE es requerido"))

        url = f"{self._build_url('status/events-document')}/{cufe}"
        logger.info("Consultando eventos CUFE: %s...", cufe[:20])

        start = time.time()
        try:
            response = requests.post(
                url,
                json={},
                headers=self._headers(),
                timeout=self.timeout,
            )
        except requests.exceptions.Timeout:
            elapsed = time.time() - start
            logger.warning("Timeout consultando eventos CUFE elapsed=%.2fs", elapsed)
            raise FaclatamEventoError(
                f"Timeout al conectar con Faclatam ({self.timeout}s)"
            )
        except requests.exceptions.RequestException as e:
            logger.warning("Error HTTP consultando eventos CUFE: %s", str(e))
            raise FaclatamEventoError(f"Error de conexión: {str(e)}")

        elapsed = time.time() - start
        try:
            data = response.json()
        except ValueError:
            data = {}

        if not response.ok:
            msg = data.get(
                "message", data.get("error", response.text or response.reason)
            )
            logger.warning(
                "Faclatam rechazó consulta eventos: status=%s msg=%s elapsed=%.2fs",
                response.status_code,
                msg,
                elapsed,
            )
            raise FaclatamEventoError(
                msg or f"HTTP {response.status_code}", response_data=data
            )

        if data.get("success") is False:
            msg = data.get("message", "Sin eventos")
            logger.info("Faclatam sin eventos para CUFE: %s", msg)
            return {"success": False, "message": msg, "events": []}

        logger.info(
            "Eventos CUFE consultados OK: %d eventos elapsed=%.2fs",
            len(data.get("events", [])),
            elapsed,
        )
        return data
