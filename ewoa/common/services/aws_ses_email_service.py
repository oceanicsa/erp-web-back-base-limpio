"""
Envío de correo HTML/texto vía Amazon SES v2 (SendEmail).

Equivalente al flujo de la guía SES (sección 4+): Html + Text, credenciales en
AWS_SES_ACCESS_KEY_ID, AWS_SES_SECRET_ACCESS_KEY y AWS_SES_REGION.
"""

from __future__ import annotations

import base64
import logging
import re
from html import escape, unescape
from typing import Any, Optional, Sequence

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

logger = logging.getLogger(__name__)


class AwsSesEmailError(Exception):
    """Error al enviar correo con SES."""


def _variables_ses_faltantes() -> list[str]:
    """Nombres de variables de entorno SES que faltan o están vacías."""
    requeridas = (
        ("AWS_SES_ACCESS_KEY_ID", "AWS_SES_ACCESS_KEY_ID"),
        ("AWS_SES_SECRET_ACCESS_KEY", "AWS_SES_SECRET_ACCESS_KEY"),
        ("AWS_SES_REGION", "AWS_SES_REGION"),
        ("AWS_SES_FROM_EMAIL", "AWS_SES_FROM_EMAIL"),
    )
    faltantes = []
    for attr, nombre in requeridas:
        if not str(getattr(settings, attr, "") or "").strip():
            faltantes.append(nombre)
    return faltantes


def _ses_configurado() -> bool:
    return not _variables_ses_faltantes()


def _cliente_ses():
    return boto3.client(
        "sesv2",
        region_name=settings.AWS_SES_REGION,
        aws_access_key_id=settings.AWS_SES_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SES_SECRET_ACCESS_KEY,
    )


def _codigo_error_ses(exc: ClientError) -> str:
    return str(exc.response.get("Error", {}).get("Code", ""))


def configuration_set_existe(nombre: str) -> bool:
    """
    True si el configuration set existe.
    Si el IAM no tiene ses:GetConfigurationSet, asume True (se validará al enviar).
    """
    nombre = (nombre or "").strip()
    if not nombre:
        return False
    try:
        _cliente_ses().get_configuration_set(ConfigurationSetName=nombre)
        return True
    except ClientError as exc:
        codigo = _codigo_error_ses(exc)
        if codigo == "NotFoundException":
            return False
        if codigo == "AccessDeniedException":
            logger.warning(
                "Sin permiso ses:GetConfigurationSet; se omite validación previa de '%s'.",
                nombre,
            )
            return True
        raise


def obtener_configuration_set_identidad(dominio: str) -> Optional[str]:
    """Nombre del configuration set predeterminado de una identidad (dominio o email)."""
    dominio = (dominio or "").strip()
    if not dominio:
        return None
    try:
        resp = _cliente_ses().get_email_identity(EmailIdentity=dominio)
    except ClientError:
        return None
    return (resp.get("ConfigurationSetName") or "").strip() or None


def _cliente_ses_con_credenciales(
    access_key: str, secret_key: str, region: Optional[str] = None
):
    return boto3.client(
        "sesv2",
        region_name=region or settings.AWS_SES_REGION,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
    )


def crear_configuration_set_si_no_existe(nombre: str) -> bool:
    """
    Crea el configuration set en SES si no existe.
    Intenta primero credenciales SES; si no tiene permiso, usa AWS_ACCESS_KEY_ID (admin).
    Returns:
        True si se creó; False si ya existía.
    """
    nombre = (nombre or "").strip()
    if not nombre:
        raise AwsSesEmailError("Indique el nombre del configuration set.")

    intentos = [
        ("SES", settings.AWS_SES_ACCESS_KEY_ID, settings.AWS_SES_SECRET_ACCESS_KEY),
        ("admin", settings.AWS_ACCESS_KEY_ID, settings.AWS_SECRET_ACCESS_KEY),
    ]
    ultimo_error: Optional[Exception] = None

    for etiqueta, access_key, secret_key in intentos:
        if not (access_key and secret_key):
            continue
        cliente = _cliente_ses_con_credenciales(access_key, secret_key)
        try:
            cliente.create_configuration_set(ConfigurationSetName=nombre)
            logger.info("Configuration set '%s' creado en SES (%s).", nombre, etiqueta)
            return True
        except ClientError as exc:
            codigo = _codigo_error_ses(exc)
            if codigo in ("AlreadyExistsException", "AlreadyExists"):
                return False
            ultimo_error = exc
            if codigo == "AccessDeniedException":
                continue
            raise AwsSesEmailError(
                f"No se pudo crear el configuration set: {exc}"
            ) from exc

    raise AwsSesEmailError(
        "No se pudo crear el configuration set «"
        + nombre
        + "». Pida a infra que lo cree en SES (us-east-2) o quite el predeterminado "
        "de la identidad oceanicsa.com (Consola → Identidades → Editar)."
    ) from ultimo_error


