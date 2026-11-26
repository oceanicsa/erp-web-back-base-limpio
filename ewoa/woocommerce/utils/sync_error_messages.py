"""Mensajes de error legibles para logs de sincronización WooCommerce."""

from __future__ import annotations

import re
from typing import Any, Optional, Union

_DUPLICATE_KEY_RE = re.compile(
    r"duplicate\s+key\s+value\s+violates\s+unique\s+constraint\s+\"(?P<constraint>[^\"]+)\"",
    re.IGNORECASE,
)
_DETAIL_KEY_RE = re.compile(
    r"DETAIL:\s*Key\s+\((?P<field>[^)]+)\)=\((?P<value>[^)]+)\)\s+already\s+exists",
    re.IGNORECASE,
)

_CONSTRAINT_MESSAGES = {
    "common_tercero_descripcion_key": (
        "Ya existe un tercero (cliente o proveedor) con el nombre «{value}». "
        "Búsquelo en el maestro de terceros y use el mismo documento en el checkout, "
        "o ajuste el nombre en la tienda."
    ),
    "common_tercero_identificacion_key": (
        "Ya existe un tercero con la identificación «{value}». "
        "Use ese registro en el ERP o indique otro documento en el checkout."
    ),
}

_FIELD_MESSAGES = {
    "descripcion": (
        "Ya existe un registro con el nombre «{value}». "
        "Revise el maestro correspondiente antes de volver a importar."
    ),
    "identificacion": ("Ya existe un tercero con la identificación «{value}»."),
    "documento_externo": (
        "Ya existe un documento en el ERP con la referencia «{value}»."
    ),
}

_TECHNICAL_MARKERS = (
    "duplicate key value violates",
    "violates unique constraint",
    "DETAIL:  Key",
    "IntegrityError",
    "psycopg2",
)


def _looks_technical(message: str) -> bool:
    lower = message.lower()
    return any(marker.lower() in lower for marker in _TECHNICAL_MARKERS)


def _parse_duplicate_key(message: str) -> Optional[str]:
    constraint_match = _DUPLICATE_KEY_RE.search(message)
    detail_match = _DETAIL_KEY_RE.search(message)
    constraint = constraint_match.group("constraint") if constraint_match else ""
    field = detail_match.group("field") if detail_match else ""
    value = detail_match.group("value") if detail_match else ""

    if constraint in _CONSTRAINT_MESSAGES:
        if not value:
            return _CONSTRAINT_MESSAGES[constraint].format(value="(sin detalle)")
        return _CONSTRAINT_MESSAGES[constraint].format(value=value)

    if field in _FIELD_MESSAGES:
        if not value:
            return _FIELD_MESSAGES[field].format(value="(sin detalle)")
        return _FIELD_MESSAGES[field].format(value=value)

    if constraint_match or detail_match:
        if value:
            return (
                f"Ya existe un registro con el mismo valor en «{field or constraint}»: "
                f"«{value}»."
            )
        return (
            "Ya existe un registro con los mismos datos. Revise duplicados en el ERP."
        )

    return None


def humanize_sync_error(exc_or_message: Union[BaseException, str, Any]) -> str:
    """
    Convierte excepciones técnicas (p. ej. IntegrityError de PostgreSQL) en texto
    comprensible para el panel «Último registro».
    """
    if exc_or_message is None:
        return ""

    if isinstance(exc_or_message, dict):
        return humanize_api_exception_detail(exc_or_message)

    message = str(exc_or_message).strip()
    if not message:
        return ""

    if not _looks_technical(message):
        return message

    duplicate_msg = _parse_duplicate_key(message)
    if duplicate_msg:
        return duplicate_msg

    if "foreign key constraint" in message.lower():
        return (
            "No se pudo completar la operación porque falta un dato relacionado en el ERP "
            "(referencia inválida)."
        )

    if (
        "not-null constraint" in message.lower()
        or "null value in column" in message.lower()
    ):
        return "Faltan datos obligatorios para registrar el pedido en el ERP."

    return (
        "No se pudo completar la operación por un error interno. "
        "Si el problema continúa, contacte al administrador."
    )


def humanize_api_exception_detail(detail: Any) -> str:
    """Extrae y humaniza el mensaje principal de una respuesta APIException."""
    if isinstance(detail, dict):
        errors = detail.get("errors")
        if isinstance(errors, list):
            for item in errors:
                if not isinstance(item, dict):
                    continue
                for key in ("solution", "message", "detail"):
                    raw = item.get(key)
                    if raw:
                        text = humanize_sync_error(str(raw))
                        if text:
                            return text
        raw_message = detail.get("message")
        if raw_message:
            return humanize_sync_error(str(raw_message))
    return humanize_sync_error(str(detail))
