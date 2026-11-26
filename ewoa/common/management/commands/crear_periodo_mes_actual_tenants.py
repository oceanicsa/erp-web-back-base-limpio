"""Crea el período del mes calendario actual en cada tenant si no existe (cron día 1).

No reapertura períodos cerrados (crear_periodo_abierto_si_no_existe).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from django.core.management.base import BaseCommand
from django.db.utils import OperationalError
from django.utils import timezone

from ewoa.common.models.periodo import Periodo
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver

LOGGER = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Crea período abierto del mes actual en tenants si aún no existe."

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (debug).",
        )

    def handle(self, *args, **options):
        hoy = timezone.localdate()
        anio, mes = hoy.year, hoy.month
        stats = self._procesar_tenants(
            anio=anio,
            mes=mes,
            empresa_id=options.get("empresa_id"),
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Período {anio}-{mes:02d}: creados={stats['creados']} "
                f"ya_existían={stats['existentes']} errores={stats['errores']}"
            )
        )

    @staticmethod
    def _procesar_tenants(
        *,
        anio: int,
        mes: int,
        empresa_id: Optional[int],
    ) -> Dict[str, Any]:
        stats: Dict[str, Any] = {"creados": 0, "existentes": 0, "errores": 0}
        qs = SuscriptorEmpresa.objects.using("default").filter(activo=True)
        if empresa_id is not None:
            qs = qs.filter(id=empresa_id)
        for empresa in qs.only("id").iterator():
            try:
                CompanyDbResolver.resolve_company_db(empresa.id)
                set_current_db_name(f"empresa_{empresa.id}")
                ya_existia = Periodo.objects.filter(anio=anio, mes=mes).exists()
                PeriodoService.crear_periodo_abierto_si_no_existe(anio, mes)
                if ya_existia:
                    stats["existentes"] += 1
                else:
                    stats["creados"] += 1
            except OperationalError as exc:
                LOGGER.warning(
                    "Período mes actual omitido empresa %s: %s", empresa.id, exc
                )
                stats["errores"] += 1
            except Exception:  # pylint: disable=broad-exception-caught
                LOGGER.exception("Período mes actual falló empresa %s", empresa.id)
                stats["errores"] += 1
            finally:
                clear_current_db_name()
        return stats
