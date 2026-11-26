"""Marca compartida para plantillas de correo transaccional."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.utils import timezone

LOGO_OCEANIC_DEFAULT = (
    "https://ewo-imagenes-publicas.s3.us-east-2.amazonaws.com/"
    "Logo_Oficial_02.jpg-removebg-preview.png"
)
LOGO_ANCHO_PX = 72
COLOR_PRIMARIO = "#FF6F28"
LOGIN_PLATAFORMA_DEFAULT = "https://oceanicunno.com"


def login_url_plataforma() -> str:
    return (
        (getattr(settings, "ERP_LOGIN_URL", None) or LOGIN_PLATAFORMA_DEFAULT)
        .strip()
        .rstrip("/")
    )


def contexto_correo_base() -> dict[str, Any]:
    logo_src = (
        getattr(settings, "EMAIL_LOGO_URL", None) or LOGO_OCEANIC_DEFAULT
    ).strip()
    return {
        "year": timezone.now().year,
        "marca": getattr(settings, "AWS_SES_FROM_NAME", "Unno ERP - Oceanic"),
        "logo_src": logo_src,
        "logo_ancho": LOGO_ANCHO_PX,
        "color_primario": COLOR_PRIMARIO,
        "login_url": login_url_plataforma(),
    }
