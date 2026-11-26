"""
Utilidades para parsear respuestas de error de Faclatam/DIAN.
"""

from __future__ import annotations

import base64
import json
import xml.etree.ElementTree as ET
from typing import Any, Optional


def _mensaje_legible_errors_dict_faclatam(message: str, errors: dict) -> str:
    parts = [message]
    for field, msgs in errors.items():
        if isinstance(msgs, list):
            parts.append(f"{field}: {'; '.join(str(m) for m in msgs)}")
        else:
            parts.append(f"{field}: {msgs}")
    return " | ".join(parts)


def _parse_error_body_marker_faclatam(raw: str) -> Optional[tuple[str, dict]]:
    body_marker = "| Body:"
    if body_marker not in raw:
        return None
    try:
        json_part = raw.split(body_marker, 1)[1].strip()
        data = json.loads(json_part)
        if not isinstance(data, dict):
            return None
        message = data.get("message") or raw
        errors = data.get("errors")
        if isinstance(errors, dict) and errors:
            return _mensaje_legible_errors_dict_faclatam(message, errors), data
        return (message, data)
    except (json.JSONDecodeError, TypeError, IndexError):
        return None


def _parse_error_json_raw_faclatam(raw: str) -> Optional[tuple[str, dict]]:
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("message"):
            return None
        message = data.get("message", "")
        errors = data.get("errors")
        if isinstance(errors, dict) and errors:
            return _mensaje_legible_errors_dict_faclatam(message, errors), data
        return (message, data)
    except (json.JSONDecodeError, TypeError):
        return None


def parse_error_mensaje_faclatam(error_mensaje: str) -> tuple[str, dict]:
    """
    Parsea error_mensaje cuando viene como
    "HTTP 422: ... | Body: {\"message\":\"...\",\"errors\":{...}}".
    Devuelve (mensaje_legible_para_usuario, datos_parseados).
    datos_parseados tiene "message" y opcionalmente "errors" si el parseo tuvo éxito.
    """
    if not (error_mensaje or "").strip():
        return ("", {})

    raw = (error_mensaje or "").strip()
    parsed = _parse_error_body_marker_faclatam(raw)
    if parsed is not None:
        return parsed
    parsed = _parse_error_json_raw_faclatam(raw)
    if parsed is not None:
        return parsed
    return (raw, {})


def es_error_dian_faclatam(error_mensaje: str) -> bool:
    """
    Indica si el error parece ser de validación DIAN/Faclatam (Body con message/errors).
    """
    if not (error_mensaje or "").strip():
        return False
    raw = (error_mensaje or "").strip()
    if "| Body:" not in raw:
        return False
    _, data = parse_error_mensaje_faclatam(raw)
    return bool(data and data.get("message"))


def _texto_campo_dian_desde_dict(valor: dict) -> str:
    attrs = valor.get("_attributes")
    if isinstance(attrs, dict) and str(attrs.get("nil", "")).lower() == "true":
        return ""
    if not valor or set(valor.keys()) <= {"_attributes"}:
        return ""
    if "_value" in valor and valor.get("_value") is not None:
        return str(valor.get("_value")).strip()
    return ""


def _texto_campo_dian(valor) -> str:
    """Normaliza campos DIAN (StatusMessage, StatusDescription, etc.).

    Faclatam serializa xsi:nil como {"_attributes": {"nil": "true"}} — eso es truthy en
    Python y no debe usarse como mensaje de error.
    """
    if valor is None:
        return ""
    if isinstance(valor, dict):
        return _texto_campo_dian_desde_dict(valor)
    text = str(valor).strip()
    if text in ("", "None", "{'_attributes': {'nil': 'true'}}"):
        return ""
    return text


def _candidatos_raiz_response_dian(obj: dict) -> list[Any]:
    candidates: list[Any] = [obj]
    response_dian = obj.get("ResponseDian")
    if isinstance(response_dian, dict):
        candidates.append(response_dian)
    return candidates


