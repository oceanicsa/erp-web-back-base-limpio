"""
Lambda que consume la cola SQS de peticiones Faclatam (faclatam-request-queue),
llama a la API de Faclatam y, al terminar (éxito o tras agotar intentos), hace
POST directo al ERP al endpoint de callback con header X-Faclatam-Token.

Event source: SQS faclatam-request-queue (batch size recomendado: 1).

Cada mensaje puede incluir "method" (GET, POST, PUT, PATCH, DELETE); si no viene, se usa POST.
- "use_url" (bool, default true): si true, URL = FACLATAM_API_URL + FACLATAM_API_BASE_PATH + endpoint.
  Si false, URL = FACLATAM_API_URL + endpoint (se usa siempre FACLATAM_API_URL; no se concatena base path).

Comportamiento reintentos:
- La Lambda espera la respuesta de Faclatam (bloqueante, hasta FACLATAM_TIMEOUT_SECONDS).
- Si Faclatam responde OK → POST al ERP (callback) y el mensaje se elimina de SQS.
- Si Faclatam responde HTTP 4xx/5xx pero el body es JSON con success=false (ej. certificado
  expirado), se trata como respuesta terminal: POST al ERP con response + estado ERROR y se
  elimina el mensaje de SQS (no reintenta; reintentar no corrige el error de negocio).
- Si hay error/timeout y receive_count < FACLATAM_MAX_ATTEMPTS → batchItemFailures;
  SQS no borra el mensaje y lo volverá a entregar tras el visibility timeout.
- Si se agotan los intentos → POST al ERP con estado ERROR/TIMEOUT y se elimina el mensaje.

Requisito: visibility timeout de la cola >= timeout de la Lambda (ej. 120s) y
timeout de la Lambda >= FACLATAM_TIMEOUT_SECONDS.

Variables de entorno:
- FACLATAM_API_URL: URL base de la API de Faclatam
- FACLATAM_API_KEY: Bearer token para Authorization
- FACLATAM_API_BASE_PATH: Ruta base (default /api/ubl2.1)
- FACLATAM_ID_SOFTWARE, FACLATAM_ENVIAR_PAYLOAD_COMPLETO, FACLATAM_TIMEOUT_SECONDS
- ERP_CALLBACK_URL: URL del callback del ERP (ej. http://api.oceanicunno.com:8085/api/faclatam/callback/)
  Fallback si el mensaje no trae callback_url.
- FACLATAM_CALLBACK_TOKEN: Token para X-Faclatam-Token en el callback al ERP (siempre el de env, no el del mensaje)
- FACLATAM_MAX_ATTEMPTS: Intentos máximos antes de notificar error (default 5)
- CALLBACK_MAX_RETRIES: Reintentos del POST al callback del ERP (default 5)
- CALLBACK_RETRY_DELAY_SEC: Segundos de espera entre reintentos del callback (default 5.0)
"""

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

_CONFIG_EMPRESA_ENDPOINT_RE = re.compile(r"^config/\d+/\d+$")

# Print para ver en CloudWatch que este código está desplegado (no depende de logging)
print("faclatam_request_processor: modulo cargado")

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Constantes desde env
FACLATAM_API_URL = (os.environ.get("FACLATAM_API_URL") or "").rstrip("/")
FACLATAM_API_KEY = os.environ.get("FACLATAM_API_KEY") or ""
FACLATAM_API_BASE_PATH = (
    os.environ.get("FACLATAM_API_BASE_PATH") or "/api/ubl2.1"
).strip()
if not FACLATAM_API_BASE_PATH.startswith("/"):
    FACLATAM_API_BASE_PATH = "/" + FACLATAM_API_BASE_PATH
FACLATAM_ID_SOFTWARE = os.environ.get("FACLATAM_ID_SOFTWARE") or ""
FACLATAM_ENVIAR_PAYLOAD_COMPLETO = (
    os.environ.get("FACLATAM_ENVIAR_PAYLOAD_COMPLETO", "").lower() == "true"
)
FACLATAM_TIMEOUT_SECONDS = int(os.environ.get("FACLATAM_TIMEOUT_SECONDS", "60"))
ERP_CALLBACK_URL = (os.environ.get("ERP_CALLBACK_URL") or "").strip()
FACLATAM_CALLBACK_TOKEN = (os.environ.get("FACLATAM_CALLBACK_TOKEN") or "").strip()
FACLATAM_MAX_ATTEMPTS = int(os.environ.get("FACLATAM_MAX_ATTEMPTS", "5"))
CALLBACK_HTTP_TIMEOUT = int(os.environ.get("CALLBACK_HTTP_TIMEOUT", "30"))
CALLBACK_MAX_RETRIES = int(os.environ.get("CALLBACK_MAX_RETRIES", "5"))
CALLBACK_RETRY_DELAY_SEC = float(os.environ.get("CALLBACK_RETRY_DELAY_SEC", "5.0"))
DEFAULT_ENDPOINT_SUFFIX = "numbering-range"


