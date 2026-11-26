"""Mensajes de error de correo seguros para mostrar al usuario final."""

from __future__ import annotations

import logging

MENSAJE_ENVIO_CORREO_USUARIO = (
    "No pudimos enviar el correo en este momento. "
    "Inténtalo de nuevo más tarde o contacta al administrador de tu empresa."
)


def registrar_fallo_envio_correo(
    logger: logging.Logger,
    *,
    contexto: str,
    destinatario: str | None = None,
    exc: BaseException | None = None,
) -> None:
    """Registra el detalle técnico; no debe exponerse al usuario."""
    logger.error(
        "Fallo envío de correo [%s] destinatario=%s: %s",
        contexto,
        destinatario or "N/A",
        exc,
        exc_info=exc is not None,
    )
