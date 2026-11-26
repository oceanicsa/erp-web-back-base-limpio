"""Utilidades compartidas del ecosistema Oceanic (propósito, logros, diploma)."""

from __future__ import annotations

import logging
from datetime import date

from django.contrib.auth.models import AbstractBaseUser
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

MESES_ES_MINUS = (
    "",
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def format_fecha_es(fecha: date, *, include_year: bool = True) -> str:
    mes = MESES_ES_MINUS[fecha.month]
    if include_year:
        return f"{fecha.day} de {mes} de {fecha.year}"
    return f"{fecha.day} de {mes}"


def get_fecha_registro_cuenta(user: AbstractBaseUser):
    empresa_id = getattr(user, "empresa_id", None)
    if empresa_id:
        try:
            from ewoa.core.models.suscriptor import SuscriptorEmpresa

            empresa = (
                SuscriptorEmpresa.objects.using("default")
                .filter(id=empresa_id)
                .only("fecha_registro")
                .first()
            )
            if empresa and empresa.fecha_registro:
                return empresa.fecha_registro
        except Exception:
            logger.exception("No se pudo leer fecha_registro empresa_id=%s", empresa_id)

    date_joined = getattr(user, "date_joined", None)
    if date_joined:
        return date_joined
    return timezone.now()


def is_missing_logro_table(exc: BaseException) -> bool:
    pgcode = getattr(exc, "pgcode", None)
    if pgcode is None and getattr(exc, "__cause__", None) is not None:
        pgcode = getattr(exc.__cause__, "pgcode", None)
    if pgcode == "42P01":
        return True

    msg = str(exc).lower()
    return (
        "oceanic_logro" in msg
        or "oceanic_racha_ventas" in msg
        or ("does not exist" in msg and "logro" in msg)
    )


def schedule_after_commit(callback) -> None:
    transaction.on_commit(callback)