def _nodo_result_dian_envelope(
    candidates: list[Any],
    *,
    response_key: str,
    result_key: str,
) -> Optional[dict]:
    for root in candidates:
        if not isinstance(root, dict):
            continue
        envelope = root.get("Envelope")
        if not isinstance(envelope, dict):
            continue
        body = envelope.get("Body")
        if not isinstance(body, dict):
            continue
        send_resp = body.get(response_key)
        if not isinstance(send_resp, dict):
            continue
        result = send_resp.get(result_key)
        if isinstance(result, dict):
            return result
    return None


def _nodo_send_bill_sync_result(obj: Any) -> Optional[dict]:
    """
    Localiza SendBillSyncResult en distintas formas de payload Faclatam.
    """
    if not isinstance(obj, dict):
        return None
    return _nodo_result_dian_envelope(
        _candidatos_raiz_response_dian(obj),
        response_key="SendBillSyncResponse",
        result_key="SendBillSyncResult",
    )


def _nodo_send_nomina_sync_result(obj: Any) -> Optional[dict]:
    """
    Localiza SendNominaSyncResult en respuestas Faclatam nómina.
    """
    if not isinstance(obj, dict):
        return None
    return _nodo_result_dian_envelope(
        _candidatos_raiz_response_dian(obj),
        response_key="SendNominaSyncResponse",
        result_key="SendNominaSyncResult",
    )


def extraer_resultado_send_nomina_sync(
    response_obj: dict | None,
) -> Optional[dict]:
    """
    Meta DIAN de envío sync nómina (SendNominaSyncResult).
    """
    if not isinstance(response_obj, dict):
        return None
    result = _nodo_send_nomina_sync_result(response_obj)
    if result is None:
        return None
    return _meta_send_bill_desde_result_dian(result)


def _mensajes_contienen_regla_90(messages: list[str]) -> bool:
    for mensaje in messages:
        texto = (mensaje or "").lower()
        if "regla: 90" not in texto and "regla:90" not in texto:
            continue
        if "procesado anteriormente" in texto:
            return True
    return False


def _xml_application_response_documento_validado(xml_text: str) -> bool:
    """
    True si el ApplicationResponse embebido indica ResponseCode 02 (documento validado
    por la DIAN).
    """
    if not (xml_text or "").strip():
        return False
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return False

    ns_cbc = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
    ns_cac = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
    namespaces = {"cbc": ns_cbc, "cac": ns_cac}

    for response in root.findall(".//cac:DocumentResponse/cac:Response", namespaces):
        code_elem = response.find("cbc:ResponseCode", namespaces)
        if _response_code_documento_validado_dian(code_elem):
            return True

    for response in root.findall(".//DocumentResponse/Response"):
        code_elem = response.find("ResponseCode")
        if _response_code_documento_validado_dian(code_elem):
            return True

    return False


def _response_code_documento_validado_dian(code_elem) -> bool:
    return code_elem is not None and (code_elem.text or "").strip() == "02"


def _meta_dian_comun_desde_result_dian(result: dict) -> dict:
    is_valid_raw = result.get("IsValid")
    is_valid = str(is_valid_raw).strip().lower() == "true"
    status_code = _texto_campo_dian(result.get("StatusCode"))
    status_message = _texto_campo_dian(result.get("StatusMessage"))
    status_description = _texto_campo_dian(result.get("StatusDescription"))
    xml_document_key = _texto_campo_dian(result.get("XmlDocumentKey"))
    autorizada = is_valid and status_code == "00"

    return {
        "is_valid": is_valid,
        "status_code": status_code,
        "status_message": status_message,
        "status_description": status_description,
        "xml_document_key": xml_document_key,
        "autorizada": autorizada,
        "result": result,
    }


def _meta_send_bill_desde_result_dian(result: dict) -> dict:
    meta = _meta_dian_comun_desde_result_dian(result)
    meta["xml_base64"] = _texto_campo_dian(result.get("XmlBase64Bytes"))
    meta["error_messages"] = _mensajes_desde_error_message_dian(
        result.get("ErrorMessage")
    )
    return meta


