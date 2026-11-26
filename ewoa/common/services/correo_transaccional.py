"""Envío de correos transaccionales vía AWS SES con plantillas HTML."""

from __future__ import annotations

import base64
import logging
from typing import Any, Optional, Sequence

from django.template.loader import render_to_string

from ewoa.common.services.aws_ses_email_service import (
    AwsSesEmailError,
    enviar_correo_ses,
)
from ewoa.common.services.email_branding import contexto_correo_base

logger = logging.getLogger(__name__)

TRANSACCIONAL_HTML = "emails/transaccional.html"
TRANSACCIONAL_TXT = "emails/transaccional.txt"
DOCUMENTO_ADJUNTO_HTML = "emails/documento_adjunto.html"
DOCUMENTO_ADJUNTO_TXT = "emails/documento_adjunto.txt"
CERTIFICADO_HTML = "emails/certificado_digital.html"
CERTIFICADO_TXT = "emails/certificado_digital.txt"
CONSULTAS_DIAN_HTML = "emails/consultas_dian.html"
CONSULTAS_DIAN_TXT = "emails/consultas_dian.txt"


def _contexto_base() -> dict[str, Any]:
    return contexto_correo_base()


def _parrafos_desde_texto(cuerpo: str) -> list[str]:
    texto = (cuerpo or "").strip()
    if not texto:
        return []
    partes = [p.strip() for p in texto.split("\n\n") if p.strip()]
    if partes:
        return partes
    return [linea.strip() for linea in texto.splitlines() if linea.strip()]


def renderizar_correo_transaccional(
    *,
    asunto: str,
    cuerpo: str,
    titulo_cabecera: Optional[str] = None,
) -> tuple[str, str, str]:
    contexto = {
        **_contexto_base(),
        "asunto": asunto,
        "cuerpo": cuerpo.strip(),
        "parrafos": _parrafos_desde_texto(cuerpo),
        "titulo_cabecera": titulo_cabecera or asunto,
    }
    html = render_to_string(TRANSACCIONAL_HTML, contexto)
    texto = render_to_string(TRANSACCIONAL_TXT, contexto)
    return asunto, html, texto


def renderizar_correo_documento_adjunto(
    *,
    asunto: str,
    cuerpo: str,
    titulo_cabecera: Optional[str] = None,
    tercero_nombre: Optional[str] = None,
    empresa_correo: Optional[str] = None,
) -> tuple[str, str, str]:
    contexto = {
        **_contexto_base(),
        "asunto": asunto,
        "cuerpo": cuerpo.strip(),
        "parrafos": _parrafos_desde_texto(cuerpo),
        "titulo_cabecera": titulo_cabecera or asunto,
        "tercero_nombre": (tercero_nombre or "").strip() or None,
        "empresa_correo": (empresa_correo or "").strip() or None,
    }
    html = render_to_string(DOCUMENTO_ADJUNTO_HTML, contexto)
    texto = render_to_string(DOCUMENTO_ADJUNTO_TXT, contexto)
    return asunto, html, texto


def renderizar_correo_consultas_dian(
    *,
    asunto: str,
    contexto_consultas_dian: dict[str, Any],
) -> tuple[str, str, str]:
    contexto = {
        **_contexto_base(),
        "asunto": asunto,
        **contexto_consultas_dian,
    }
    html = render_to_string(CONSULTAS_DIAN_HTML, contexto)
    texto = render_to_string(CONSULTAS_DIAN_TXT, contexto)
    return asunto, html, texto


def renderizar_correo_certificado_digital(
    *,
    asunto: str,
    cuerpo: str,
    empresa: Optional[str] = None,
    dias_restantes: Optional[int] = None,
    vigencia_hasta: Optional[str] = None,
) -> tuple[str, str, str]:
    contexto = {
        **_contexto_base(),
        "asunto": asunto,
        "cuerpo": cuerpo.strip(),
        "parrafos": _parrafos_desde_texto(cuerpo),
        "titulo_cabecera": asunto,
        "empresa": (empresa or "").strip() or None,
        "dias_restantes": dias_restantes,
        "vigencia_hasta": (vigencia_hasta or "").strip() or None,
    }
    html = render_to_string(CERTIFICADO_HTML, contexto)
    texto = render_to_string(CERTIFICADO_TXT, contexto)
    return asunto, html, texto


