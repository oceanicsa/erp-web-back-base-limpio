"""
Cliente HTTP para el microservicio RPA — Consultas DIAN.

Patrón: mismo que RPAHabilitacionService (ewoa/core/services/rpa_resolucion_service.py).
Cada método construye el payload exacto que espera el RPA y normaliza la respuesta.

Respuestas RPA exitosas:
    { "automation": { "success": true, "data": { ... } } }

Errores RPA conocidos:
    HTTP 401 / message "Credenciales incorrectas"
    HTTP 422 / automation.success=false
    Connection / Timeout
"""

from __future__ import annotations

import logging

import requests
from django.conf import settings

from ewoa.contabilidad.constants.consultas_dian import (
    ENDPOINTS_RESPUESTA_JSON,
    RPA_PATH_FORMULARIOS,
    RPA_PATH_OBLIGACIONES,
    RPA_PATH_RECIBOPAGO,
    RPA_PATH_RENTA,
    RPA_PATH_RUT,
    RPA_PATH_VENCIMIENTOS,
)
from ewoa.contabilidad.errors.errores_consultas_dian import (
    MENSAJE_AUTOMATION_DIAN,
    MENSAJE_CREDENCIALES_DIAN,
    ConsultasDianRpaAutomationError,
    ConsultasDianRpaConnectionError,
    mensaje_automation_dian_para_usuario,
)
from ewoa.core.utils.rpa_crypto import encriptar_password_rpa

logger = logging.getLogger(__name__)

_ERR_CONNECTION = (
    "No se pudo conectar con el servicio de automatización DIAN. "
    "Verifica que esté en ejecución."
)
_ERR_INVALID_RESPONSE = (
    "El servicio de automatización DIAN devolvió una respuesta inválida."
)


class RPAConsultasDianService:
    """Cliente HTTP hacia el microservicio RPA para Consultas DIAN."""

    def __init__(self) -> None:
        self.base_url: str = settings.RPA_BASE_URL.rstrip("/")
        self.api_token: str = settings.RPA_API_TOKEN
        self.timeout: int = getattr(settings, "RPA_TIMEOUT_SECONDS", 800)

    @property
    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-api-token": self.api_token,
        }

    # ──────────────────────────────────────────────────────────────────
    # Transporte
    # ──────────────────────────────────────────────────────────────────

    def _post(self, path: str, payload: dict) -> dict:
        """POST al RPA. Devuelve dict normalizado o lanza error tipado."""
        url = f"{self.base_url}{path}"
        logger.info("[RPA-DIAN] POST %s — keys: %s", url, list(payload))

        try:
            response = requests.post(
                url,
                json=payload,
                headers=self._headers,
                timeout=self.timeout,
            )
        except requests.ConnectionError as exc:
            logger.error("[RPA-DIAN] ConnectionError %s: %s", url, exc)
            raise ConsultasDianRpaConnectionError() from exc
        except requests.Timeout as exc:
            logger.error("[RPA-DIAN] Timeout (%ss) %s", self.timeout, url)
            raise ConsultasDianRpaConnectionError(timeout=True) from exc
        except requests.RequestException as exc:
            logger.exception("[RPA-DIAN] Error inesperado: %s", exc)
            raise ConsultasDianRpaConnectionError() from exc

        try:
            data = response.json()
        except ValueError:
            logger.error("[RPA-DIAN] Respuesta no JSON: %s", response.text[:500])
            logger.error("[RPA-DIAN] %s", _ERR_INVALID_RESPONSE)
            raise ConsultasDianRpaConnectionError()

        if response.status_code == 401:
            msg = (
                data.get("message") or data.get("mensaje") or "Credenciales incorrectas"
            )
            logger.warning("[RPA-DIAN] Auth error: %s", msg)
            raise ConsultasDianRpaAutomationError(
                message=MENSAJE_CREDENCIALES_DIAN,
                status_code=401,
            )

        if not response.ok:
            msg = (
                data.get("message")
                or data.get("mensaje")
                or data.get("error")
                or f"Error HTTP {response.status_code}"
            )
            logger.warning("[RPA-DIAN] Error %s: %s", response.status_code, msg)
            raise ConsultasDianRpaAutomationError(
                message=mensaje_automation_dian_para_usuario(msg)
            )

        automation = data.get("automation", {})
        if not automation.get("success"):
            msg = automation.get("message") or MENSAJE_AUTOMATION_DIAN
            logger.warning("[RPA-DIAN] automation.success=false: %s", msg)
            raise ConsultasDianRpaAutomationError(message=msg)

        return automation.get("data", {})

    # ──────────────────────────────────────────────────────────────────
    # Helpers internos
    # ──────────────────────────────────────────────────────────────────

    def _payload_tercero(self, nit: str, cedula: str, password_plano: str) -> dict:
        return {
            "nit": nit,
            "cedula": cedula,
            "password": encriptar_password_rpa(password_plano),
        }

    def _payload_propio(self, cedula: str, password_plano: str) -> dict:
        return {
            "cedula": cedula,
            "password": encriptar_password_rpa(password_plano),
        }

    # ──────────────────────────────────────────────────────────────────
    # Métodos públicos — uno por endpoint RPA
    # ──────────────────────────────────────────────────────────────────

    def consultar_rut(self, *, nit: str, cedula: str, password: str) -> dict:
        """POST /rut → PDF base64 del RUT."""
        payload = self._payload_tercero(nit, cedula, password)
        return self._post(RPA_PATH_RUT, payload)

    def consultar_obligaciones(self, *, nit: str, cedula: str, password: str) -> dict:
        """POST /obligaciones → JSON con lista de obligaciones tributarias."""
        payload = self._payload_tercero(nit, cedula, password)
        return self._post(RPA_PATH_OBLIGACIONES, payload)

    def consultar_vencimientos(self, *, nit: str, cedula: str, password: str) -> dict:
        """POST /vencimientos → JSON con calendario de vencimientos."""
        payload = self._payload_tercero(nit, cedula, password)
        return self._post(RPA_PATH_VENCIMIENTOS, payload)

    def consultar_formulario(
        self,
        *,
        nit: str,
        cedula: str,
        password: str,
        formulario: int,
        ano: int,
        periodo: int,
    ) -> dict:
        """POST /formularios → PDF base64 del formulario DIAN (110/300/310/350)."""
        # RPA valida presencia con truthiness: periodo numérico 0 falla como "faltante".
        # La automatización sí acepta anual con 0 o "0"; enviamos string al microservicio.
        payload = {
            **self._payload_tercero(nit, cedula, password),
            "formulario": formulario,
            "ano": ano,
            "periodo": str(periodo),
        }
        return self._post(RPA_PATH_FORMULARIOS, payload)

    def consultar_recibo_pago(
        self,
        *,
        nit: str,
        cedula: str,
        password: str,
        ano: int,
        periodo: str,
        estado: str,
    ) -> dict:
        """POST /recibopago → PDF(s) base64 de recibos de pago.

        ``periodo`` es string (ej. "09"); ``estado`` es "pagado" | "pendiente".
        """
        payload = {
            **self._payload_tercero(nit, cedula, password),
            "ano": ano,
            "periodo": periodo,
            "estado": estado,
        }
        return self._post(RPA_PATH_RECIBOPAGO, payload)

    def consultar_renta(self, *, cedula: str, password: str, ano: int) -> dict:
        """POST /renta → PDF base64 de declaración de renta (form 210, sin NIT)."""
        payload = {
            **self._payload_propio(cedula, password),
            "ano": ano,
        }
        return self._post(RPA_PATH_RENTA, payload)