def extraer_resultado_send_bill_dian(response_obj: dict | None) -> Optional[dict]:
    """Extrae el resultado DIAN de un envío de factura (SendBillSync).

    Incluye mensajes de ErrorMessage, XmlBase64Bytes y XmlDocumentKey.
    """
    if not isinstance(response_obj, dict):
        return None

    result = _nodo_send_bill_sync_result(response_obj)
    if result is None:
        return None

    return _meta_send_bill_desde_result_dian(result)


def _regla_90_xml_embebido_validado(meta: dict) -> bool:
    xml_base64 = meta.get("xml_base64")
    if not xml_base64:
        return False
    try:
        xml_text = base64.b64decode(xml_base64).decode("utf-8")
        return _xml_application_response_documento_validado(xml_text)
    except (ValueError, UnicodeDecodeError, TypeError):
        return False


def _regla_90_cufe_coincide_xml_key(response_obj: dict, meta: dict) -> bool:
    cufe = (
        str(response_obj.get("cufe") or response_obj.get("CUFE") or "").strip().lower()
    )
    xml_key = str(meta.get("xml_document_key") or "").strip().lower()
    return bool(cufe and xml_key and cufe == xml_key)


def _es_dian_regla_90_ya_validado_desde_meta(
    response_obj: dict,
    meta: Optional[dict],
) -> bool:
    if not meta or meta.get("autorizada"):
        return False
    error_messages = meta.get("error_messages") or []
    if not _mensajes_contienen_regla_90(error_messages):
        return False
    if _regla_90_xml_embebido_validado(meta):
        return True
    return _regla_90_cufe_coincide_xml_key(response_obj, meta)


def es_dian_regla_90_documento_ya_validado(response_obj: dict | None) -> bool:
    """True cuando DIAN responde regla 90 (documento ya procesado) pero el
    ApplicationResponse embebido confirma que el documento ya fue validado (02).

    Caso típico: reenvío del mismo CUFE/prefijo+número tras aceptación previa.
    """
    if not isinstance(response_obj, dict):
        return False
    meta = extraer_resultado_send_bill_dian(response_obj)
    return _es_dian_regla_90_ya_validado_desde_meta(response_obj, meta)


def es_dian_regla_90_nomina_ya_validado(response_obj: dict | None) -> bool:
    """
    Regla 90 en SendNominaSync (misma lógica que factura SendBillSync).
    """
    if not isinstance(response_obj, dict):
        return False
    meta = extraer_resultado_send_nomina_sync(response_obj)
    return _es_dian_regla_90_ya_validado_desde_meta(response_obj, meta)


def _send_bill_sync_result_desde_response(response_obj: dict) -> Optional[dict]:
    return _nodo_send_bill_sync_result(response_obj)


def _mensajes_desde_send_bill_error_message(error_message: Any) -> list[str]:
    return _mensajes_desde_error_message_dian(error_message)


def _mensajes_fallback_status_send_bill(result: dict) -> list[str]:
    for key in ("StatusDescription", "StatusMessage"):
        texto = _texto_campo_dian(result.get(key))
        if texto:
            return [texto]
    status_code = _texto_campo_dian(result.get("StatusCode"))
    if status_code:
        return [f"DIAN rechazó el documento (StatusCode {status_code})"]
    return []


def _mensajes_error_send_bill_result(result: dict) -> list[str]:
    messages = _mensajes_desde_send_bill_error_message(result.get("ErrorMessage"))
    if messages:
        return messages
    return _mensajes_fallback_status_send_bill(result)