def _response_from_http_error_body(
    body_text: str, http_code: int = 0
) -> Optional[Dict[str, Any]]:
    """
    Si Faclatam devuelve error HTTP con JSON { "success": false, "message": ... },
    devuelve ese dict para enviarlo al ERP como 'response' (mismo contrato que HTTP 200).
    En 5xx con solo {"message": "..."} (Laravel genérico), también se notifica al ERP.
    """
    if not (body_text or "").strip():
        return None
    try:
        data = json.loads(body_text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("success") is False:
        return data
    if http_code >= 500:
        msg = (data.get("message") or data.get("error") or "").strip()
        if msg:
            return {"success": False, "message": msg}
    return None


def _get_receive_count(record: Dict) -> int:
    """Número de veces que SQS ha entregado este mensaje (1-based)."""
    attrs = record.get("attributes") or record.get("Attributes") or {}
    return int(
        attrs.get("ApproximateReceiveCount", attrs.get("approximateReceiveCount", "1"))
    )


def _build_api_url(endpoint_suffix: str) -> str:
    """URL completa: FACLATAM_API_URL + base path + suffix."""
    suffix = (endpoint_suffix or "").strip() or DEFAULT_ENDPOINT_SUFFIX
    path = f"{FACLATAM_API_BASE_PATH.rstrip('/')}/{suffix}"
    return f"{FACLATAM_API_URL}{path}"


def _resolve_request_url(endpoint_value: str, use_base_path: bool) -> str:
    """
    Resuelve la URL final de la petición a Faclatam.
    Siempre se usa FACLATAM_API_URL como base.
    - use_base_path True (use_url true): FACLATAM_API_URL + FACLATAM_API_BASE_PATH + endpoint.
    - use_base_path False (use_url false): FACLATAM_API_URL + endpoint (sin base path).
    """
    endpoint = (endpoint_value or "").strip()
    if use_base_path:
        return _build_api_url(endpoint_value)
    # Sin base path: FACLATAM_API_URL + endpoint (endpoint = path relativo, ej. /api/v2/invoice)
    if not endpoint:
        return _build_api_url(DEFAULT_ENDPOINT_SUFFIX)
    base = FACLATAM_API_URL.rstrip("/")
    path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
    return f"{base}{path}"


def _endpoint_requiere_token_empresa(endpoint_suffix: str) -> bool:
    """config/{nit}/{dv} puede usar API key global; el resto de config/* requiere token empresa."""
    ep = (endpoint_suffix or "").strip().lstrip("/")
    if not ep.startswith("config/"):
        return False
    return _CONFIG_EMPRESA_ENDPOINT_RE.match(ep) is None


def _build_api_body(payload: Dict) -> Dict:
    """
    Body para la petición a Faclatam.
    El IDSoftware del mensaje (enviado por el ERP desde ConfiguracionGeneral de la empresa)
    tiene prioridad sobre la variable de entorno FACLATAM_ID_SOFTWARE.
    """
    id_software_del_mensaje = (payload or {}).get("IDSoftware")
    id_software = (id_software_del_mensaje or "").strip() or FACLATAM_ID_SOFTWARE or ""

    if FACLATAM_ENVIAR_PAYLOAD_COMPLETO:
        body = dict(payload) if payload else {}
        if id_software:
            body["IDSoftware"] = id_software
        return body
    return {"IDSoftware": id_software} if id_software else (payload or {})


# Métodos HTTP que envían body; el resto (GET, DELETE) no llevan body.
_METODOS_CON_BODY = frozenset({"POST", "PUT", "PATCH"})


def _llamar_api_faclatam(
    payload: Dict,
    endpoint_suffix: str,
    method: str = "POST",
    api_token: Optional[str] = None,
    use_base_path: bool = True,
) -> Dict:
    """
    Llama a la API de Faclatam con el método HTTP indicado (GET, POST, PUT, DELETE).
    Si el mensaje trae token (callback_token del ERP), se usa como Bearer y no se usa FACLATAM_API_KEY.
    use_base_path: si True, URL = FACLATAM_API_URL + FACLATAM_API_BASE_PATH + endpoint;
    si False, endpoint se usa como URL completa (use_url false en el mensaje).
    Lanza urllib.error.HTTPError o urllib.error.URLError en caso de error o timeout.
    """
    method = (method or "POST").strip().upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        method = "POST"

    ep_norm = (endpoint_suffix or "").strip().lstrip("/")
    if _endpoint_requiere_token_empresa(ep_norm) and not (api_token or "").strip():
        raise ValueError(
            f"Endpoint {endpoint_suffix} requiere callback_token de empresa; "
            "no se permite FACLATAM_API_KEY global."
        )

    # Si el ERP envió token en el mensaje, usarlo para Faclatam; si no, usar variable de entorno
    bearer = (api_token or FACLATAM_API_KEY or "").strip()
    token_origen = (
        "mensaje (callback_token)"
        if api_token and api_token.strip()
        else "env (FACLATAM_API_KEY)"
    )
    if not bearer:
        logger.warning(
            "No hay token para Faclatam: ni en mensaje ni FACLATAM_API_KEY en env"
        )
    else:
        logger.info(
            "Faclatam token en uso: origen=%s, token=%s",
            token_origen,
            bearer,
        )
    url = _resolve_request_url(endpoint_suffix, use_base_path)
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {bearer}",
        "User-Agent": "ERP-Faclatam-Lambda/1.0",
    }

    if method in _METODOS_CON_BODY:
        body = _build_api_body(payload)
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        logger.info(
            "Petición a Faclatam: method=%s url=%s headers=%s body=%s",
            method,
            url,
            dict(headers),
            body,
        )
    else:
        req = urllib.request.Request(url, data=None, headers=headers, method=method)
        logger.info(
            "Petición a Faclatam: method=%s url=%s headers=%s (sin body)",
            method,
            url,
            dict(headers),
        )

    with urllib.request.urlopen(req, timeout=FACLATAM_TIMEOUT_SECONDS) as resp:
        resp_data = resp.read().decode("utf-8")
        result = json.loads(resp_data) if resp_data else {}

    if isinstance(result, dict) and result.get("success") is False:
        msg = result.get("message", result.get("error", "API devolvió success=false"))
        logger.info(
            "Faclatam respondió success=false; se envía al callback y se da por terminada la cola: %s",
            msg,
        )
    return result


