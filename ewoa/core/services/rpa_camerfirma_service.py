"""
Cliente HTTP para el microservicio RPA — solicitud de certificado Camerfirma.

Responsabilidad única: enviar el formulario multipart (datos + PDFs)
al endpoint ``/habilitacion/camerfirma/solicitar`` del microservicio
RPA de Node.js.
"""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

# Mensajes de error reutilizables
_ERR_CONNECTION = (
    "No se pudo conectar con el servicio de automatización. "
    "Verifica que esté en ejecución."
)
_ERR_INVALID_RESPONSE = "El servicio de automatización devolvió una respuesta inválida."


def _error_response(message: str) -> dict:
    """Respuesta de error uniforme."""
    return {"success": False, "message": message}


class RPACamerfirmaService:
    """
    Envía la solicitud de certificado digital a Camerfirma Colombia
    a través del microservicio RPA (Node.js).

    Utiliza ``multipart/form-data`` porque incluye archivos PDF.
    """

    def __init__(self):
        self.base_url = settings.RPA_BASE_URL.rstrip("/")
        self.api_token = settings.RPA_API_TOKEN
        self.timeout = settings.RPA_TIMEOUT_SECONDS

    # ──────────────────────────────────────────────────────────────────
    # Método público
    # ──────────────────────────────────────────────────────────────────

    def solicitar_certificado(
        self,
        datos_formulario: dict,
        archivos: dict[str, "UploadedFile"] | None = None,
    ) -> dict:
        """
        Envía formulario + PDFs adjuntos al RPA para que llene
        automáticamente el formulario web de Camerfirma.

        Args:
            datos_formulario: Campos de texto del formulario
                (nombre, apellido, cedula, email, etc.).
            archivos: ``{campo: UploadedFile}`` con los PDFs de
                ``request.FILES`` de Django.

        Returns:
            dict con la respuesta del RPA (``success``, ``message``, etc.).
        """
        url = f"{self.base_url}/habilitacion/camerfirma/solicitar"

        logger.info(
            "[RPA-Camerfirma] POST %s — campos: %s, archivos: %s",
            url,
            list(datos_formulario),
            list((archivos or {}).keys()),
        )

        # Preparar multipart: campos de texto + archivos PDF
        files_for_request = self._preparar_archivos(archivos)

        return self._post_multipart(url, datos_formulario, files_for_request)

    # ──────────────────────────────────────────────────────────────────
    # Internos
    # ──────────────────────────────────────────────────────────────────

    @staticmethod
    def _preparar_archivos(
        archivos: dict | None,
    ) -> dict:
        """Convierte UploadedFile de Django en tuplas para ``requests``."""
        if not archivos:
            return {}
        result = {}
        for field_name, uploaded_file in archivos.items():
            result[field_name] = (
                uploaded_file.name,
                uploaded_file.read(),
                uploaded_file.content_type or "application/pdf",
            )
        return result

    def _post_multipart(self, url: str, fields: dict, files: dict) -> dict:
        """POST multipart/form-data con manejo de errores estándar."""
        headers = {
            "Accept": "application/json",
            "x-api-token": self.api_token,
            # NO enviar Content-Type: requests lo setea con el boundary correcto
        }

        try:
            response = requests.post(
                url,
                data=fields,
                files=files or None,
                headers=headers,
                timeout=self.timeout,
            )
        except requests.ConnectionError:
            logger.error("[RPA-Camerfirma] No se pudo conectar con %s", url)
            return _error_response(_ERR_CONNECTION)
        except requests.Timeout:
            logger.error("[RPA-Camerfirma] Timeout (%ss) en %s", self.timeout, url)
            return _error_response(
                f"El servicio de automatización no respondió en "
                f"{self.timeout} segundos."
            )
        except requests.RequestException as exc:
            logger.exception("[RPA-Camerfirma] Error inesperado: %s", exc)
            return _error_response(
                f"Error de comunicación con el servicio de automatización: {exc}"
            )

        try:
            data = response.json()
        except ValueError:
            logger.error("[RPA-Camerfirma] Respuesta no JSON: %s", response.text[:500])
            return _error_response(_ERR_INVALID_RESPONSE)

        if not response.ok:
            msg = (
                data.get("message")
                or data.get("mensaje")
                or data.get("error")
                or f"Error HTTP {response.status_code}"
            )
            logger.warning("[RPA-Camerfirma] Error %s: %s", response.status_code, msg)
            return _error_response(msg)

        return data
