"""
Cron recordatorios agenda (candado + empresas con flag catálogo).
"""

from __future__ import annotations

import fcntl
import logging
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Dict, Iterator, Optional

from django.contrib.auth import get_user_model

from ewoa.agenda.constants import CitaEstadoChoices
from ewoa.agenda.models import Cita
from ewoa.agenda.services.agenda_correo_notificacion_service import (
    AgendaCorreoNotificacionService,
)
from ewoa.agenda.services.time_utils import now_bogota
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver

logger = logging.getLogger(__name__)
User = get_user_model()
CRON_LOCK_PATH = Path("/tmp/erp-recordatorios-agenda.lock")


class AgendaRecordatoriosCronBusy(Exception):
    """
    Otra instancia del cron ya está en ejecución.
    """


@contextmanager
def agenda_recordatorios_cron_lock():
    CRON_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_file = open(CRON_LOCK_PATH, "w", encoding="utf-8")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        lock_file.close()
        raise AgendaRecordatoriosCronBusy() from exc
    try:
        yield
    finally:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()


class AgendaRecordatoriosCronRunner:
    @staticmethod
    def iter_empresas_candidatas(
        empresa_id: Optional[int],
        legacy_all_active: bool,
    ) -> Iterator[SuscriptorEmpresa]:
        qs = SuscriptorEmpresa.objects.using("default").filter(activo=True)
        if empresa_id is not None:
            qs = qs.filter(id=empresa_id)
        elif not legacy_all_active:
            qs = qs.filter(agenda_recordatorios_cron_activo=True)
        return qs.only("id").iterator()

    @classmethod
    def procesar(
        cls,
        empresa_id: Optional[int] = None,
        legacy_all_active: bool = False,
    ) -> Dict[str, int]:
        total = {"enviados": 0, "omitidos": 0, "errores": 0}
        ahora = now_bogota()
        ventana_desde = ahora + timedelta(minutes=55)
        ventana_hasta = ahora + timedelta(minutes=65)
        for empresa in cls.iter_empresas_candidatas(empresa_id, legacy_all_active):
            try:
                CompanyDbResolver.resolve_company_db(empresa.id)
                set_current_db_name(f"empresa_{empresa.id}")
                citas = (
                    Cita.objects.filter(
                        estado=CitaEstadoChoices.RESERVADA,
                        recordatorio_enviado_at__isnull=True,
                        inicio__gte=ventana_desde,
                        inicio__lte=ventana_hasta,
                    )
                    .select_related("producto", "bodega", "tercero")
                    .iterator()
                )
                for cita in citas:
                    if AgendaCorreoNotificacionService.enviar_recordatorio(cita):
                        total["enviados"] += 1
                    else:
                        total["omitidos"] += 1
            except Exception:  # pylint: disable=broad-exception-caught
                logger.exception("Recordatorio agenda empresa %s", empresa.id)
                total["errores"] += 1
            finally:
                clear_current_db_name()
        return total
