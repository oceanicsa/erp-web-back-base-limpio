"""
Evalúa hitos de aniversario Oceanic (3m, 6m, 1a, 3a) por tenant.

Cron sugerido (America/Bogota, diario):
  30 6 * * *  python manage.py evaluar_aniversarios_oceanic
"""

import logging

from django.core.management.base import BaseCommand

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.users.models import User
from ewoa.users.services.aniversario_service import evaluar_y_registrar_aniversarios
from ewoa.users.services.logro_service import LogroSchemaNotReady

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Evalúa y registra aniversarios Oceanic vencidos por empresa activa."

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (SuscriptorEmpresa id)",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")

        if empresa_id:
            empresas = SuscriptorEmpresa.objects.using("default").filter(
                id=empresa_id, activo=True
            )
        else:
            empresas = SuscriptorEmpresa.objects.using("default").filter(activo=True)

        total_ok = 0
        for empresa in empresas.iterator():
            user = (
                User.objects.filter(
                    empresa_id=empresa.id, is_active=True, is_deleted=False
                )
                .order_by("id")
                .first()
            )
            if user is None:
                self.stdout.write(
                    self.style.WARNING(
                        f"Empresa {empresa.id}: sin usuario activo; omitida"
                    )
                )
                continue

            try:
                CompanyDbResolver.resolve_company_db(empresa.id)
                set_current_db_name(f"empresa_{empresa.id}")
                if evaluar_y_registrar_aniversarios(user):
                    total_ok += 1
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"Empresa {empresa.id}: aniversario pendiente registrado"
                        )
                    )
            except LogroSchemaNotReady:
                self.stdout.write(
                    self.style.WARNING(
                        f"Empresa {empresa.id}: schema logros pendiente migrate"
                    )
                )
            except Exception as exc:
                logger.exception("Aniversario falló empresa=%s", empresa.id)
                self.stdout.write(self.style.ERROR(f"Empresa {empresa.id}: {exc}"))
            finally:
                clear_current_db_name()

        self.stdout.write(f"Aniversarios evaluados con pendiente: {total_ok}")