def extraer_error_desde_response_dian(response_obj: dict) -> tuple[str, list[str]]:
    """Extrae mensajes de error desde la estructura ResponseDian (respuesta DIAN con
    SendBillSyncResponse.SendBillSyncResult.IsValid=false y ErrorMessage).

    response_obj puede ser request.data.get("response"). La ruta esperada es:
    ResponseDian.Envelope.Body.SendBillSyncResponse.SendBillSyncResult
    con IsValid="false" y ErrorMessage (array o {"string": array}).

    Si ErrorMessage viene vacío/nil, usa StatusDescription (y StatusMessage si
    tiene texto real). Devuelve (mensaje_legible_uniendo_todos, lista_de_mensajes).
    Si no hay error en esa estructura, devuelve ("", []).
    """
    if not response_obj or not isinstance(response_obj, dict):
        return ("", [])

    send_test_err = _extraer_error_send_test_set_async(response_obj)
    if send_test_err[0]:
        return send_test_err

    try:
        result = _send_bill_sync_result_desde_response(response_obj)
        if result is None:
            return ("", [])
        if result.get("IsValid") not in ("false", False):
            return ("", [])

        messages = _mensajes_error_send_bill_result(result)
        if not messages:
            return ("", [])
        return (" | ".join(messages), messages)
    except (TypeError, AttributeError, KeyError):
        return ("", [])


def _extraer_error_send_test_set_async(response_obj: dict) -> tuple[str, list[str]]:
    """
    Set de pruebas DIAN: SendTestSetAsyncResponse con Success=false en
    XmlParamsResponseTrackId (no usa SendBillSyncResult/IsValid).
    """
    if not response_obj or not isinstance(response_obj, dict):
        return ("", [])
    try:
        r = response_obj.get("ResponseDian") or {}
        if not isinstance(r, dict):
            return ("", [])
        body = (r.get("Envelope") or {}).get("Body") or {}
        if not isinstance(body, dict):
            return ("", [])
        send_test = body.get("SendTestSetAsyncResponse") or {}
        if not isinstance(send_test, dict):
            return ("", [])
        result = send_test.get("SendTestSetAsyncResult") or {}
        if not isinstance(result, dict):
            return ("", [])
        err_list = result.get("ErrorMessageList") or {}
        track = (
            err_list.get("XmlParamsResponseTrackId")
            if isinstance(err_list, dict)
            else None
        )
        if not isinstance(track, dict):
            return ("", [])
        success = track.get("Success")
        if success not in (False, "false", "False"):
            return ("", [])
        msg = _texto_campo_dian(track.get("ProcessedMessage"))
        if not msg:
            xml_name = _texto_campo_dian(track.get("XmlFileName"))
            msg = (
                f"DIAN rechazó documento del set de pruebas ({xml_name})"
                if xml_name
                else "DIAN rechazó el documento del set de pruebas"
            )
        return (msg, [msg])
    except (TypeError, AttributeError, KeyError):
        return ("", [])


def _parse_json_embebid_en_mensaje(message: str) -> Optional[dict]:
    """
    Apidian a veces concatena un error PHP con el JSON DIAN:
    ``Undefined offset: 0 {"Envelope":{...}}``.
    """
    if not (message or "").strip():
        return None
    raw = message.strip()
    idx = raw.find("{")
    if idx < 0:
        return None
    try:
        data = json.loads(raw[idx:])
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, TypeError):
        return None


def _nodo_send_event_update_status_result(obj: Any) -> Optional[dict]:
    """
    Localiza SendEventUpdateStatusResult en distintas formas de payload.
    """
    if not isinstance(obj, dict):
        return None
    return _nodo_result_dian_envelope(
        _candidatos_raiz_response_dian(obj),
        response_key="SendEventUpdateStatusResponse",
        result_key="SendEventUpdateStatusResult",
    )


def _send_event_result_desde_response_obj(response_obj: dict) -> Optional[dict]:
    result = _nodo_send_event_update_status_result(response_obj)
    if result is not None:
        return result
    msg = response_obj.get("message")
    if not isinstance(msg, str):
        return None
    embebido = _parse_json_embebid_en_mensaje(msg)
    if not embebido:
        return None
    return _nodo_send_event_update_status_result(embebido)