def _adjuntos_desde_pdf(
    pdf_bytes: Optional[bytes], nombre_archivo: Optional[str]
) -> Optional[list[dict[str, Any]]]:
    if not pdf_bytes:
        return None
    nombre = (nombre_archivo or "documento.pdf").strip()
    if not nombre.lower().endswith(".pdf"):
        nombre = f"{nombre}.pdf"
    return [
        {
            "filename": nombre,
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(pdf_bytes).decode("utf-8"),
        }
    ]


def _resolver_adjuntos_correo(
    *,
    adjuntos: Optional[list[dict[str, Any]]] = None,
    pdf_bytes: Optional[bytes] = None,
    nombre_archivo: Optional[str] = None,
) -> Optional[list[dict[str, Any]]]:
    if adjuntos:
        return adjuntos
    return _adjuntos_desde_pdf(pdf_bytes, nombre_archivo)


def enviar_correo_transaccional(
    *,
    destinatarios: Sequence[str],
    asunto: str,
    cuerpo: str,
    titulo_cabecera: Optional[str] = None,
    pdf_bytes: Optional[bytes] = None,
    nombre_archivo: Optional[str] = None,
    tercero_nombre: Optional[str] = None,
    empresa_correo: Optional[str] = None,
    usar_plantilla_documento: bool = False,
    usar_plantilla_consultas_dian: bool = False,
    contexto_consultas_dian: Optional[dict[str, Any]] = None,
    adjuntos: Optional[list[dict[str, Any]]] = None,
) -> dict:
    """
    Envía correo HTML/texto vía SES. Retorna dict con message_id y respuesta.
    """
    emails = [e.strip() for e in destinatarios if (e or "").strip()]
    if not emails:
        raise Exception("No hay destinatarios para el correo")

    if usar_plantilla_consultas_dian and contexto_consultas_dian:
        asunto_render, html, texto = renderizar_correo_consultas_dian(
            asunto=asunto,
            contexto_consultas_dian=contexto_consultas_dian,
        )
    elif usar_plantilla_documento or tercero_nombre or empresa_correo:
        asunto_render, html, texto = renderizar_correo_documento_adjunto(
            asunto=asunto,
            cuerpo=cuerpo,
            titulo_cabecera=titulo_cabecera,
            tercero_nombre=tercero_nombre,
            empresa_correo=empresa_correo,
        )
    else:
        asunto_render, html, texto = renderizar_correo_transaccional(
            asunto=asunto,
            cuerpo=cuerpo,
            titulo_cabecera=titulo_cabecera,
        )

    adjuntos_resueltos = _resolver_adjuntos_correo(
        adjuntos=adjuntos,
        pdf_bytes=pdf_bytes,
        nombre_archivo=nombre_archivo,
    )
    ultimo_message_id = ""
    for email in emails:
        ultimo_message_id = enviar_correo_ses(
            to=email,
            subject=asunto_render,
            html=html,
            text=texto,
            attachments=adjuntos_resueltos,
        )
    return {
        "resultado": "ok",
        "respuesta": "Enviado correctamente",
        "message_id": ultimo_message_id,
    }


def enviar_correo_certificado_digital(
    *,
    destinatario: str,
    asunto: str,
    cuerpo: str,
    empresa: Optional[str] = None,
    dias_restantes: Optional[int] = None,
    vigencia_hasta: Optional[str] = None,
) -> bool:
    email = (destinatario or "").strip()
    if not email:
        return False
    try:
        asunto_render, html, texto = renderizar_correo_certificado_digital(
            asunto=asunto,
            cuerpo=cuerpo,
            empresa=empresa,
            dias_restantes=dias_restantes,
            vigencia_hasta=vigencia_hasta,
        )
        enviar_correo_ses(to=email, subject=asunto_render, html=html, text=texto)
        return True
    except AwsSesEmailError as exc:
        logger.warning("Error SES certificado digital a %s: %s", email, exc)
        return False
