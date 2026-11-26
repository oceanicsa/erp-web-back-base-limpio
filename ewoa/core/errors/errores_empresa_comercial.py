"""Errores de validación al editar datos comerciales de SuscriptorEmpresa."""

from __future__ import annotations

import re
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError

CAMPOS_DATOS_GENERALES = frozenset({"nit", "razon_social", "email"})

# Campos del Suscriptor padre que se reflejan en el formulario de empresa.
MAPEO_SUSCRIPTOR_A_EMPRESA = {
    "identificacion": "nit",
    "nombre": "razon_social",
    "email": "email",
}


class EmpresaComercialValidationError(Exception):
    """Datos comerciales inválidos (duplicados, formato, etc.)."""

    def __init__(
        self,
        field_errors: dict[str, list[str]],
        message: str | None = None,
    ) -> None:
        self.field_errors = field_errors
        self.message = message or _primer_mensaje(field_errors)
        super().__init__(self.message)


def _primer_mensaje(field_errors: dict[str, list[str]]) -> str:
    for field in ("nit", "email", "razon_social", "__all__"):
        mensajes = field_errors.get(field)
        if mensajes:
            return mensajes[0]
    for mensajes in field_errors.values():
        if mensajes:
            return mensajes[0]
    return "Los datos de la empresa no son válidos."


def _humanizar_mensaje_unico(mensaje: str, campo: str) -> str:
    texto = (mensaje or "").strip()
    if not texto:
        return "Valor no válido."

    if re.search(r"already exists|unique constraint|duplicate key", texto, re.I):
        if campo == "nit":
            return "Ya existe una empresa registrada con este NIT."
        if campo == "email":
            return "Ya existe una empresa registrada con este correo electrónico."
        if campo == "razon_social":
            return "Ya existe una empresa registrada con esta razón social."
        return "Ya existe un registro con los mismos datos."

    if campo == "nit" and re.search(r"nit|identificaci[oó]n", texto, re.I):
        return texto
    if campo == "email" and re.search(r"correo|email", texto, re.I):
        return texto
    if campo == "razon_social" and re.search(r"raz[oó]n social|nombre", texto, re.I):
        return texto

    return texto


def _inferir_campo_desde_mensaje(mensaje: str) -> str | None:
    texto = mensaje.lower()
    if "nit" in texto or "identificaci" in texto:
        return "nit"
    if "email" in texto or "correo" in texto:
        return "email"
    if "raz" in texto and "social" in texto:
        return "razon_social"
    if "nombre" in texto:
        return "razon_social"
    return None


def field_errors_desde_validation_error(
    exc: DjangoValidationError,
) -> dict[str, list[str]]:
    message_dict = getattr(exc, "message_dict", None)
    if not isinstance(message_dict, dict) or not message_dict:
        return {
            "__all__": [
                _humanizar_mensaje_unico(str(msg), "__all__") for msg in exc.messages
            ]
        }

    field_errors: dict[str, list[str]] = {}

    for raw_field, raw_messages in message_dict.items():
        mensajes = raw_messages if isinstance(raw_messages, list) else [raw_messages]
        if raw_field == "__all__":
            for mensaje in mensajes:
                texto = str(mensaje)
                campo = _inferir_campo_desde_mensaje(texto) or "__all__"
                field_errors.setdefault(campo, []).append(
                    _humanizar_mensaje_unico(texto, campo)
                )
            continue

        campo = MAPEO_SUSCRIPTOR_A_EMPRESA.get(raw_field, raw_field)
        if campo not in CAMPOS_DATOS_GENERALES:
            continue

        for mensaje in mensajes:
            field_errors.setdefault(campo, []).append(
                _humanizar_mensaje_unico(str(mensaje), campo)
            )

    if not field_errors:
        return {
            "__all__": [
                _humanizar_mensaje_unico(str(msg), "__all__") for msg in exc.messages
            ]
        }

    return field_errors


def field_errors_desde_admin_api(data: dict[str, Any]) -> dict[str, list[str]]:
    field_errors: dict[str, list[str]] = {}

    raw_field_errors = data.get("field_errors")
    if isinstance(raw_field_errors, dict):
        for raw_field, raw_messages in raw_field_errors.items():
            mensajes = (
                raw_messages if isinstance(raw_messages, list) else [raw_messages]
            )
            campo = MAPEO_SUSCRIPTOR_A_EMPRESA.get(raw_field, raw_field)
            if campo not in CAMPOS_DATOS_GENERALES and raw_field != "__all__":
                continue
            destino = campo if campo in CAMPOS_DATOS_GENERALES else "__all__"
            for mensaje in mensajes:
                if mensaje is None:
                    continue
                field_errors.setdefault(destino, []).append(
                    _humanizar_mensaje_unico(str(mensaje), destino)
                )

    detail = data.get("detail")
    if isinstance(detail, list):
        for mensaje in detail:
            texto = str(mensaje)
            campo = _inferir_campo_desde_mensaje(texto) or "__all__"
            field_errors.setdefault(campo, []).append(
                _humanizar_mensaje_unico(texto, campo)
            )
    elif isinstance(detail, str) and detail.strip():
        texto = detail.strip()
        campo = _inferir_campo_desde_mensaje(texto) or "__all__"
        field_errors.setdefault(campo, []).append(
            _humanizar_mensaje_unico(texto, campo)
        )

    for campo in CAMPOS_DATOS_GENERALES:
        raw = data.get(campo)
        if isinstance(raw, list) and raw:
            field_errors.setdefault(campo, []).append(
                _humanizar_mensaje_unico(str(raw[0]), campo)
            )
        elif isinstance(raw, str) and raw.strip():
            field_errors.setdefault(campo, []).append(
                _humanizar_mensaje_unico(raw.strip(), campo)
            )

    return field_errors
