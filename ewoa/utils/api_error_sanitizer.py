"""
Sanitiza respuestas de error API antes de enviarlas al cliente.

Solo se exponen mensajes con formato de negocio (code + message + errors[]).
Cualquier error técnico, 500 o payload inválido se reemplaza por un mensaje genérico.
Opcionalmente se incluye ``error_tecnico`` para soporte (DEBUG, staff o env).
"""

from __future__ import annotations

import json
import re
from typing import Any

from django.conf import settings
from django.http import HttpResponse

GENERIC_USER_MESSAGE = (
    "Estamos presentando inconvenientes. Intente nuevamente o contacte a soporte."
)
GENERIC_USER_SOLUTION = (
    "Si el problema persiste, contacte al administrador o soporte técnico."
)

MAX_TECHNICAL_ERROR_LEN = 4000

# Códigos de módulo (TIPITR_007, AUTH_001, PUC_006, …)
_BUSINESS_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")
# Códigos de validación DRF/Django normalizados por el API (invalid, required, …)
_VALIDATION_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")

_TECHNICAL_MARKERS = (
    "errordetail",
    "object has no attribute",
    "internal server error",
    "traceback (most recent call last)",
    "traceback",
    "doesnotexist",
    "integrityerror",
    "operationalerror",
    "typeerror",
    "valueerror",
    "keyerror",
    "attributeerror",
    "importerror",
    "modulenotfounderror",
    "nonetype",
    "exception value:",
    "<!doctype",
    "<html",
    "module '",
    ' file "',
    "line ",
    "syntaxerror",
    "nameerror",
    "programmingerror",
    "column ",
)

# PostgreSQL / Django ORM — not mensajes de negocio traducidos al inglés.
_DB_DOES_NOT_EXIST_RES = (
    re.compile(r"matching query does not exist", re.I),
    re.compile(r'relation "[^"]+" does not exist', re.I),
    re.compile(r'column "[^"]+" does not exist', re.I),
    re.compile(r"column \S+\.\S+ does not exist", re.I),
    re.compile(r'database "[^"]+" does not exist', re.I),
    re.compile(r"type \S+ does not exist", re.I),
    re.compile(r'schema "[^"]+" does not exist', re.I),
    re.compile(r'sequence "[^"]+" does not exist', re.I),
    re.compile(r'role "[^"]+" does not exist', re.I),
    re.compile(r"function .+ does not exist", re.I),
)


def _looks_like_db_does_not_exist(text: str) -> bool:
    return any(pattern.search(text) for pattern in _DB_DOES_NOT_EXIST_RES)


def is_api_request_path(path: str) -> bool:
    return (path or "").startswith("/api/")


def is_technical_text(value: str) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return False
    if any(marker in text for marker in _TECHNICAL_MARKERS):
        return True
    return _looks_like_db_does_not_exist(text)


def should_expose_technical_errors(request=None) -> bool:
    """True si la respuesta puede incluir ``error_tecnico`` (soporte / depuración)."""
    if getattr(settings, "DEBUG", False):
        return True
    if getattr(settings, "API_EXPOSE_TECHNICAL_ERRORS", False):
        return True
    if request is None:
        return False
    user = getattr(request, "user", None)
    if user is None:
        return False
    if getattr(user, "is_superuser", False) or getattr(user, "is_staff", False):
        return True
    return False


def _truncate_technical_error(value: str) -> str:
    text = (value or "").strip()
    if len(text) <= MAX_TECHNICAL_ERROR_LEN:
        return text
    return text[: MAX_TECHNICAL_ERROR_LEN - 3] + "..."


def extract_technical_error_from_payload(data: Any) -> str | None:
    """Extrae detalle técnico de payloads antes de sanitizar (error, detail, etc.)."""
    if not isinstance(data, dict):
        return None

    for key in ("error_tecnico", "error", "detail", "exception", "traceback"):
        raw = data.get(key)
        if raw is None:
            continue
        text = str(raw).strip()
        if text:
            return _truncate_technical_error(text)

    errors = data.get("errors")
    if isinstance(errors, list):
        for item in errors:
            if not isinstance(item, dict):
                continue
            for key in ("error_tecnico", "message", "detail"):
                raw = item.get(key)
                if raw is None:
                    continue
                text = str(raw).strip()
                if text and is_technical_text(text):
                    return _truncate_technical_error(text)

    message = data.get("message")
    if isinstance(message, str) and is_technical_text(message):
        return _truncate_technical_error(message)

    return None


def is_allowed_error_code(code: Any) -> bool:
    if not isinstance(code, str) or not code.strip():
        return False
    return bool(_BUSINESS_CODE_RE.match(code) or _VALIDATION_CODE_RE.match(code))


def build_generic_error_payload(
    *,
    status_code: int = 500,
    technical_error: str | None = None,
    expose_technical: bool = False,
) -> dict[str, Any]:
    code = "SYS_500" if status_code >= 500 else "SYS_0001"
    payload: dict[str, Any] = {
        "message": GENERIC_USER_MESSAGE,
        "errors": [
            {
                "code": code,
                "message": GENERIC_USER_MESSAGE,
                "solution": GENERIC_USER_SOLUTION,
                "field": None,
            }
        ],
    }
    if expose_technical and technical_error:
        payload["error_tecnico"] = _truncate_technical_error(technical_error)
    return payload


def _errors_list_is_safe(errors: Any) -> bool:
    if not isinstance(errors, list) or not errors:
        return False
    for item in errors:
        if not isinstance(item, dict):
            return False
        if not is_allowed_error_code(item.get("code")):
            return False
        message = item.get("message")
        if not isinstance(message, str) or not message.strip():
            return False
        if is_technical_text(message):
            return False
        solution = item.get("solution")
        if solution is not None and is_technical_text(str(solution)):
            return False
    return True


