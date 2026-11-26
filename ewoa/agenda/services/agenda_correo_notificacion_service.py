"""
Confirmación y recordatorio de citas por correo transaccional (SES).
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Optional

from django.db.models import Prefetch
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.agenda.constants import CitaEstadoChoices
from ewoa.agenda.models import Cita
from ewoa.agenda.services.time_utils import now_bogota, tz_bogota
from ewoa.common.models.tercero import Tercero, TerceroEmail
from ewoa.common.utils.enviar_correo import enviar_correo
from ewoa.core.middleware import get_current_empresa

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AgendaCorreoNotificacionService:
    @staticmethod
    def _normalizar_correo(valor: Optional[str]) -> Optional[str]:
        correo = (valor or "").strip().lower()
        if not correo or not _EMAIL_RE.match(correo):
            return None
        return correo

    @classmethod
    def resolver_correo_cita(cls, cita: Cita) -> Optional[str]:
        if cita.tercero_id:
            pref = Prefetch(
                "emails_tercero",
                queryset=TerceroEmail.objects.order_by(
                    "-envio_factura_electronica", "id"
                ),
            )
            tercero = (
                Tercero.objects.filter(pk=cita.tercero_id)
                .prefetch_related(pref)
                .first()
            )
            if tercero:
                row = next(iter(tercero.emails_tercero.all()), None)
                if row:
                    found = cls._normalizar_correo(row.email)
                    if found:
                        return found
        return None

    @classmethod
    def _etiquetas_cita(cls, cita: Cita) -> tuple[str, str, str]:
        servicio = ""
        sede = ""
        if getattr(cita, "producto", None):
            servicio = (cita.producto.descripcion or "").strip()
        if getattr(cita, "bodega", None):
            sede = (cita.bodega.descripcion or "").strip()
        inicio_local = cita.inicio.astimezone(tz_bogota())
        cuando = inicio_local.strftime("%d/%m/%Y %H:%M")
        return servicio or _("Servicio"), sede or _("Sede"), cuando

    @classmethod
    def _nombre_empresa(cls) -> str:
        empresa = get_current_empresa()
        if empresa and getattr(empresa, "nombre", None):
            return str(empresa.nombre).strip()
        return "Oceanic"

    @classmethod
    def _cuerpo_confirmacion(cls, cita: Cita) -> tuple[str, str]:
        servicio, sede, cuando = cls._etiquetas_cita(cita)
        negocio = cls._nombre_empresa()
        asunto = _("Confirmación de cita — %(negocio)s") % {"negocio": negocio}
        cuerpo = _(
            "Hola,\n\n"
            "Tu cita quedó reservada:\n\n"
            "• Código: %(codigo)s\n"
            "• Servicio: %(servicio)s\n"
            "• Sede: %(sede)s\n"
            "• Fecha y hora: %(cuando)s\n\n"
            "Te enviaremos un recordatorio aproximadamente una hora antes.\n\n"
            "— %(negocio)s"
        ) % {
            "codigo": cita.codigo,
            "servicio": servicio,
            "sede": sede,
            "cuando": cuando,
            "negocio": negocio,
        }
        return asunto, cuerpo

    @classmethod
    def _cuerpo_recordatorio(cls, cita: Cita) -> tuple[str, str]:
        servicio, sede, cuando = cls._etiquetas_cita(cita)
        negocio = cls._nombre_empresa()
        asunto = _("Recordatorio de cita — %(negocio)s") % {"negocio": negocio}
        cuerpo = _(
            "Hola,\n\n"
            "Te recordamos tu cita en aproximadamente una hora:\n\n"
            "• Código: %(codigo)s\n"
            "• Servicio: %(servicio)s\n"
            "• Sede: %(sede)s\n"
            "• Fecha y hora: %(cuando)s\n\n"
            "— %(negocio)s"
        ) % {
            "codigo": cita.codigo,
            "servicio": servicio,
            "sede": sede,
            "cuando": cuando,
            "negocio": negocio,
        }
        return asunto, cuerpo

    @classmethod
    def _enviar_correo(cls, destino: str, asunto: str, cuerpo: str) -> bool:
        try:
            enviar_correo([destino], asunto, cuerpo)
            return True
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception("Agenda correo no enviado a %s", destino[:3] + "***")
            return False

    @classmethod
    def debe_recordatorio(cls, cita: Cita) -> bool:
        if cita.recordatorio_enviado_at:
            return False
        if cita.estado != CitaEstadoChoices.RESERVADA:
            return False
        delta = cita.inicio - now_bogota()
        if delta < timedelta(minutes=55):
            return False
        return delta <= timedelta(minutes=65)

    @classmethod
    def enviar_confirmacion_si_aplica(cls, cita: Cita) -> bool:
        if cita.confirmacion_enviada_at:
            return False
        destino = cls.resolver_correo_cita(cita)
        if not destino:
            logger.info(
                "Agenda confirmación correo omitida cita=%s sin email",
                cita.codigo,
            )
            return False
        asunto, cuerpo = cls._cuerpo_confirmacion(cita)
        if not cls._enviar_correo(destino, asunto, cuerpo):
            return False
        cita.confirmacion_enviada_at = timezone.now()
        cita.save(update_fields=["confirmacion_enviada_at"])
        return True

    @classmethod
    def enviar_recordatorio(cls, cita: Cita) -> bool:
        if not cls.debe_recordatorio(cita):
            return False
        destino = cls.resolver_correo_cita(cita)
        if not destino:
            logger.info(
                "Agenda recordatorio correo omitido cita=%s sin email",
                cita.codigo,
            )
            return False
        asunto, cuerpo = cls._cuerpo_recordatorio(cita)
        if not cls._enviar_correo(destino, asunto, cuerpo):
            return False
        cita.recordatorio_enviado_at = timezone.now()
        cita.save(update_fields=["recordatorio_enviado_at"])
        return True
