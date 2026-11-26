from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from ewoa.agenda.models import Cita
from ewoa.agenda.services.time_utils import now_bogota
from ewoa.core.middleware import get_current_empresa
from ewoa.inventory.services.whatsapp_envio_service import (
    resolver_telefono_whatsapp_tercero,
)

logger = logging.getLogger(__name__)


class AgendaWhatsappConfirmacionService:
    @classmethod
    def enviar_si_aplica(cls, cita: Cita, *, marcar_confirmacion: bool = True) -> bool:
        from ewoa.core.middleware import get_current_db_name

        empresa = get_current_empresa()
        if not empresa or not getattr(empresa, "whatsapp_envios_activo", True):
            return False
        if not cita.tercero_id:
            return False
        db_alias = get_current_db_name() or "default"
        telefono = resolver_telefono_whatsapp_tercero(
            cita.tercero_id,
            db_alias,
            telefono_preferido=cita.celular,
        )
        if not telefono:
            return False
        # Envío real al micro: plantilla dedicada pendiente (ver agenda-citas-api.md).
        logger.info(
            "Agenda confirmación WA pendiente plantilla cita=%s tel=%s",
            cita.codigo,
            telefono[:4] + "***",
        )
        return False

    @classmethod
    def debe_recordatorio(cls, cita: Cita) -> bool:
        from ewoa.agenda.constants import CitaEstadoChoices

        if cita.recordatorio_enviado_at:
            return False
        if cita.estado != CitaEstadoChoices.RESERVADA:
            return False
        delta = cita.inicio - now_bogota()
        if delta < timedelta(minutes=55):
            return False
        return delta <= timedelta(minutes=65)

    @classmethod
    def enviar_recordatorio(cls, cita: Cita) -> None:
        if not cls.debe_recordatorio(cita):
            return
        if cls.enviar_si_aplica(cita, marcar_confirmacion=False):
            cita.recordatorio_enviado_at = timezone.now()
            cita.save(update_fields=["recordatorio_enviado_at"])