def _is_drf_field_error_value(value: Any) -> bool:
    """Valor típico de ValidationError DRF: lista de mensajes o dict anidado."""
    if isinstance(value, list):
        if not value:
            return False
        return all(
            isinstance(item, str)
            or (hasattr(item, "string") and isinstance(str(item), str))
            or isinstance(item, dict)
            for item in value
        )
    if isinstance(value, dict):
        return (
            all(_is_drf_field_error_value(v) for v in value.values())
            if value
            else False
        )
    if isinstance(value, str):
        return bool(value.strip()) and not is_technical_text(value)
    if hasattr(value, "string"):
        text = str(value)
        return bool(text.strip()) and not is_technical_text(text)
    return False


def _is_drf_serializer_validation_payload(data: dict[str, Any]) -> bool:
    """
    Formato clásico DRF: {campo: [mensajes], ...} / non_field_errors.
    No exige el envelope {message, errors[]} del API de negocio.
    """
    if not data:
        return False
    reserved = {
        "message",
        "errors",
        "code",
        "status",
        "is_plan_error",
        "es_activacion_inicial",
        "error_tecnico",
    }
    # Si trae envelope de negocio, no es el formato crudo de serializer.
    if "errors" in data and isinstance(data.get("errors"), list):
        return False
    if not any(key not in reserved for key in data):
        # Solo keys reservadas sin campos → no es serializer field error
        if "detail" in data:
            detail = data["detail"]
            return (
                isinstance(detail, str)
                and bool(detail.strip())
                and not is_technical_text(detail)
            )
        return False
    for key, value in data.items():
        if key in reserved:
            continue
        if not _is_drf_field_error_value(value):
            return False
    return True


def is_safe_client_error_payload(data: Any, *, status_code: int) -> bool:
    """True si el cuerpo puede mostrarse al usuario final sin riesgo."""
    if status_code >= 500:
        return False
    if not isinstance(data, dict):
        return False

    if _is_drf_serializer_validation_payload(data):
        # Evitar marcar seguro si el dump completo es técnico.
        dumped = json.dumps(data, ensure_ascii=False, default=str)
        return not is_technical_text(dumped)

    # Envelope de negocio { message, errors[] } (+ field_errors u otros metadatos).
    errors = data.get("errors")
    if _errors_list_is_safe(errors):
        return True

    if is_technical_text(json.dumps(data, ensure_ascii=False, default=str)):
        return False

    if data.get("is_plan_error") is True:
        return _errors_list_is_safe(data.get("errors"))

    message = data.get("message") or data.get("detail")
    code = data.get("code")
    if (
        is_allowed_error_code(code)
        and isinstance(message, str)
        and message.strip()
        and not is_technical_text(message)
    ):
        allowed_keys = {
            "message",
            "detail",
            "code",
            "status",
            "errors",
            "is_plan_error",
            "es_activacion_inicial",
            "error_tecnico",
        }
        if set(data.keys()).issubset(allowed_keys):
            return True

    # Respuesta legacy: solo message/detail legible, sin otros campos sospechosos.
    if isinstance(message, str) and message.strip() and not is_technical_text(message):
        if set(data.keys()).issubset(
            {
                "message",
                "detail",
                "code",
                "status",
                "es_activacion_inicial",
                "error_tecnico",
            }
        ):
            return True

    return False


def sanitize_api_error_payload(
    data: Any,
    *,
    status_code: int,
    technical_error: str | None = None,
    expose_technical: bool = False,
) -> dict[str, Any]:
    """Devuelve payload seguro para el cliente."""
    if isinstance(data, dict) and is_safe_client_error_payload(
        data, status_code=status_code
    ):
        return data

    merged_technical = technical_error or extract_technical_error_from_payload(data)
    return build_generic_error_payload(
        status_code=status_code,
        technical_error=merged_technical,
        expose_technical=expose_technical,
    )


def apply_sanitized_json_to_http_response(
    response: HttpResponse,
    payload: dict[str, Any],
) -> HttpResponse:
    """Reemplaza el cuerpo JSON de una respuesta ya renderizada."""
    response.content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    response["Content-Type"] = "application/json"
    if "Content-Length" in response:
        del response["Content-Length"]
    return response


def try_sanitize_rendered_json_response(
    response: HttpResponse,
    *,
    request=None,
) -> HttpResponse | None:
    """
    Si la respuesta ya está renderizada y es JSON de error, sanitiza el cuerpo.
    Retorna la respuesta modificada o None si no aplica.
    """
    status_code = getattr(response, "status_code", 200)
    if status_code < 400:
        return None

    expose = should_expose_technical_errors(request)

    content_type = (response.get("Content-Type") or "").lower()
    if "json" not in content_type:
        return build_generic_and_apply(response, status_code, expose_technical=expose)

    try:
        raw = response.content.decode("utf-8")
        data = json.loads(raw) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        return build_generic_and_apply(response, status_code, expose_technical=expose)

    safe = sanitize_api_error_payload(
        data,
        status_code=status_code,
        expose_technical=expose,
    )
    if safe is data:
        return None
    return apply_sanitized_json_to_http_response(response, safe)


def build_generic_and_apply(
    response: HttpResponse,
    status_code: int,
    *,
    expose_technical: bool = False,
    technical_error: str | None = None,
) -> HttpResponse:
    return apply_sanitized_json_to_http_response(
        response,
        build_generic_error_payload(
            status_code=status_code,
            technical_error=technical_error,
            expose_technical=expose_technical,
        ),
    )
