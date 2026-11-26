"""
Interpreta respuestas FacLatam/DIAN para nómina (port IPC).
"""

from __future__ import annotations

import base64
import re
from datetime import datetime
from typing import Any, Dict

from ewoa.inventory.utils.faclatam_parsing import es_dian_regla_90_nomina_ya_validado
from ewoa.nomina.services.faclatam.dto import RespuestaNelEnviar

_CUNE_UUID_PATTERN = re.compile(
    r"<(?:cbc:)?UUID[^>]*>([^<]+)</(?:cbc:)?UUID>", re.IGNORECASE
)
_CUNE_EN_TEXTO = re.compile(
    r"\bCUNE\s+([0-9a-fA-F]{64,})\b",
    re.IGNORECASE,
)


def _extraer_cune_desde_texto_dian(texto: str) -> str:
    if not texto:
        return ""
    match = _CUNE_EN_TEXTO.search(texto)
    return (match.group(1) or "").strip() if match else ""


def extraer_cune_desde_xml(xml_str: str) -> str:
    if not xml_str or not isinstance(xml_str, str):
        return ""
    match = _CUNE_UUID_PATTERN.search(xml_str)
    return (match.group(1) or "").strip() if match else ""


def _deep_get(data: Any, path: str) -> Any:
    if not path or data is None:
        return None
    cur = data
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