def quitar_configuration_set_predeterminado_identidad(dominio: str) -> None:
    """
    Quita el configuration set predeterminado de la identidad en SES (consola o API).
    """
    dominio = (dominio or "").strip()
    if not dominio:
        raise AwsSesEmailError(
            "Indique el dominio o identidad de correo (ej. oceanicsa.com)."
        )
    asignado = obtener_configuration_set_identidad(dominio)
    if not asignado:
        logger.info(
            "La identidad %s no tiene configuration set predeterminado.", dominio
        )
        return
    cliente = _cliente_ses()
    eliminar = getattr(
        cliente, "delete_email_identity_configuration_set_attributes", None
    )
    if callable(eliminar):
        eliminar(EmailIdentity=dominio)
        logger.info(
            "Configuration set '%s' desasociado de la identidad %s.",
            asignado,
            dominio,
        )
        return
    raise AwsSesEmailError(
        f"La identidad {dominio} tiene asignado «{asignado}» pero este entorno "
        "no puede desasociarlo por API. En consola SES → Identidades → "
        f"{dominio} → Conjunto de configuración → Editar → deje el predeterminado "
        "vacío. O ejecute: probar_correo_ses --crear-configuration-set"
    )


def _dominio_desde_email(email: str) -> str:
    partes = (email or "").split("@", 1)
    return partes[1].strip().lower() if len(partes) == 2 else ""


def _formatear_remitente(
    from_email: Optional[str] = None, from_name: Optional[str] = None
) -> str:
    email = (from_email or getattr(settings, "AWS_SES_FROM_EMAIL", "") or "").strip()
    if not email:
        raise AwsSesEmailError(
            "Configure AWS_SES_FROM_EMAIL con un correo del dominio verificado en SES."
        )
    nombre = (from_name or getattr(settings, "AWS_SES_FROM_NAME", "") or "").strip()
    if nombre:
        return f"{nombre} <{email}>"
    return email


