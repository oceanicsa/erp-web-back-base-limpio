"""
Entrega tips (viernes 9:00) y preguntas reflexivas (lunes 7:30) por tenant.

Cron sugerido (America/Bogota):
  30 7 * * 1  python manage.py enviar_proposito_semanal --tipo pregunta
  0 9 * * 5   python manage.py enviar_proposito_semanal --tipo tip
"""

import logging

from django.core.management.base import BaseCommand

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.users.models import OceanicPropositoEntrega
from ewoa.users.services.proposito_semanal_service import (
    PropositoSchemaNotReady,
    entregar_proposito_cron,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Entrega tips de viernes o preguntas de lunes a todas las empresas activas."

    def add_arguments(self, parser):
        parser.add_argument(
            "--tipo",
            choices=["tip", "pregunta", "auto"],
            default="auto",
            help="tip=viernes, pregunta=lunes, auto=según día actual",
        )
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (SuscriptorEmpresa id)",
        )
        parser.add_argument(
            "--forzar",
            action="store_true",
            help="Ignora día/hora (útil en pruebas)",
        )

    def handle(self, *args, **options):
        tipo_arg = options["tipo"]
        empresa_id = options.get("empresa_id")
        forzar = options.get("forzar", False)

        if tipo_arg == "auto":
            from ewoa.users.services.proposito_semanal_service import now_local

            weekday = now_local().weekday()
            tipos = []
            if weekday == 0:
                tipos.append(OceanicPropositoEntrega.Tipo.PREGUNTA)
            if weekday == 4:
                tipos.append(OceanicPropositoEntrega.Tipo.TIP)
            if not tipos:
                self.stdout.write("Hoy no corresponde entrega automática.")
                return
        else:
            tipos = [tipo_arg]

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
                for tipo in tipos:
                    if entregar_proposito_cron(
                        tipo=tipo,
                        empresa_id=empresa.id,
                        forzar=forzar,
                    ):
                        total_ok += 1
                        self.stdout.write(
                            self.style.SUCCESS(
                                f"Empresa {empresa.id}: {tipo} entregado"
                            )
                        )
            except PropositoSchemaNotReady:
                self.stdout.write(
                    self.style.WARNING(
                        f"Empresa {empresa.id}: schema proposito pendiente migrate"
                    )
                )
            except Exception as exc:
                logger.exception("Proposito semanal falló empresa=%s", empresa.id)
                self.stdout.write(self.style.ERROR(f"Empresa {empresa.id}: {exc}"))
            finally:
                clear_current_db_name()

        self.stdout.write(f"Entregas registradas: {total_ok}")
