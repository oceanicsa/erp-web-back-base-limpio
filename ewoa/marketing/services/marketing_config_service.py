"""Configuración global del módulo (admin/sistema), no editable por tenant."""

from __future__ import annotations

from django.conf import settings


def obtener_texto_legal_baja() -> str:
    """Texto legal unificado para el pie de correos de campaña."""
    return (getattr(settings, "MARKETING_TEXTO_LEGAL_BAJA", "") or "").strip()


def obtener_hora_envio_cron() -> int:
    """Hora local (0-23) en la que el cron despacha campañas automáticas."""
    hora = getattr(settings, "MARKETING_HORA_ENVIO_DEFAULT", 0)
    try:
        hora = int(hora)
    except (TypeError, ValueError):
        hora = 0
    return max(0, min(23, hora))