def extraer_resultado_send_event_dian(response_obj: dict | None) -> Optional[dict]:
    """Extrae el resultado DIAN de un envío de evento (SendEventUpdateStatus).

    Soporta:
    - ``ResponseDian.Envelope.Body.SendEventUpdateStatusResponse...``
    - Envelope en la raíz (JSON embebido en ``message`` tras fallo PHP de Apidian)
    """
    if not isinstance(response_obj, dict):
        return None

    result = _send_event_result_desde_response_obj(response_obj)
    if result is None:
        return None

    return _meta_send_event_desde_result_dian(result)


def _meta_send_event_desde_result_dian(result: dict) -> dict:
    return _meta_dian_comun_desde_result_dian(result)


def es_dian_send_event_autorizado(response_obj: dict | None) -> bool:
    """
    True si DIAN autorizó el evento aunque Faclatam/Apidian diga success=false.
    """
    meta = extraer_resultado_send_event_dian(response_obj)
    return bool(meta and meta.get("autorizada"))


def _mensajes_desde_valor_error_dian(valor: Any) -> list[str]:
    if isinstance(valor, list):
        return [str(m).strip() for m in valor if _texto_campo_dian(m)]
    texto = _texto_campo_dian(valor)
    return [texto] if texto else []


def _mensajes_desde_valores_dict_error_dian(error_message: dict) -> list[str]:
    messages: list[str] = []
    for v in error_message.values():
        messages.extend(_mensajes_desde_valor_error_dian(v))
    return messages


def _mensajes_desde_error_message_dict_dian(error_message: dict) -> list[str]:
    raw_list = error_message.get("string")
    if isinstance(raw_list, list):
        return [str(m).strip() for m in raw_list if _texto_campo_dian(m)]
    if isinstance(raw_list, str) and _texto_campo_dian(raw_list):
        return [raw_list.strip()]
    if error_message and set(error_message.keys()) > {"_attributes"}:
        return _mensajes_desde_valores_dict_error_dian(error_message)
    return []


def _mensajes_desde_error_message_dian(error_message: Any) -> list[str]:
    """
    Normaliza ErrorMessage DIAN (lista, {string: [...]}, dict suelto).
    """
    if isinstance(error_message, list):
        return [str(m).strip() for m in error_message if _texto_campo_dian(m)]
    if isinstance(error_message, dict):
        return _mensajes_desde_error_message_dict_dian(error_message)
    return []


def _texto_status_send_event_desde_claves(result: dict, meta: dict) -> str:
    for key in (
        "StatusDescription",
        "StatusMessage",
        "status_description",
        "status_message",
    ):
        texto = _texto_campo_dian(result.get(key) or meta.get(key))
        if texto:
            return texto
    return ""


def _mensajes_rechazo_send_event_desde_meta(result: dict, meta: dict) -> list[str]:
    messages = _mensajes_desde_error_message_dian(result.get("ErrorMessage"))
    if messages:
        return messages
    texto_status = _texto_status_send_event_desde_claves(result, meta)
    if texto_status:
        return [texto_status]
    status_code = meta.get("status_code") or ""
    if status_code:
        return [f"DIAN rechazó el evento (StatusCode {status_code})"]
    return []


def _mensajes_rechazo_send_event_response(
    response_obj: dict | None,
) -> list[str]:
    meta = extraer_resultado_send_event_dian(response_obj)
    if not meta or meta.get("autorizada"):
        return []
    result = meta.get("result") if isinstance(meta.get("result"), dict) else {}
    return _mensajes_rechazo_send_event_desde_meta(result, meta)


def extraer_mensajes_error_send_event(
    response_obj: dict | None,
) -> tuple[str, list[str]]:
    """Extrae mensajes de rechazo DIAN en envío de eventos (SendEventUpdateStatus).

    Faclatam a menudo responde ``success: true`` ("ApplicationResponse generada") aunque
    ``IsValid=false`` / StatusCode 99. Esta función mira solo DIAN.
    """
    messages = _mensajes_rechazo_send_event_response(response_obj)
    if not messages:
        return ("", [])
    return (" | ".join(messages), messages)


