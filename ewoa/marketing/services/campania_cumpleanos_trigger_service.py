"""Disparo de campaña de cumpleaños al guardar un tercero con fecha de hoy."""

from __future__ import annotations

import logging
from datetime import date
from typing import Optional

from django.db import transaction
from django.utils import timezone

from ewoa.core.middleware import get_current_db_name, get_current_empresa
from ewoa.marketing.services.campanias import (
    ejecutar_cumpleanos_para_tercero,
    es_cumpleanos_hoy,
)

logger = logging.getLogger(__name__)


def programar_cumpleanos_si_aplica(
    tercero_id: int,
    fecha_nacimiento: Optional[date],
    fecha_nacimiento_anterior: Optional[date] = None,
    *,
    correos_actualizados: bool = False,
) -> None:
    """
    Programa el envío de cumpleaños tras el commit si la fecha nueva es hoy.

    Dispara si cambió la fecha de nacimiento o si se actualizaron los correos
    (p. ej. el cliente ya tenía cumpleaños hoy pero recién se le asignó email).
    """
    hoy = timezone.localdate()
    if not es_cumpleanos_hoy(fecha_nacimiento, hoy):
        return

    fecha_cambio = fecha_nacimiento != fecha_nacimiento_anterior
    if not fecha_cambio and not correos_actualizados:
        logger.debug(
            "Cumpleaños omitido al guardar tercero id=%s: sin cambio en fecha ni correos",
            tercero_id,
        )
        return

    empresa = get_current_empresa()
    if not empresa:
        logger.warning(
            "Cumpleaños omitido al guardar tercero id=%s: sin empresa en contexto",
            tercero_id,
        )
        return

    empresa_id = empresa.id
    empresa_nombre = getattr(empresa, "razon_social", "") or ""
    using_db = get_current_db_name() or "default"

    def _enviar() -> None:
        try:
            enviado = ejecutar_cumpleanos_para_tercero(
                tercero_id=tercero_id,
                empresa_id=empresa_id,
                empresa_nombre=empresa_nombre,
                using_db=using_db,
                hoy=hoy,
            )
            if enviado:
                logger.info(
                    "Cumpleaños enviado al guardar tercero id=%s empresa=%s",
                    tercero_id,
                    empresa_id,
                )
            else:
                logger.info(
                    "Cumpleaños no enviado al guardar tercero id=%s "
                    "(sin cupo, sin regla, sin correo o ya enviado)",
                    tercero_id,
                )
        except Exception:
            logger.exception(
                "Fallo envío de cumpleaños al guardar tercero id=%s", tercero_id
            )

    transaction.on_commit(_enviar, using=using_db)