def html_a_texto_plano(html: str) -> str:
    """Versión texto del HTML (sustituto ligero de html-to-text)."""
    if not html:
        return ""
    texto = re.sub(
        r"<(script|style)[^>]*>.*?</\1>",
        "",
        html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    texto = re.sub(r"<br\s*/?>", "\n", texto, flags=re.IGNORECASE)
    texto = re.sub(r"</p>", "\n\n", texto, flags=re.IGNORECASE)
    texto = re.sub(r"<[^>]+>", "", texto)
    texto = unescape(texto)
    texto = re.sub(r"[ \t]+\n", "\n", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def texto_plano_a_html_basico(texto: str, titulo: Optional[str] = None) -> str:
    """Convierte párrafos de texto plano en HTML simple con estilos inline."""
    parrafos = [p.strip() for p in texto.strip().split("\n\n") if p.strip()]
    cuerpo = "".join(
        f'<p style="color:#555;font-size:16px;line-height:1.5;margin:0 0 16px;">{escape(p).replace(chr(10), "<br/>")}</p>'
        for p in parrafos
    )
    titulo_html = ""
    if titulo:
        titulo_html = (
            f'<h1 style="color:#333;font-size:22px;margin:0 0 20px;">'
            f"{escape(titulo)}</h1>"
        )
    return f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8"/><meta name="viewport" content="width=device-width, initial-scale=1.0"/></head>
<body style="margin:0;padding:0;background:#f4f4f4;font-family:Arial,sans-serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
    <tr><td align="center" style="padding:24px;">
      <table role="presentation" width="600" style="max-width:600px;background:#ffffff;border-radius:8px;">
        <tr><td style="padding:24px;">
          {titulo_html}
          {cuerpo}
        </td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


def enviar_correo_ses(
    *,
    to: str,
    subject: str,
    html: str,
    text: Optional[str] = None,
    from_email: Optional[str] = None,
    from_name: Optional[str] = None,
    attachments: Optional[Sequence[dict[str, Any]]] = None,
    configuration_set_name: Optional[str] = None,
) -> str:
    """
    Envía un correo con cuerpo HTML y texto plano vía SESv2 SendEmail.

    Args:
        to: Destinatario.
        subject: Asunto.
        html: Cuerpo HTML.
        text: Cuerpo texto; si no se pasa, se genera desde html.
        from_email: Remitente (dominio verificado en SES).
        from_name: Nombre visible del remitente.
        attachments: Lista opcional con keys filename, content_type, content_base64.
        configuration_set_name: Configuration set de SES (opcional).

    Returns:
        MessageId de SES.

    Raises:
        AwsSesEmailError: Si faltan credenciales o SES rechaza el envío.
    """
    destinatario = (to or "").strip()
    if not destinatario:
        raise AwsSesEmailError("El destinatario del correo es obligatorio.")

    faltantes = _variables_ses_faltantes()
    if faltantes:
        raise AwsSesEmailError(
            "SES no está configurado. Faltan o están vacías: "
            + ", ".join(faltantes)
            + ". El remitente (AWS_SES_FROM_EMAIL) debe ser un correo del dominio "
            "verificado en Amazon SES."
        )

    cuerpo_texto = (text if text is not None else html_a_texto_plano(html)).strip()
    remitente = _formatear_remitente(from_email, from_name)

    simple_content: dict[str, Any] = {
        "Subject": {"Data": subject, "Charset": "UTF-8"},
        "Body": {
            "Html": {"Data": html, "Charset": "UTF-8"},
            "Text": {"Data": cuerpo_texto, "Charset": "UTF-8"},
        },
    }

    if attachments:
        simple_content["Attachments"] = [
            {
                "FileName": att["filename"],
                "ContentType": att.get("content_type", "application/octet-stream"),
                "ContentDisposition": "ATTACHMENT",
                "ContentTransferEncoding": "BASE64",
                "RawContent": base64.b64decode(att["content_base64"]),
            }
            for att in attachments
        ]

    params: dict[str, Any] = {
        "FromEmailAddress": remitente,
        "Destination": {"ToAddresses": [destinatario]},
        "Content": {"Simple": simple_content},
    }

    config_set = (
        configuration_set_name
        if configuration_set_name is not None
        else getattr(settings, "AWS_SES_CONFIGURATION_SET", "") or ""
    )
    config_set = str(config_set).strip()
    if config_set:
        if not configuration_set_existe(config_set):
            raise AwsSesEmailError(
                f"El configuration set '{config_set}' no existe en SES "
                f"({settings.AWS_SES_REGION}). Créelo en la consola AWS o deje "
                "AWS_SES_CONFIGURATION_SET vacío y quite el predeterminado de la "
                "identidad (comando: probar_correo_ses --quitar-config-identidad)."
            )
        params["ConfigurationSetName"] = config_set

    try:
        response = _cliente_ses().send_email(**params)
        message_id = response.get("MessageId", "")
        logger.info(
            "Correo SES enviado a %s (MessageId=%s, asunto=%s)",
            destinatario,
            message_id,
            subject[:80],
        )
        return message_id
    except ClientError as exc:
        err = exc.response.get("Error", {})
        codigo = err.get("Code", "ClientError")
        mensaje = err.get("Message", str(exc))
        logger.error(
            "SES rechazó el envío a %s: %s - %s",
            destinatario,
            codigo,
            mensaje,
            exc_info=True,
        )
        if "Configuration set" in mensaje and "does not exist" in mensaje:
            raise AwsSesEmailError(
                f"{codigo}: {mensaje}. "
                "Revise AWS_SES_CONFIGURATION_SET en .env (déjelo vacío si no usa uno). "
                "Si ya está vacío, en consola SES → Identidades → su dominio puede tener "
                "un «configuration set» por defecto (ej. de la guía); quítelo o créelo en SES."
            ) from exc
        raise AwsSesEmailError(f"{codigo}: {mensaje}") from exc
    except BotoCoreError as exc:
        logger.error("Error de conexión SES: %s", exc, exc_info=True)
        raise AwsSesEmailError(f"Error de conexión con SES: {exc}") from exc


def enviar_correo_ses_texto(
    *,
    to: str,
    subject: str,
    text: str,
    html: Optional[str] = None,
    from_email: Optional[str] = None,
    from_name: Optional[str] = None,
) -> str:
    """Envía correo; genera HTML básico si no se proporciona."""
    cuerpo_html = (
        html if html is not None else texto_plano_a_html_basico(text, titulo=subject)
    )
    return enviar_correo_ses(
        to=to,
        subject=subject,
        html=cuerpo_html,
        text=text,
        from_email=from_email,
        from_name=from_name,
    )