class NominaFaclatamRespuestaParser:
    RUTAS_ENVIAR = {
        "is_valid": (
            "ResponseDian.Envelope.Body.SendNominaSyncResponse."
            "SendNominaSyncResult.IsValid"
        ),
        "status_message": (
            "ResponseDian.Envelope.Body.SendNominaSyncResponse."
            "SendNominaSyncResult.StatusMessage"
        ),
        "xml": (
            "ResponseDian.Envelope.Body.SendNominaSyncResponse."
            "SendNominaSyncResult.XmlBase64Bytes"
        ),
        "error_message": (
            "ResponseDian.Envelope.Body.SendNominaSyncResponse."
            "SendNominaSyncResult.ErrorMessage.string"
        ),
        "status_description": (
            "ResponseDian.Envelope.Body.SendNominaSyncResponse."
            "SendNominaSyncResult.StatusDescription"
        ),
    }
    RUTAS_ZIP = {
        "zipkey": (
            "ResponseDian.Envelope.Body.SendTestSetAsyncResponse."
            "SendTestSetAsyncResult.ZipKey"
        ),
    }
    RUTAS_CONSULTA_ZIP = {
        "is_valid": (
            "ResponseDian.Envelope.Body.GetStatusZipResponse."
            "GetStatusZipResult.DianResponse.IsValid"
        ),
        "status_message": (
            "ResponseDian.Envelope.Body.GetStatusZipResponse."
            "GetStatusZipResult.DianResponse.StatusMessage"
        ),
        "status_description": (
            "ResponseDian.Envelope.Body.GetStatusZipResponse."
            "GetStatusZipResult.DianResponse.StatusDescription"
        ),
        "xml": (
            "ResponseDian.Envelope.Body.GetStatusZipResponse."
            "GetStatusZipResult.DianResponse.XmlBase64Bytes"
        ),
        "error_message": (
            "ResponseDian.Envelope.Body.GetStatusZipResponse."
            "GetStatusZipResult.DianResponse.ErrorMessage.string"
        ),
    }
    RUTAS_CONSULTA_CUNE = {
        "is_valid": (
            "ResponseDian.Envelope.Body.GetStatusResponse." "GetStatusResult.IsValid"
        ),
        "status_message": (
            "ResponseDian.Envelope.Body.GetStatusResponse."
            "GetStatusResult.StatusMessage"
        ),
        "status_description": (
            "ResponseDian.Envelope.Body.GetStatusResponse."
            "GetStatusResult.StatusDescription"
        ),
        "xml": (
            "ResponseDian.Envelope.Body.GetStatusResponse."
            "GetStatusResult.XmlBase64Bytes"
        ),
        "error_message": (
            "ResponseDian.Envelope.Body.GetStatusResponse."
            "GetStatusResult.ErrorMessage.string"
        ),
        "cune": (
            "ResponseDian.Envelope.Body.GetStatusResponse." "GetStatusResult.CUFE"
        ),
    }

    def parse_callback(
        self, request_json: str, respuesta_json: Dict, *, endpoint: str = ""
    ) -> RespuestaNelEnviar:
        ep = (endpoint or "").strip().lower()
        if ep.startswith("status/zip") or ep.startswith("status/document"):
            return self._parse_consulta(request_json, respuesta_json, ep)
        return self.parse_envio(request_json, respuesta_json)

    def _parse_consulta(
        self, request_json: str, respuesta_json: Dict, endpoint: str
    ) -> RespuestaNelEnviar:
        msg = (respuesta_json.get("message") or "").strip()
        if "generada con éxito" not in msg.lower():
            return self.parse_envio(request_json, respuesta_json)

        if endpoint.startswith("status/zip"):
            return self._parse_get_status_zip(request_json, respuesta_json)
        if endpoint.startswith("status/document"):
            return self._parse_get_status_cune(request_json, respuesta_json)
        return self.parse_envio(request_json, respuesta_json)

    def _parse_get_status_zip(
        self, request_json: str, respuesta_json: Dict
    ) -> RespuestaNelEnviar:
        return self._parse_dian_status_envelope(
            request_json,
            respuesta_json,
            self.RUTAS_CONSULTA_ZIP,
            consulta_cune=False,
        )

    def _parse_get_status_cune(
        self, request_json: str, respuesta_json: Dict
    ) -> RespuestaNelEnviar:
        out = self._parse_dian_status_envelope(
            request_json,
            respuesta_json,
            self.RUTAS_CONSULTA_CUNE,
            consulta_cune=True,
        )
        cufe = _deep_get(respuesta_json, self.RUTAS_CONSULTA_CUNE["cune"])
        if cufe:
            out.cune = str(cufe)
        return out

    def _parse_dian_status_envelope(
        self,
        request_json: str,
        respuesta_json: Dict,
        rutas: Dict[str, str],
        *,
        consulta_cune: bool,
    ) -> RespuestaNelEnviar:
        out = RespuestaNelEnviar(
            response_fecha_hora=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            request="" if request_json is None else str(request_json),
            response=str(respuesta_json),
        )
        is_valid_raw = _deep_get(respuesta_json, rutas["is_valid"])
        if is_valid_raw is None:
            return self.parse_envio(request_json, respuesta_json)

        is_valid = str(is_valid_raw).lower() == "true"
        desc = _deep_get(respuesta_json, rutas["status_description"]) or ""
        out.response_mensaje = str(desc)
        if is_valid:
            out.enviado = True
            out.response_respuesta = "Autorizada"
            out.response_resultado = out.response_mensaje[:50] or "Autorizado"
            xml_b64 = _deep_get(respuesta_json, rutas["xml"])
            if xml_b64:
                out.xml = self._decode_xml(str(xml_b64))
                out.cune = extraer_cune_desde_xml(out.xml) or out.cune
            return out

        if out.response_mensaje == "Batch en proceso de validación.":
            out.en_espera_validacion = True
            return out

        out.response_respuesta = (
            _deep_get(respuesta_json, rutas["status_message"]) or out.response_mensaje
        )[:20]
        err = _deep_get(respuesta_json, rutas["error_message"])
        if err:
            out.reglas_rechazo = str(err)
        out.response_resultado = out.response_mensaje[:50]
        if (
            out.reglas_rechazo
            and "Documento procesado anteriormente" in out.reglas_rechazo
        ):
            out.procesado_anteriormente = True
        return out

    def parse_envio(
        self, request_json: str, respuesta_json: Dict
    ) -> RespuestaNelEnviar:
        out = RespuestaNelEnviar(
            response_fecha_hora=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            request="" if request_json is None else str(request_json),
            response=str(respuesta_json),
        )
        msg = (respuesta_json.get("message") or "").strip()
        if "generada con éxito" not in msg.lower():
            out.response_mensaje = msg + self._errors_suffix(respuesta_json)
            out.response_respuesta = out.response_mensaje[:20]
            out.response_resultado = out.response_mensaje[:50]
            if msg == "Server Error":
                out.response_mensaje += (
                    " (Revisar JSON o software registrado para nómina: pin, "
                    "identificador)"
                )
            if "worker.type worker id es inválido" in str(respuesta_json):
                out.response_mensaje += " (Revisar tipo de cotizante del empleado)"
            return out

        zipkey = _deep_get(respuesta_json, self.RUTAS_ZIP["zipkey"])
        if zipkey:
            out.trackid = str(zipkey)
            out.en_espera_validacion = True
            return out

        rutas = self.RUTAS_ENVIAR
        is_valid = (_deep_get(respuesta_json, rutas["is_valid"]) or "").lower()
        if is_valid == "true":
            out.enviado = True
            out.response_respuesta = "OK"
            out.response_resultado = "Autorizado"
            xml_b64 = _deep_get(respuesta_json, rutas["xml"])
            if xml_b64:
                out.xml = self._decode_xml(xml_b64)
                out.cune = extraer_cune_desde_xml(out.xml) or out.cune
        else:
            self._completar_rechazo_sync_nomina(out, respuesta_json, rutas, msg)
        return out

    def _completar_rechazo_sync_nomina(
        self,
        out: RespuestaNelEnviar,
        respuesta_json: Dict,
        rutas: Dict[str, str],
        msg: str,
    ) -> None:
        status_desc = _deep_get(respuesta_json, rutas["status_description"])
        out.response_mensaje = str(
            status_desc or _deep_get(respuesta_json, rutas["status_message"]) or msg
        )
        err = _deep_get(respuesta_json, rutas["error_message"])
        if err:
            out.reglas_rechazo = str(err)
        out.response_respuesta = (
            _deep_get(respuesta_json, rutas["status_message"]) or out.response_mensaje
        )[:20]
        out.response_resultado = out.response_mensaje[:50]

        xml_b64 = _deep_get(respuesta_json, rutas["xml"])
        if xml_b64:
            out.xml = self._decode_xml(str(xml_b64))
            out.cune = extraer_cune_desde_xml(out.xml) or out.cune

        cune_texto = _extraer_cune_desde_texto_dian(out.response_mensaje)
        if cune_texto:
            out.cune = cune_texto

        if es_dian_regla_90_nomina_ya_validado(respuesta_json):
            out.enviado = True
            out.response_respuesta = "Autorizada"
            out.response_resultado = "Procesado"
            if not out.cune and out.xml:
                out.cune = extraer_cune_desde_xml(out.xml) or out.cune
            return

        if (
            out.reglas_rechazo
            and "Documento procesado anteriormente" in out.reglas_rechazo
            and out.cune
        ):
            out.procesado_anteriormente = True

    @staticmethod
    def _errors_suffix(respuesta_json: Dict) -> str:
        errors = respuesta_json.get("errors")
        if not errors:
            return ""
        return f" {errors}"

    @staticmethod
    def _decode_xml(xml_b64: str) -> str:
        try:
            return base64.b64decode(xml_b64).decode("utf-8")
        except Exception:  # pylint: disable=broad-exception-caught
            return ""