def _chunks_claves_texto_parte_tacita(parte: dict) -> list[str]:
    return [
        str(parte.get(key) or "")
        for key in (
            "message",
            "status_message",
            "status_description",
            "StatusMessage",
            "StatusDescription",
        )
    ]


def _chunks_error_message_parte_tacita(parte: dict) -> list[str]:
    err = parte.get("ErrorMessage") or parte.get("errors")
    if err is None:
        return []
    return [str(err)] + _mensajes_desde_error_message_dian(err)


def _chunks_result_parte_tacita(parte: dict) -> list[str]:
    result = parte.get("result")
    if not isinstance(result, dict):
        return []
    chunks = [
        str(result.get("StatusMessage") or ""),
        str(result.get("StatusDescription") or ""),
    ]
    err_result = result.get("ErrorMessage")
    if err_result is not None:
        chunks.append(str(err_result))
        chunks.extend(_mensajes_desde_error_message_dian(err_result))
    return chunks


def _chunks_response_dian_parte_tacita(parte: dict) -> list[str]:
    if not isinstance(parte.get("ResponseDian"), dict):
        return []
    meta = extraer_resultado_send_event_dian(parte)
    if not meta:
        return []
    chunks = [
        str(meta.get("status_message") or ""),
        str(meta.get("status_description") or ""),
    ]
    result_meta = meta.get("result") or {}
    if isinstance(result_meta, dict):
        chunks.extend(
            _mensajes_desde_error_message_dian(result_meta.get("ErrorMessage"))
        )
    return chunks


def _chunks_parte_dict_plazo_tacita(parte: dict) -> list[str]:
    chunks: list[str] = []
    chunks.extend(_chunks_claves_texto_parte_tacita(parte))
    chunks.extend(_chunks_error_message_parte_tacita(parte))
    chunks.extend(_chunks_result_parte_tacita(parte))
    chunks.extend(_chunks_response_dian_parte_tacita(parte))
    return chunks


def _texto_para_detectar_plazo_tacita(*partes: Any) -> str:
    chunks: list[str] = []
    for parte in partes:
        if parte is None:
            continue
        if isinstance(parte, dict):
            chunks.extend(_chunks_parte_dict_plazo_tacita(parte))
        else:
            chunks.append(str(parte))
    return " ".join(chunks).lower()


def es_error_plazo_aceptacion_tacita(*textos: Any) -> bool:
    """
    Detecta rechazo DIAN/Faclatam por plazo de aceptación tácita (aún no transcurren los
    3 días hábiles).
    """
    t = _texto_para_detectar_plazo_tacita(*textos)
    if not t:
        return False

    # Código DIAN explícito (DC24e)
    if "dc24e" in t:
        return True

    return _menciona_dias_habiles_tacita(t) and _menciona_contexto_plazo_tacita(t)


def _menciona_dias_habiles_tacita(texto: str) -> bool:
    frases = (
        "día hábil",
        "dias habil",
        "días hábil",
        "dias hábil",
        "días hábiles",
        "dias habiles",
        "3 día",
        "3 dia",
        "tres día",
        "tres dia",
    )
    return any(frase in texto for frase in frases)


def _menciona_contexto_plazo_tacita(texto: str) -> bool:
    frases = (
        "tácita",
        "tacita",
        "plazo",
        "transcurr",
        "recibo del bien",
        "recibo bien",
        "application response",
        "applicationresponse",
        "antes de los 3",
        "antes de los tres",
    )
    return any(frase in texto for frase in frases)


def mensaje_usuario_plazo_aceptacion_tacita() -> str:
    from ewoa.inventory.constants.evento_documento_electronico_constants import (
        MENSAJE_PLAZO_ACEPTACION_TACITA,
    )

    return MENSAJE_PLAZO_ACEPTACION_TACITA