def _enviar_callback_al_erp(callback_body: Dict) -> bool:
    """
    Hace POST al ERP al endpoint de callback con el body (sqs_message_id, response, etc.)
    y header X-Faclatam-Token. Siempre usa FACLATAM_CALLBACK_TOKEN de variables de entorno
    del Lambda (no se usa token del mensaje para el callback).
    Usa callback_url del mensaje o ERP_CALLBACK_URL de env.
    Returns True si el POST fue exitoso (2xx), False si falló (para reintentar el mensaje).
    """
    url = (callback_body.get("callback_url") or ERP_CALLBACK_URL or "").strip()
    if not url:
        logger.error("No hay callback_url en el mensaje ni ERP_CALLBACK_URL en env")
        return False
    token_to_use = (FACLATAM_CALLBACK_TOKEN or "").strip()
    if not token_to_use:
        logger.error("No hay FACLATAM_CALLBACK_TOKEN configurado en env del Lambda")
        return False

    # Log del body que se envía al callback (para debug en CloudWatch)
    body_json = json.dumps(callback_body, ensure_ascii=False)
    logger.info(
        "Callback body a enviar (url=%s): %s",
        url,
        body_json[:3500] + ("..." if len(body_json) > 3500 else ""),
    )

    data = body_json.encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "X-Faclatam-Token": token_to_use,
        },
        method="POST",
    )
    last_error = None
    for intento in range(1, CALLBACK_MAX_RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=CALLBACK_HTTP_TIMEOUT) as resp:
                status = resp.getcode()
                logger.info(
                    "Callback POST %s -> %s, sqs_message_id=%s (intento %s)",
                    url,
                    status,
                    callback_body.get("sqs_message_id"),
                    intento,
                )
                return 200 <= status < 300
        except urllib.error.HTTPError as e:
            logger.error(
                "Callback HTTP error: %s %s, body: %s (intento %s)",
                e.code,
                e.reason,
                e.read().decode("utf-8")[:300],
                intento,
            )
            last_error = e
            if intento < CALLBACK_MAX_RETRIES:
                time.sleep(CALLBACK_RETRY_DELAY_SEC)
            else:
                return False
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_error = e
            logger.warning(
                "Callback URLError/OSError (intento %s/%s): %s",
                intento,
                CALLBACK_MAX_RETRIES,
                e.reason if hasattr(e, "reason") else str(e),
            )
            if intento < CALLBACK_MAX_RETRIES:
                time.sleep(CALLBACK_RETRY_DELAY_SEC)
            else:
                logger.error(
                    "Callback falló tras %s intentos: %s",
                    CALLBACK_MAX_RETRIES,
                    last_error,
                )
                return False
    return False


