"""Correo de restablecimiento de contraseña (ERP web)."""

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
from ewoa.common.services.email_user_errors import registrar_fallo_envio_correo
from ewoa.users.exceptions import EnvioCorreoUsuarioError

logger = logging.getLogger(__name__)

HTML_TEMPLATE = "emails/reset_password.html"
TEXT_TEMPLATE = "emails/reset_password.txt"
def _asunto_reset_password() -> str:
    return _("Solicitud Restablecer Contraseña ERP Software Empresarial Oceanic")


def renderizar_correo_reset_password(
    *, reset_url: str, language: str = "es"
) -> tuple[str, str, str]:
    lang = "en" if language.startswith("en") else "es"
    contexto: dict[str, Any] = {
        "reset_url": reset_url,
        **contexto_correo_base(),
    }
    with translation.override(lang):
        html = render_to_string(HTML_TEMPLATE, contexto)
        texto = render_to_string(TEXT_TEMPLATE, contexto)
        return _asunto_reset_password(), html, texto


def enviar_correo_reset_password(
    *, email: str, reset_url: str, language: str = "es"
) -> None:
    destinatario = (email or "").strip()
    if not destinatario:
        raise ValueError("El destinatario del correo es obligatorio.")

    asunto, html, texto = renderizar_correo_reset_password(
        reset_url=reset_url, language=language
    )
    try:
        enviar_correo_ses(
            to=destinatario,
            subject=asunto,
            html=html,
            text=texto,
        )
        logger.info(
            "Correo de restablecimiento enviado exitosamente a %s", destinatario
        )
    except AwsSesEmailError as exc:
        registrar_fallo_envio_correo(
            logger,
            contexto="reset_password",
            destinatario=destinatario,
            exc=exc,
        )
        raise EnvioCorreoUsuarioError() from exc
