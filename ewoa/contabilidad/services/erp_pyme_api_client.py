"""
Cliente HTTP hacia API sistext Oceanic (ERP Pyme).
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any
from urllib.parse import urljoin

import requests
from django.conf import settings
from django.utils.translation import gettext as _

from ewoa.contabilidad.services.erp_pyme_firma_util import (
    digesto_cuerpo_firma,
    generar_firma_oc,
    generar_headers_get,
    preparar_post_sistext,
)

logger = logging.getLogger(__name__)

# Hosts Oceanic que redirigen HTTP→HTTPS; un POST con redirect pierde el body y
# la firma X-OC-Firma deja de coincidir (error engañoso en apipruebas).
_HOSTS_OCEANIC_SOLO_HTTPS = frozenset(
    {
        "apipruebas.oceanicsa.com",
        "api.oceanicsa.com",
    }
)


def normalizar_url_api_erp_pyme(url: str) -> str:
    """
    Fuerza HTTPS en hosts Oceanic que no aceptan POST HTTP (redirect 301).
    """
    from urllib.parse import urlparse, urlunparse

    raw = (url or "").strip()
    if not raw:
        return raw
    con_esquema = raw if "://" in raw else f"http://{raw}"
    parsed = urlparse(con_esquema)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and host in _HOSTS_OCEANIC_SOLO_HTTPS:
        parsed = parsed._replace(scheme="https")
        return urlunparse(parsed)
    return con_esquema


class ErpPymeApiError(Exception):
    def __init__(
        self, message: str, *, status_code: int | None = None, payload: Any = None
    ):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class ErpPymeApiClient:
    """REST JSON sistext — POST documentos y consulta por UUID.

    Colección Postman v1.12:
    - FV con transacción/patrón → ``/sistext/documentos/v1.1/``
    - FC, NC venta, NC compra → ``/sistext/documentos/`` (mismo handler, sin v1.1)
    """

    TIMEOUT = getattr(settings, "ERP_PYME_API_TIMEOUT", 30)
    TIPOS_ENDPOINT_V11 = frozenset({"fv"})

    def __init__(self, *, url_api: str, token: str, nit_empresa: str):
        url_norm = normalizar_url_api_erp_pyme(url_api)
        self.base_url = url_norm.rstrip("/") + "/"
        self.token = (token or "").strip()
        self.nit_empresa = (nit_empresa or "").strip()

    def enviar_documentos(self, documentos: list[dict[str, Any]]) -> dict[str, Any]:
        """
        POST sistext documentos — ruta según tipo (Postman v1.12).
        """
        tipo = ""
        if documentos:
            tipo = str(documentos[0].get("tipo_documento") or "").strip().lower()
        if tipo in self.TIPOS_ENDPOINT_V11:
            path = "sistext/documentos/v1.1/?transaccion=1"
        else:
            path = "sistext/documentos/?transaccion=1"
        url = urljoin(self.base_url, path)
        body_bytes, headers = preparar_post_sistext(
            self.nit_empresa,
            documentos,
            self.token,
        )
        self._log_firma_request(
            metodo="POST",
            url=url,
            body_bytes=body_bytes,
            headers=headers,
            tipo_doc=tipo,
        )
        return self._post_raw(url, body_bytes, headers)

    def consultar_documento(self, uuid_pasarela: str) -> dict[str, Any]:
        """
        GET /sistext/consulta_documento/{uuid}/
        """
        uuid_pasarela = re.sub(r"[^a-fA-F0-9]", "", (uuid_pasarela or "").strip())
        url = urljoin(self.base_url, f"sistext/consulta_documento/{uuid_pasarela}/")
        headers = generar_headers_get(self.nit_empresa, self.token)
        self._log_firma_request(metodo="GET", url=url, body_bytes=None, headers=headers)
        return self._get(url, headers)

    def _log_firma_request(
        self,
        *,
        metodo: str,
        url: str,
        body_bytes: bytes | None,
        headers: dict[str, str],
        tipo_doc: str = "",
    ) -> None:
        """
        Diagnóstico firma sistext: JSON compacto UTF-8; HMAC-SHA256(body, token).
        """
        if metodo == "POST" and body_bytes is not None:
            material = body_bytes
            firma_calc = generar_firma_oc(material, self.token)
            body_preview = material[:1200].decode("utf-8", errors="replace")
            if len(material) > 1200:
                body_preview += "…"
            logger.info(
                "[ERP_PYME_FIRMA] %s url=%s nit=%s tipo=%s "
                "body_bytes=%s body_sha256=%s firma_generada=%s "
                "headers=%s body_json_compacto=%s",
                metodo,
                url,
                self.nit_empresa,
                tipo_doc or "-",
                len(material),
                digesto_cuerpo_firma(material),
                firma_calc,
                {
                    "X-OC-Empresa": headers.get("X-OC-Empresa"),
                    "X-OC-Firma": headers.get("X-OC-Firma"),
                    "Content-Type": headers.get("Content-Type"),
                    "Accept": headers.get("Accept"),
                },
                body_preview,
            )
        else:
            firma2 = headers.get("X-OC-Firma2", "")
            logger.info(
                "[ERP_PYME_FIRMA] %s url=%s nit=%s material_firma=nit_bytes "
                "firma_generada=%s headers=%s",
                metodo,
                url,
                self.nit_empresa,
                firma2,
                {
                    "X-OC-Empresa": headers.get("X-OC-Empresa"),
                    "X-OC-Firma2": firma2,
                    "Accept": headers.get("Accept"),
                },
            )

    def _post_raw(
        self, url: str, body_bytes: bytes, headers: dict[str, str]
    ) -> dict[str, Any]:
        try:
            response = requests.post(
                url,
                data=body_bytes,
                headers=headers,
                timeout=self.TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            logger.warning("[ERP_PYME] POST falló url=%s err=%s", url, exc)
            raise ErpPymeApiError(f"No se pudo conectar con ERP Pyme: {exc}") from exc
        if response.status_code in (301, 302, 303, 307, 308):
            logger.warning(
                "[ERP_PYME] POST redirigido url=%s status=%s location=%s",
                url,
                response.status_code,
                response.headers.get("Location", ""),
            )
            raise ErpPymeApiError(
                _(
                    "La URL de ERP Pyme debe usar HTTPS; "
                    "el servidor redirige el POST y la firma deja de ser válida."
                ),
                status_code=response.status_code,
            )
        if response.status_code == 400 and "firma" in (response.text or "").lower():
            logger.warning(
                "[ERP_PYME_FIRMA] rechazada_http_400 url=%s nit=%s "
                "respuesta=%s body_enviado_sha256=%s",
                url,
                self.nit_empresa,
                (response.text or "")[:500],
                hashlib.sha256(body_bytes).hexdigest(),
            )
        return self._parse_response(response, strict_http_ok=True)

    def _get(self, url: str, headers: dict[str, str]) -> dict[str, Any]:
        try:
            response = requests.get(url, headers=headers, timeout=self.TIMEOUT)
        except requests.RequestException as exc:
            logger.warning("[ERP_PYME] GET falló url=%s err=%s", url, exc)
            raise ErpPymeApiError(f"No se pudo consultar ERP Pyme: {exc}") from exc
        return self._parse_response(response)

    @staticmethod
    def _parse_response(
        response: requests.Response, *, strict_http_ok: bool = False
    ) -> dict[str, Any]:
        try:
            data = response.json() if response.content else {}
            if isinstance(data, str):
                data = {"raw": data}
        except ValueError:
            data = {"raw": response.text}

        if response.status_code >= 400:
            if (
                not strict_http_ok
                and isinstance(data, dict)
                and data.get("codigo") is not None
            ):
                return data
            mensaje = ErpPymeApiClient._extraer_mensaje_error(data, response)
            raise ErpPymeApiError(
                mensaje,
                status_code=response.status_code,
                payload=data,
            )
        if isinstance(data, list):
            return {"data": data}
        if not isinstance(data, dict):
            return {"data": data}

        if strict_http_ok:
            codigo = str(data.get("codigo", "0")).strip()
            if "codigo" in data and codigo not in {"0", ""}:
                raise ErpPymeApiError(
                    data.get("mensaje") or data.get("message") or "Error Oceanic",
                    status_code=response.status_code,
                    payload=data,
                )
            if not ErpPymeApiClient.extraer_uuid(data):
                raise ErpPymeApiError(_("Respuesta sin UUID"), payload=data)

        return data

    @staticmethod
    def _extraer_mensaje_error(data: Any, response: requests.Response) -> str:
        if isinstance(data, dict):
            if data.get("errors"):
                errores = data["errors"]
                if isinstance(errores, list) and errores:
                    primero = errores[0]
                    if isinstance(primero, dict):
                        return primero.get("error") or str(primero)
                    return str(primero)
            return (
                data.get("mensaje")
                or data.get("message")
                or data.get("detail")
                or response.text
                or f"HTTP {response.status_code}"
            )
        return response.text or f"HTTP {response.status_code}"

    @staticmethod
    def extraer_uuid(respuesta: dict[str, Any]) -> str:
        uuid_raw = respuesta.get("uuid")
        if isinstance(uuid_raw, list) and uuid_raw:
            return str(uuid_raw[0]).strip()
        if isinstance(uuid_raw, str):
            return uuid_raw.strip()
        data = respuesta.get("data")
        if isinstance(data, dict):
            nested = data.get("uuid")
            if isinstance(nested, list) and nested:
                return str(nested[0]).strip()
        for campo in ("raw", "mensaje", "message", "data"):
            texto = respuesta.get(campo)
            if isinstance(texto, str):
                uuid = ErpPymeApiClient._extraer_uuid_desde_texto(texto)
                if uuid:
                    return uuid
        return ""

    @staticmethod
    def _extraer_uuid_desde_texto(texto: str) -> str:
        match = re.search(r"\[UUID:\s*([^\]]+)\]", texto, flags=re.IGNORECASE)
        if not match:
            return ""
        valor = match.group(1).strip().strip("[]'\"")
        hex_match = re.search(r"[a-f0-9]{32}", valor, flags=re.IGNORECASE)
        if hex_match:
            return hex_match.group(0)
        return valor
