"""
Genera Oceanic Wrapped del mes cerrado para todos los tenants.

Cron sugerido (America/Bogota, día 1):
  0 6 1 * *  python manage.py generar_oceanic_wrapped
"""

import logging
from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.users.services.oceanic_wrapped_service import (
    WrappedSchemaNotReady,
    generar_wrapped_cron,
    mes_cerrado,
    now_local,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Genera Oceanic Wrapped mensual (mes recién cerrado) por tenant."

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (SuscriptorEmpresa id)",
        )
        parser.add_argument(
            "--mes",
            type=str,
            default=None,
            help="Forzar mes cerrado YYYY-MM (pruebas)",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")
        mes_arg = options.get("mes")
        forzar_mes = None
        if mes_arg:
            try:
                mes_dt = datetime.strptime(mes_arg, "%Y-%m")
            except ValueError as exc:
                raise CommandError(
                    f"--mes inválido: {mes_arg}. Formato esperado YYYY-MM."
                ) from exc
            forzar_mes = (mes_dt.year, mes_dt.month)
        elif now_local().day != 1:
            self.stdout.write(
                self.style.WARNING(
                    "Hoy no es día 1; usa --mes YYYY-MM para forzar o espera al cron."
                )
            )
            return

        if forzar_mes is None:
            forzar_mes = mes_cerrado(now_local())

        if empresa_id:
            empresas = SuscriptorEmpresa.objects.using("default").filter(
                id=empresa_id, activo=True
            )
        else:
            empresas = SuscriptorEmpresa.objects.using("default").filter(activo=True)

        total_ok = 0
        for empresa in empresas.iterator():
            try:
                CompanyDbResolver.resolve_company_db(empresa.id)
                set_current_db_name(f"empresa_{empresa.id}")
                if generar_wrapped_cron(forzar_mes=forzar_mes, empresa_id=empresa.id):
                    total_ok += 1
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Empresa {empresa.id}: Wrapped {forzar_mes[0]}-{forzar_mes[1]:02d}"
                        )
                    )
            except WrappedSchemaNotReady:
                self.stdout.write(
                    self.style.WARNING(
                        f"Empresa {empresa.id}: schema wrapped pendiente migrate"
                    )
                )
            except Exception as exc:
                logger.exception("Oceanic Wrapped falló empresa=%s", empresa.id)
                self.stdout.write(self.style.ERROR(f"Empresa {empresa.id}: {exc}"))
            finally:
                clear_current_db_name()

        self.stdout.write(f"Wrapped generados: {total_ok}")
