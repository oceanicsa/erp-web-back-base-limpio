"""
Cliente HTTP para el microservicio RPA — resoluciones de facturación DIAN.

Responsabilidad: login en portal MUISCA, descarga de PDF de resolución
y extracción de datos (modalidad, prefijo, desde, hasta, vigencia, etc.).
"""

import logging
import re

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

# Mensajes de error reutilizables
_ERR_CONNECTION = "No se pudo conectar con el servicio de automatización. Verifica que esté en ejecución."
_ERR_INVALID_RESPONSE = "El servicio de automatización devolvió una respuesta inválida."


def _error_response(message: str, http_status: int | None = None) -> dict:
    body: dict = {"success": False, "message": message}
    if http_status is not None:
        body["http_status"] = http_status
    return body


from ewoa.core.utils.rpa_crypto import encriptar_password_rpa as _encriptar_password_rpa

_RE_FECHA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _fecha_a_formato_dian(fecha: str | None) -> str | None:
    """Convierte YYYY-MM-DD (o ISO con hora) a DD/MM/YYYY para el RPA."""
    if not fecha or not str(fecha).strip():
        return None
    texto = str(fecha).strip()
    if re.match(r"^\d{2}/\d{2}/\d{4}$", texto):
        return texto
    solo_fecha = texto.split("T")[0].split(" ")[0]
    if _RE_FECHA_ISO.match(solo_fecha):
        anio, mes, dia = solo_fecha.split("-")
        return f"{dia}/{mes}/{anio}"
    return texto


class RPAHabilitacionService:
    """Cliente HTTP para el microservicio RPA — habilitación DIAN."""

    def __init__(self):
        self.base_url = settings.RPA_BASE_URL.rstrip("/")
        self.api_token = settings.RPA_API_TOKEN
        self.timeout = settings.RPA_TIMEOUT_SECONDS

    @property
    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-api-token": self.api_token,
        }

    def _post(self, path: str, payload: dict) -> dict:
        """POST al RPA y devuelve el JSON de respuesta."""
        url = f"{self.base_url}{path}"
        logger.info("[RPA] POST %s — payload keys: %s", url, list(payload))

        try:
            response = requests.post(
                url,
                json=payload,
                headers=self._headers,
                timeout=self.timeout,
            )
        except requests.ConnectionError:
            logger.error("[RPA] No se pudo conectar con %s", url)
            return _error_response(_ERR_CONNECTION)
        except requests.Timeout:
            logger.error("[RPA] Timeout (%ss) en %s", self.timeout, url)
            return _error_response(
                f"El servicio de automatización no respondió en {self.timeout} segundos."
            )
        except requests.RequestException as exc:
            logger.exception("[RPA] Error inesperado: %s", exc)
            return _error_response(
                f"Error de comunicación con el servicio de automatización: {exc}"
            )

        try:
            data = response.json()
        except ValueError:
            logger.error("[RPA] Respuesta no JSON: %s", response.text[:500])
            return _error_response(_ERR_INVALID_RESPONSE)

        if not response.ok:
            msg = (
                data.get("message")
                or data.get("mensaje")
                or data.get("error")
                or f"Error HTTP {response.status_code}"
            )
            detalle = data.get("error")
            if detalle and str(detalle) not in str(msg):
                msg = f"{msg}: {detalle}"
            logger.warning("[RPA] Error %s: %s", response.status_code, msg)
            return _error_response(msg, http_status=response.status_code)

        return data

    # ──────────────────────────────────────────────────────────────────
    # Resoluciones
    # ──────────────────────────────────────────────────────────────────

    def consultar_resoluciones(
        self,
        nit_empresa: str,
        cedula_representante: str,
        password: str,
        tipo_identificacion: str = "13",
        modo_login: str = "tercero",
        tipo_solicitud: str | None = None,
        fecha_desde: str | None = None,
        fecha_hasta: str | None = None,
    ) -> dict:
        """
        Login en el portal DIAN de facturación electrónica y consulta
        las resoluciones vigentes.
        """
        # Mapeo de tipo_identificacion DIAN → código de tipo de documento RPA
        TIPO_ID_TO_DOC = {
            "13": "CC",  # Cédula de ciudadanía
            "31": "NIT",  # NIT
            "22": "CE",  # Cédula de extranjería
            "42": "DE",  # Documento de identificación extranjero
            "41": "PA",  # Pasaporte
            "12": "TI",  # Tarjeta de identidad
            "11": "RC",  # Registro civil
        }

        payload = {
            "nit_empresa": nit_empresa,
            "cedula_representante": cedula_representante,
            "password": _encriptar_password_rpa(password),
            "tipo_documento": TIPO_ID_TO_DOC.get(tipo_identificacion, "CC"),
            "modo_login": modo_login,
        }

        # Filtros opcionales
        if tipo_solicitud:
            payload["tipo_solicitud"] = str(tipo_solicitud).strip().upper()
        fecha_dian_desde = _fecha_a_formato_dian(fecha_desde)
        fecha_dian_hasta = _fecha_a_formato_dian(fecha_hasta)
        if fecha_dian_desde:
            payload["fecha_desde"] = fecha_dian_desde
        if fecha_dian_hasta:
            payload["fecha_hasta"] = fecha_dian_hasta

        return self._post("/habilitacion/obtener-resolucion", payload)

    # ──────────────────────────────────────────────────────────────────
    # Configurar Set de Pruebas
    # ──────────────────────────────────────────────────────────────────

    def configurar_set_pruebas(
        self,
        link_acceso: str,
        exchange_email: str,
        nombre_software: str,
        pin_software: str,
    ) -> dict:
        payload = {
            "link_acceso": link_acceso,
            "exchange_email": exchange_email,
            "nombre_software": nombre_software,
            "pin_software": pin_software,
        }
        return self._post("/habilitacion/configurar-set-pruebas", payload)

    def crear_resolucion(
        self,
        nit_empresa: str,
        cedula_representante: str,
        password: str,
        prefijo: str,
        tipo_facturacion: str,
        rango_desde: int,
        rango_hasta: int,
        tipo_identificacion: str = "13",
        modo_login: str = "tercero",
    ) -> dict:
        """
        Login en el portal DIAN y crea una nueva resolución de facturación
        con doble firma OTP.
        """
        TIPO_ID_TO_DOC = {
            "13": "CC",
            "31": "NIT",
            "22": "CE",
            "42": "DE",
            "41": "PA",
            "12": "TI",
            "11": "RC",
        }

        payload = {
            "nit_empresa": nit_empresa,
            "cedula_representante": cedula_representante,
            "password": _encriptar_password_rpa(password),
            "tipo_documento": TIPO_ID_TO_DOC.get(tipo_identificacion, "CC"),
            "modo_login": modo_login,
            "prefijo": prefijo,
            "tipo_facturacion": tipo_facturacion,
            "rango_desde": str(rango_desde),
            "rango_hasta": str(rango_hasta),
        }

        return self._post("/habilitacion/crear-resolucion", payload)
