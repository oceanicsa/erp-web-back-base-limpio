"""Correos de bienvenida al crear o vincular usuario en el ERP."""

from __future__ import annotations

import logging
from typing import Any

from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext as _

from ewoa.common.services.aws_ses_email_service import (
    AwsSesEmailError,
    enviar_correo_ses,
)
from ewoa.common.services.email_branding import contexto_correo_base
from ewoa.common.services.email_user_errors import (
    MENSAJE_ENVIO_CORREO_USUARIO,
    registrar_fallo_envio_correo,
)

logger = logging.getLogger(__name__)

def _asunto_bienvenida() -> str:
    return _("Bienvenido a Unno 🚀")
HTML_NUEVO = "emails/bienvenida_usuario_nuevo.html"
TXT_NUEVO = "emails/bienvenida_usuario_nuevo.txt"
HTML_EXISTENTE = "emails/bienvenida_usuario_existente.html"
TXT_EXISTENTE = "emails/bienvenida_usuario_existente.txt"


def _contexto_base() -> dict[str, Any]:
    return contexto_correo_base()


def renderizar_bienvenida_usuario_nuevo(
    *,
    nombre_usuario: str,
    empresa: str,
    correo: str,
    reset_url: str,
    language: str = "es",
) -> tuple[str, str, str]:
    lang = "en" if language.startswith("en") else "es"
    contexto = {
        **_contexto_base(),
        "nombre_usuario": nombre_usuario,
        "empresa": empresa,
        "correo": correo,
        "reset_url": reset_url,
    }
    with translation.override(lang):
        return (
            _asunto_bienvenida(),
            render_to_string(HTML_NUEVO, contexto),
            render_to_string(TXT_NUEVO, contexto),
        )


def renderizar_bienvenida_usuario_existente(
    *,
    nombre_usuario: str,
    empresa: str,
    correo: str,
    login_url: str,
    language: str = "es",
) -> tuple[str, str, str]:
    lang = "en" if language.startswith("en") else "es"
    contexto = {
        **_contexto_base(),
        "nombre_usuario": nombre_usuario,
        "empresa": empresa,
        "correo": correo,
        "login_url": login_url,
    }
    with translation.override(lang):
        return (
            _asunto_bienvenida(),
            render_to_string(HTML_EXISTENTE, contexto),
            render_to_string(TXT_EXISTENTE, contexto),
        )


def enviar_bienvenida_usuario(
    *,
    email: str,
    nombre_usuario: str,
    empresa: str,
    correo: str,
    include_reset_link: bool,
    reset_url: str = "",
    login_url: str = "",
) -> None:
    destinatario = (email or "").strip()
    if not destinatario:
        raise Exception("No hay destinatario para el correo de bienvenida")

    if include_reset_link:
        asunto, html, texto = renderizar_bienvenida_usuario_nuevo(
            nombre_usuario=nombre_usuario,
            empresa=empresa,
            correo=correo,
            reset_url=reset_url,
        )
    else:
        asunto, html, texto = renderizar_bienvenida_usuario_existente(
            nombre_usuario=nombre_usuario,
            empresa=empresa,
            correo=correo,
            login_url=login_url,
        )

    try:
        enviar_correo_ses(to=destinatario, subject=asunto, html=html, text=texto)
    except AwsSesEmailError as exc:
        registrar_fallo_envio_correo(
            logger,
            contexto="bienvenida_usuario",
            destinatario=destinatario,
            exc=exc,
        )
        raise Exception(MENSAJE_ENVIO_CORREO_USUARIO) from exc