def _get_record_body(record: Dict) -> str:
    """SQS envía 'body' o 'Body'; normalizamos."""
    return record.get("body") or record.get("Body") or "{}"


def _get_record_message_id(record: Dict) -> str:
    """SQS envía 'messageId' o 'MessageId'."""
    return record.get("messageId") or record.get("MessageId") or ""


def _procesar_un_mensaje(record: Dict) -> bool:
    """
    Procesa un mensaje de la cola request.
    Returns True si el mensaje debe eliminarse (éxito o ya notificado error);
    False si debe reintentarse (devolver batchItemFailures).
    """
    message_id = _get_record_message_id(record)
    body_str = _get_record_body(record)
    try:
        body = json.loads(body_str) if isinstance(body_str, str) else body_str
    except json.JSONDecodeError as e:
        logger.error("Body JSON inválido: %s", e)
        return True  # Ack para no reintentar mensaje mal formado

    peticion_id = body.get("peticion_id")
    payload = body.get("payload")
    company_id = body.get("company_id")  # Incluir company_id del mensaje original
    endpoint_suffix = (body.get("endpoint") or "").strip() or DEFAULT_ENDPOINT_SUFFIX
    # use_url true (default): URL = base + base_path + endpoint. use_url false: endpoint = URL completa.
    use_url_raw = body.get("use_url", True)
    if isinstance(use_url_raw, bool):
        use_base_path = use_url_raw
    else:
        use_base_path = str(use_url_raw).strip().lower() not in ("false", "0", "no")
    callback_url = (body.get("callback_url") or "").strip() or None
    # Token de la empresa: si viene en el mensaje, la Lambda usa ese para X-Faclatam-Token; si no, el de env
    callback_token_raw = body.get("callback_token") or body.get(
        "faclatam_callback_token"
    )
    callback_token = (callback_token_raw or "").strip() or None
    logger.info(
        "callback_token en mensaje: %s (solo se usa para Bearer en llamada a Faclatam; callback al ERP usa FACLATAM_CALLBACK_TOKEN de env)",
        "sí" if callback_token else "no",
    )
    method = (body.get("method") or "POST").strip().upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        method = "POST"

    if not peticion_id:
        logger.error("Mensaje sin peticion_id")
        return True

    receive_count = _get_receive_count(record)
    sqs_message_id = message_id  # El ERP guarda este mismo ID en FaclatamPeticion

    url_final = _resolve_request_url(endpoint_suffix, use_base_path)
    logger.info(
        "Procesando peticion_id=%s company_id=%s endpoint=%s use_base_path=%s method=%s url=%s",
        peticion_id,
        company_id,
        endpoint_suffix,
        use_base_path,
        method,
        url_final,
    )

    # Construir body para callback (común a éxito y error). company_id es requerido por el ERP.
    callback_body: Dict[str, Any] = {
        "sqs_message_id": sqs_message_id,
    }
    # Incluir company_id siempre que venga en la cola (incluye 0; si falta, el ERP devolverá 400)
    if company_id is not None:
        try:
            callback_body["company_id"] = int(company_id)
        except (TypeError, ValueError):
            callback_body["company_id"] = company_id
    if callback_url:
        callback_body["callback_url"] = callback_url

    try:
        respuesta = _llamar_api_faclatam(
            payload or {},
            endpoint_suffix,
            method,
            api_token=callback_token,
            use_base_path=use_base_path,
        )
        callback_body["response"] = respuesta
        if not _enviar_callback_al_erp(callback_body):
            return False  # Reintentar mensaje si el POST al ERP falló
        logger.info("Petición %s procesada OK, callback al ERP enviado", peticion_id)
        return True

    except urllib.error.HTTPError as e:
        error_msg = f"HTTP {e.code}: {e.reason}"
        err_body = ""
        try:
            err_body = e.read().decode("utf-8")
        except Exception:
            pass
        if err_body:
            error_msg = f"{error_msg} | Body: {err_body[:500]}"

        faclatam_err = _response_from_http_error_body(err_body, e.code)
        if faclatam_err is not None:
            callback_body["response"] = faclatam_err
            callback_body["estado"] = "ERROR"
            msg = (
                (faclatam_err.get("message") or faclatam_err.get("error") or "")
                .strip()
            )
            callback_body["error_mensaje"] = msg or error_msg
            logger.info(
                "Petición %s HTTP %s con success=false en body; callback al ERP y ack SQS "
                "(sin reintentos cola): %s",
                peticion_id,
                e.code,
                callback_body["error_mensaje"],
            )
            if not _enviar_callback_al_erp(callback_body):
                return False
            return True

        logger.warning("Petición %s HTTP error: %s", peticion_id, error_msg)
        if receive_count >= FACLATAM_MAX_ATTEMPTS:
            callback_body["estado"] = "ERROR"
            callback_body["error_mensaje"] = error_msg
            if not _enviar_callback_al_erp(callback_body):
                return False
            return True
        logger.info(
            "Petición %s reintento programado (intento %s/%s); mensaje visible tras visibility timeout",
            peticion_id,
            receive_count,
            FACLATAM_MAX_ATTEMPTS,
        )
        return False

    except urllib.error.URLError as e:
        error_msg = str(e.reason) if getattr(e, "reason", None) else str(e)
        logger.warning("Petición %s URLError: %s", peticion_id, error_msg)
        if receive_count >= FACLATAM_MAX_ATTEMPTS:
            callback_body["estado"] = "ERROR"
            callback_body["error_mensaje"] = error_msg
            if not _enviar_callback_al_erp(callback_body):
                return False
            return True
        logger.info(
            "Petición %s reintento programado (intento %s/%s)",
            peticion_id,
            receive_count,
            FACLATAM_MAX_ATTEMPTS,
        )
        return False

    except (OSError, TimeoutError) as e:
        # Timeout u otro error de red
        error_msg = str(e)
        logger.warning("Petición %s error: %s", peticion_id, error_msg)
        if receive_count >= FACLATAM_MAX_ATTEMPTS:
            callback_body["estado"] = (
                "TIMEOUT" if "timeout" in error_msg.lower() else "ERROR"
            )
            callback_body["error_mensaje"] = error_msg
            if not _enviar_callback_al_erp(callback_body):
                return False
            return True
        logger.info(
            "Petición %s reintento programado (intento %s/%s); mensaje visible tras visibility timeout",
            peticion_id,
            receive_count,
            FACLATAM_MAX_ATTEMPTS,
        )
        return False

    except Exception as e:
        # Cualquier otro error (ej. JSON, lógica)
        error_msg = str(e)
        logger.warning("Petición %s error inesperado: %s", peticion_id, error_msg)
        if receive_count >= FACLATAM_MAX_ATTEMPTS:
            callback_body["estado"] = "ERROR"
            callback_body["error_mensaje"] = error_msg
            if not _enviar_callback_al_erp(callback_body):
                return False
            return True
        logger.info(
            "Petición %s reintento programado (intento %s/%s)",
            peticion_id,
            receive_count,
            FACLATAM_MAX_ATTEMPTS,
        )
        return False


