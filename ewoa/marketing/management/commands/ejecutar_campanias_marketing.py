"""
Ejecuta las campañas del módulo Servicio al Cliente por tenant.

Cron sugerido (America/Bogota, cada hora):
  0 * * * *  python manage.py ejecutar_campanias_marketing

Cada corrida filtra empresas cuando la hora local coincide con
``MARKETING_HORA_ENVIO_DEFAULT`` (solo campaña Cumpleaños).
Use ``--ignorar-hora`` para pruebas manuales.
"""

import logging

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.marketing.services.marketing_config_service import obtener_hora_envio_cron
from ewoa.marketing.services.motor_campanias_service import (
    ejecutar_campanas_automaticas,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Ejecuta las campañas de servicio al cliente de cada empresa activa."

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (SuscriptorEmpresa id)",
        )
        parser.add_argument(
            "--regla-id",
            type=int,
            default=None,
            help="Solo una regla de campaña",
        )
        parser.add_argument(
            "--ignorar-hora",
            action="store_true",
            help="Ejecutar sin validar la hora de envío configurada",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")
        regla_id = options.get("regla_id")
        ignorar_hora = options.get("ignorar_hora")

        empresas = SuscriptorEmpresa.objects.using("default").filter(activo=True)
        if empresa_id:
            empresas = empresas.filter(id=empresa_id)

        hora_actual = timezone.localtime().hour
        hora_cron = obtener_hora_envio_cron()
        total_enviados = 0

        for empresa in empresas.iterator():
            try:
                CompanyDbResolver.resolve_company_db(empresa.id)
                set_current_db_name(f"empresa_{empresa.id}")

                if not ignorar_hora and hora_cron != hora_actual:
                    continue

                resumen = ejecutar_campanas_automaticas(
                    empresa_id=empresa.id,
                    empresa_nombre=empresa.razon_social,
                    using_db=f"empresa_{empresa.id}",
                    solo_regla_id=regla_id,
                )
                enviados = resumen.get("total_enviados", 0)
                total_enviados += enviados

                if enviados or resumen.get("detalle"):
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Empresa {empresa.id}: {enviados} correos. "
                            f"{resumen.get('detalle', '')}".strip()
                        )
                    )
            except Exception as exc:
                logger.exception("Campañas fallaron empresa=%s", empresa.id)
                self.stdout.write(self.style.ERROR(f"Empresa {empresa.id}: {exc}"))
            finally:
                clear_current_db_name()

        self.stdout.write(f"Total de correos de campaña enviados: {total_enviados}")