def lambda_handler(event: Dict, context: Any) -> Dict:
    """
    Invocada por SQS (faclatam-request-queue).
    Por cada mensaje: llama a Faclatam; si éxito o tras max intentos envía a callback queue.
    Devuelve batchItemFailures para los mensajes que deben reintentarse.
    """
    # Primera línea: si ves "FACLATAM_LAMBDA_HANDLER_OK" en CloudWatch, este código sí corre
    print(">>> FACLATAM_LAMBDA_HANDLER_OK <<<")
    print("lambda_handler started")
    if not isinstance(event, dict):
        print("ERROR: event no es dict, type=%s" % type(event).__name__)
        raise ValueError("event debe ser dict")
    # SQS puede enviar "Records" o "records"
    records = event.get("Records") or event.get("records") or []
    print("Event keys: %s, num Records: %s" % (list(event.keys()), len(records)))
    logger.info("Event keys: %s, num Records: %s", list(event.keys()), len(records))

    if not FACLATAM_API_URL or not FACLATAM_API_KEY:
        logger.error("FACLATAM_API_URL y FACLATAM_API_KEY son requeridos")
        raise ValueError("Configuración incompleta")

    if not records:
        logger.warning("No hay Records en el evento; nada que procesar")
        return {"statusCode": 200}

    failures = []

    for record in records:
        mid = _get_record_message_id(record)
        try:
            debe_eliminar = _procesar_un_mensaje(record)
            if not debe_eliminar:
                failures.append(mid)
        except Exception as e:
            logger.exception("Error procesando mensaje %s: %s", mid, e)
            failures.append(mid)

    if failures:
        return {"batchItemFailures": [{"itemIdentifier": mid} for mid in failures]}
    return {"statusCode": 200}
